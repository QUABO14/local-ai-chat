#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
로컬 AI 채팅 MCP 브리지 (mcp-bridge.py)
================================================
표준 라이브러리(Python 3.9+)만으로 동작하는 초경량 로컬 서버입니다.

  1) local-ai-chat.html 을 http://127.0.0.1:8765 에서 서빙
  2) Ollama(http://localhost:11434)의 /api/* 요청을 같은 주소로 중계 (CORS 불필요)
  3) MCP 서버(stdio + Streamable HTTP/SSE)를 대신 실행·연결하고 도구 목록/호출을 중계

  - 바인딩은 항상 127.0.0.1 (외부 네트워크에 열리지 않음)
  - pip install 없음, 패키지 자동 설치 없음
  - 비밀값은 mcp-config.json 에 직접 쓰지 않고 ${환경변수} 로 참조
  - 도구 실행은 채팅 화면의 승인 카드에서 [실행]을 눌렀을 때만 일어남

실행:
  python mcp-bridge.py                  # 같은 폴더의 mcp-config.json 사용
  python mcp-bridge.py --config 경로    # 다른 설정 파일 사용 (테스트용)
  python mcp-bridge.py --port 8765
"""
from __future__ import annotations

import argparse
import atexit
import collections
import json
import os
import re
import shutil
import subprocess
import sys
import threading
import time
import urllib.error
import urllib.parse
import urllib.request
import http.client
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

BRIDGE_NAME = "mcp-bridge"
BRIDGE_VERSION = "1.0.0"
HOST = "127.0.0.1"
DEFAULT_PORT = 8765
MCP_PROTOCOL_VERSION = "2025-06-18"
CLIENT_INFO = {"name": "local-ai-chat-mcp-bridge", "version": BRIDGE_VERSION}
BASE_DIR = os.path.dirname(os.path.abspath(__file__))


def _pick_html():
    """index.html(배포용 이름)을 먼저, 없으면 local-ai-chat.html(로컬 파일 이름)을 쓴다."""
    for name in ("index.html", "local-ai-chat.html"):
        p = os.path.join(BASE_DIR, name)
        if os.path.isfile(p):
            return p
    return os.path.join(BASE_DIR, "index.html")


HTML_FILE = _pick_html()
# 사이트에서 내려받을 수 있는 동반 파일 (프로젝트 루트의 같은 이름 파일만 서빙)
STATIC_FILES = {
    "/config.js": "config.js",
    "/mcp-bridge.py": "mcp-bridge.py",
    "/mcp-config.example.json": "mcp-config.example.json",
    "/start-local-ai.bat": "start-local-ai.bat",
}
DEFAULT_CONFIG = os.path.join(BASE_DIR, "mcp-config.json")
DEFAULT_OLLAMA = "http://localhost:11434"
MAX_BODY_BYTES = 2 * 1024 * 1024

_log_lock = threading.Lock()


def log(msg: str) -> None:
    stamp = time.strftime("%H:%M:%S")
    with _log_lock:
        try:
            print(f"[{stamp}] {msg}", flush=True)
        except Exception:
            pass


class MCPError(Exception):
    """사용자에게 그대로 보여 줄 수 있는 한국어 오류 메시지를 담는다."""


# ======================================================================
# 환경변수 치환 (${VAR_NAME})
# ======================================================================
ENV_PATTERN = re.compile(r"\$\{([A-Za-z_][A-Za-z0-9_]*)\}")
LOCAL_CONFIG_COMMENT = (
    "로컬 전용 비밀값 파일입니다 (mcp-config.local.json). "
    "화면에서 입력한 API 키/토큰이 여기에만 저장되며, mcp-config.json 의 ${VAR} 로 참조됩니다. "
    "절대 공유·커밋·업로드하지 마세요."
)


def expand_env_string(text: str, missing: set, extra: dict = None) -> str:
    def repl(m):
        name = m.group(1)
        # 화면에서 저장한 로컬 비밀값(mcp-config.local.json)을 먼저, 그 다음 OS 환경변수
        if extra is not None and name in extra:
            return str(extra[name])
        val = os.environ.get(name)
        if val is None:
            missing.add(name)
            return ""
        return val

    return ENV_PATTERN.sub(repl, text)


def expand_env_any(value, missing: set, extra: dict = None):
    if isinstance(value, str):
        return expand_env_string(value, missing, extra)
    if isinstance(value, list):
        return [expand_env_any(v, missing, extra) for v in value]
    if isinstance(value, dict):
        return {str(k): expand_env_any(v, missing, extra) for k, v in value.items()}
    return value


# ======================================================================
# 읽기 전용 도구 추정 (자동 승인 옵션용 힌트)
# ======================================================================
_READ_VERBS = {
    "get", "list", "read", "search", "fetch", "query", "describe", "view", "find",
    "show", "check", "inspect", "lookup", "count", "status", "ping", "info", "browse",
    "preview", "analyze", "analyse", "download", "export", "resolve", "stats", "help",
}
_WRITE_VERBS = {
    "write", "create", "update", "delete", "remove", "set", "add", "publish", "generate",
    "build", "run", "execute", "exec", "send", "post", "put", "patch", "insert", "upload",
    "commit", "push", "merge", "cancel", "start", "stop", "enable", "disable", "clear",
    "reset", "install", "edit", "modify", "save", "apply", "rename", "move", "copy",
    "import", "deploy", "restart", "kill", "trigger", "invoke", "play", "click", "type",
}
_TOKEN_RE = re.compile(r"[A-Z]+(?=[A-Z][a-z])|[A-Z]?[a-z]+|[0-9]+")


def is_read_only_tool(tool: dict) -> bool:
    """MCP annotations.readOnlyHint 가 있으면 그걸 믿고, 없으면 이름으로만 추정한다."""
    ann = tool.get("annotations")
    if isinstance(ann, dict) and isinstance(ann.get("readOnlyHint"), bool):
        return ann["readOnlyHint"]
    name = str(tool.get("name") or "")
    tokens = [t.lower() for t in _TOKEN_RE.findall(name.replace("-", "_"))]
    if not tokens:
        return False
    if any(t in _WRITE_VERBS for t in tokens):
        return False
    return any(t in _READ_VERBS for t in tokens)


# ======================================================================
# stdio MCP 클라이언트 (JSON-RPC 2.0, 줄바꿈 구분 / Content-Length 모두 지원)
# ======================================================================
class StdioClient:
    def __init__(self, command: str, args, env, cwd=None, init_timeout=30.0):
        self.command = command
        self.args = list(args or [])
        self.env = dict(env or {})
        self.cwd = cwd or None
        self.init_timeout = float(init_timeout)
        self.proc = None
        self._pending = {}
        self._seq = 0
        self._lock = threading.Lock()
        self._closed = False
        self._stderr = collections.deque(maxlen=20)
        self.server_info = None
        self.protocol_version = None

    # ---- process lifecycle ----
    def start(self):
        if not self.command:
            raise MCPError("stdio 서버에 command 가 설정되어 있지 않습니다.")
        cmd = str(self.command)
        args = list(self.args)
        full_env = os.environ.copy()
        for k, v in self.env.items():
            full_env[str(k)] = str(v)
        if os.name == "nt":
            exe = shutil.which(cmd) or cmd
            if exe.lower().endswith((".cmd", ".bat")):
                comspec = os.environ.get("COMSPEC", "cmd.exe")
                inner = subprocess.list2cmdline([exe] + args)
                cmd, args = comspec, ["/d", "/s", "/c", inner]
            else:
                cmd = exe
        try:
            self.proc = subprocess.Popen(
                [cmd] + args,
                stdin=subprocess.PIPE,
                stdout=subprocess.PIPE,
                stderr=subprocess.PIPE,
                env=full_env,
                cwd=self.cwd,
                bufsize=0,
            )
        except FileNotFoundError:
            raise MCPError(f"명령을 찾을 수 없습니다: {self.command} (설치되어 있는지, PATH에 있는지 확인하세요)")
        except PermissionError as e:
            raise MCPError(f"명령을 실행할 권한이 없습니다: {self.command} ({e})")
        except OSError as e:
            raise MCPError(f"MCP 서버 프로세스를 시작하지 못했습니다: {e}")
        threading.Thread(target=self._read_stdout, daemon=True).start()
        threading.Thread(target=self._read_stderr, daemon=True).start()

    def _read_stderr(self):
        try:
            for line in iter(self.proc.stderr.readline, b""):
                txt = line.decode("utf-8", "replace").rstrip()
                if txt:
                    self._stderr.append(txt[:300])
        except Exception:
            pass

    def stderr_tail(self) -> str:
        return " | ".join(list(self._stderr)[-3:])

    def _read_stdout(self):
        stream = self.proc.stdout
        try:
            while True:
                line = stream.readline()
                if not line:
                    break
                low = line.lower()
                if low.startswith(b"content-length:"):
                    try:
                        length = int(line.split(b":", 1)[1].strip())
                    except Exception:
                        continue
                    while True:
                        h = stream.readline()
                        if not h or h in (b"\r\n", b"\n"):
                            break
                    body = stream.read(length)
                    self._handle_message(body)
                else:
                    stripped = line.strip()
                    if stripped:
                        self._handle_message(stripped)
        except Exception:
            pass
        finally:
            tail = self.stderr_tail()
            msg = "MCP 서버 프로세스가 종료되었습니다."
            if tail:
                msg += f" ({tail})"
            self._fail_all(msg)

    def _handle_message(self, raw):
        try:
            obj = json.loads(raw.decode("utf-8", "replace"))
        except Exception:
            return
        items = obj if isinstance(obj, list) else [obj]
        for it in items:
            if not isinstance(it, dict):
                continue
            rid = it.get("id")
            if rid is None or ("result" not in it and "error" not in it):
                continue  # 서버 알림/로그는 무시
            with self._lock:
                entry = self._pending.pop(rid, None)
            if entry is None:
                continue
            ev, box = entry
            box["response"] = it
            ev.set()

    def _fail_all(self, message):
        self._closed = True
        with self._lock:
            entries = list(self._pending.values())
            self._pending.clear()
        for ev, box in entries:
            box["error"] = MCPError(message)
            ev.set()

    def _write(self, msg):
        if self.proc is None or self.proc.poll() is not None:
            raise MCPError("MCP 서버 프로세스가 실행 중이 아닙니다." + (" " + self.stderr_tail() if self.stderr_tail() else ""))
        data = json.dumps(msg, ensure_ascii=False).encode("utf-8") + b"\n"
        try:
            self.proc.stdin.write(data)
            self.proc.stdin.flush()
        except (BrokenPipeError, OSError) as e:
            raise MCPError(f"MCP 서버로 요청을 보내지 못했습니다: {e}" + (" — " + self.stderr_tail() if self.stderr_tail() else ""))

    def notify(self, method, params=None):
        msg = {"jsonrpc": "2.0", "method": method}
        if params is not None:
            msg["params"] = params
        self._write(msg)

    def request(self, method, params=None, timeout=30.0):
        if self._closed:
            raise MCPError("MCP 서버 프로세스가 종료되었습니다." + (" " + self.stderr_tail() if self.stderr_tail() else ""))
        with self._lock:
            self._seq += 1
            rid = self._seq
            ev = threading.Event()
            box = {}
            self._pending[rid] = (ev, box)
        msg = {"jsonrpc": "2.0", "id": rid, "method": method}
        if params is not None:
            msg["params"] = params
        try:
            self._write(msg)
        except Exception:
            with self._lock:
                self._pending.pop(rid, None)
            raise
        if not ev.wait(timeout):
            with self._lock:
                self._pending.pop(rid, None)
            raise MCPError(f"MCP 서버 응답 시간 초과 ({method}, {int(timeout)}초)")
        if "error" in box:
            raise box["error"]
        resp = box.get("response") or {}
        if "error" in resp and resp["error"] is not None:
            err = resp["error"]
            msg_err = err.get("message") if isinstance(err, dict) else str(err)
            raise MCPError(f"MCP 서버 오류: {msg_err}")
        return resp.get("result") or {}

    # ---- MCP protocol ----
    def initialize(self):
        res = self.request(
            "initialize",
            {"protocolVersion": MCP_PROTOCOL_VERSION, "capabilities": {}, "clientInfo": CLIENT_INFO},
            timeout=self.init_timeout,
        )
        self.protocol_version = res.get("protocolVersion")
        self.server_info = res.get("serverInfo")
        try:
            self.notify("notifications/initialized")
        except Exception:
            pass
        return res

    def list_tools(self, timeout=30.0):
        tools = []
        cursor = None
        seen = set()
        for _ in range(50):
            params = {} if cursor is None else {"cursor": cursor}
            res = self.request("tools/list", params, timeout=timeout)
            for t in (res.get("tools") or []):
                if isinstance(t, dict) and t.get("name"):
                    tools.append(normalize_tool(t))
            cursor = res.get("nextCursor")
            if not cursor or cursor in seen:
                break
            seen.add(cursor)
        return tools

    def call_tool(self, name, arguments, timeout=120.0):
        return self.request("tools/call", {"name": name, "arguments": arguments or {}}, timeout=timeout)

    def close(self):
        self._closed = True
        proc = self.proc
        self.proc = None
        if proc is None:
            return
        try:
            if proc.poll() is None:
                try:
                    if proc.stdin:
                        proc.stdin.close()
                except Exception:
                    pass
                proc.terminate()
                try:
                    proc.wait(timeout=2)
                except Exception:
                    proc.kill()
        except Exception:
            pass
        self._fail_all("연결이 해제되었습니다.")


# ======================================================================
# Streamable HTTP / 레거시 SSE MCP 클라이언트
# ======================================================================
class HttpClient:
    def __init__(self, url: str, headers: dict, init_timeout=20.0):
        self.url = url
        self.headers = {str(k): str(v) for k, v in (headers or {}).items()}
        self.init_timeout = float(init_timeout)
        self.session_id = None
        self.protocol_version = None
        self.server_info = None
        self._seq = 0
        self._legacy = None

    # ---- low level ----
    def _post(self, payload, timeout):
        data = json.dumps(payload, ensure_ascii=False).encode("utf-8")
        req = urllib.request.Request(self.url, data=data, method="POST")
        req.add_header("Content-Type", "application/json")
        req.add_header("Accept", "application/json, text/event-stream")
        for k, v in self.headers.items():
            req.add_header(k, v)
        if self.session_id:
            req.add_header("Mcp-Session-Id", self.session_id)
        if self.protocol_version:
            req.add_header("MCP-Protocol-Version", self.protocol_version)
        return urllib.request.urlopen(req, timeout=timeout)

    @staticmethod
    def _match(data, rid):
        items = data if isinstance(data, list) else [data]
        for it in items:
            if isinstance(it, dict) and it.get("id") == rid:
                if it.get("error") is not None:
                    err = it["error"]
                    msg = err.get("message") if isinstance(err, dict) else str(err)
                    raise MCPError(f"MCP 서버 오류: {msg}")
                return it.get("result") or {}
        return None

    def _read_sse(self, resp, rid, timeout):
        deadline = time.time() + timeout
        data_lines = []
        while True:
            if time.time() > deadline:
                raise MCPError(f"MCP 서버 응답 시간 초과 (SSE, {int(timeout)}초)")
            raw = resp.readline()
            if not raw:
                break
            line = raw.decode("utf-8", "replace").rstrip("\r\n")
            if line == "":
                if data_lines:
                    payload = "\n".join(data_lines)
                    data_lines = []
                    try:
                        obj = json.loads(payload)
                    except Exception:
                        continue
                    got = self._match(obj, rid)
                    if got is not None:
                        return got
                continue
            if line.startswith(":"):
                continue
            if line.startswith("data:"):
                data_lines.append(line[5:].lstrip())
        # stream ended
        if data_lines:
            try:
                got = self._match(json.loads("\n".join(data_lines)), rid)
                if got is not None:
                    return got
            except MCPError:
                raise
            except Exception:
                pass
        raise MCPError("MCP 서버가 응답 없이 스트림을 닫았습니다.")

    def _rpc_streamable(self, method, params, timeout, notification=False):
        self._seq += 1
        rid = self._seq
        payload = {"jsonrpc": "2.0", "method": method}
        if params is not None:
            payload["params"] = params
        if not notification:
            payload["id"] = rid
        try:
            resp = self._post(payload, timeout)
        except urllib.error.HTTPError as e:
            body = ""
            try:
                body = e.read().decode("utf-8", "replace")[:300]
            except Exception:
                pass
            if e.code in (404, 405, 400) and self._legacy is None and method == "initialize":
                # 오래된 HTTP+SSE(2024-11-05) 서버일 수 있으니 레거시 방식으로 재시도
                self._legacy = LegacySseSession(self.url, self.headers, timeout)
                self._legacy.start()
                return self._legacy.request(method, params, timeout)
            if e.code in (401, 403):
                raise MCPError(
                    f"인증 실패 (HTTP {e.code}). API 키/토큰 환경변수가 올바른지 확인하세요."
                    + (f" — {body}" if body else "")
                )
            raise MCPError(f"HTTP {e.code} 오류로 MCP 서버에 연결하지 못했습니다." + (f" — {body}" if body else ""))
        except urllib.error.URLError as e:
            reason = getattr(e, "reason", e)
            raise MCPError(f"MCP 서버에 연결할 수 없습니다 ({self.url}): {reason}")
        except TimeoutError:
            raise MCPError(f"MCP 서버 연결 시간 초과 ({int(timeout)}초): {self.url}")
        except OSError as e:
            raise MCPError(f"MCP 서버에 연결할 수 없습니다 ({self.url}): {e}")

        with resp:
            sid = resp.headers.get("Mcp-Session-Id")
            if sid:
                self.session_id = sid
            ctype = (resp.headers.get("Content-Type") or "").lower()
            if notification:
                return None
            if "text/event-stream" in ctype:
                return self._read_sse(resp, rid, timeout)
            try:
                raw = resp.read().decode("utf-8", "replace")
            except Exception as e:
                raise MCPError(f"MCP 서버 응답을 읽지 못했습니다: {e}")
            if not raw.strip():
                return {}
            try:
                data = json.loads(raw)
            except Exception:
                raise MCPError("MCP 서버가 JSON 대신 이상한 응답을 보냈습니다: " + raw[:200])
            got = self._match(data, rid)
            if got is None:
                raise MCPError("MCP 서버 응답에 요청 id가 없습니다.")
            return got

    def rpc(self, method, params, timeout, notification=False):
        if self._legacy is not None:
            return self._legacy.request(method, params, timeout, notification)
        return self._rpc_streamable(method, params, timeout, notification)

    # ---- MCP protocol ----
    def initialize(self):
        res = self.rpc(
            "initialize",
            {"protocolVersion": MCP_PROTOCOL_VERSION, "capabilities": {}, "clientInfo": CLIENT_INFO},
            self.init_timeout,
        )
        self.protocol_version = res.get("protocolVersion")
        self.server_info = res.get("serverInfo")
        try:
            self.rpc("notifications/initialized", None, self.init_timeout, notification=True)
        except MCPError:
            pass
        return res

    def list_tools(self, timeout=30.0):
        tools = []
        cursor = None
        seen = set()
        for _ in range(50):
            params = {} if cursor is None else {"cursor": cursor}
            res = self.rpc("tools/list", params, timeout)
            for t in (res.get("tools") or []):
                if isinstance(t, dict) and t.get("name"):
                    tools.append(normalize_tool(t))
            cursor = res.get("nextCursor")
            if not cursor or cursor in seen:
                break
            seen.add(cursor)
        return tools

    def call_tool(self, name, arguments, timeout=120.0):
        return self.rpc("tools/call", {"name": name, "arguments": arguments or {}}, timeout)

    def close(self):
        if self._legacy is not None:
            try:
                self._legacy.close()
            except Exception:
                pass
            self._legacy = None
        sid = self.session_id
        self.session_id = None
        if sid:
            try:
                req = urllib.request.Request(self.url, method="DELETE")
                for k, v in self.headers.items():
                    req.add_header(k, v)
                req.add_header("Mcp-Session-Id", sid)
                urllib.request.urlopen(req, timeout=3).close()
            except Exception:
                pass


class LegacySseSession:
    """HTTP+SSE (2024-11-05) 방식의 MCP 서버용 최소 클라이언트."""

    def __init__(self, url, headers, timeout):
        self.url = url
        self.headers = headers or {}
        self.timeout = timeout
        self.endpoint = None
        self._endpoint_ev = threading.Event()
        self._pending = {}
        self._lock = threading.Lock()
        self._seq = 0
        self._resp = None
        self._closed = False
        self._error = None

    def start(self):
        threading.Thread(target=self._run, daemon=True).start()

    def _run(self):
        try:
            req = urllib.request.Request(self.url, method="GET")
            req.add_header("Accept", "text/event-stream")
            for k, v in self.headers.items():
                req.add_header(k, v)
            self._resp = urllib.request.urlopen(req, timeout=3600)
            data_lines = []
            while not self._closed:
                raw = self._resp.readline()
                if not raw:
                    break
                line = raw.decode("utf-8", "replace").rstrip("\r\n")
                if line == "":
                    if data_lines:
                        self._dispatch("\n".join(data_lines))
                        data_lines = []
                    continue
                if line.startswith(":"):
                    continue
                if line.startswith("data:"):
                    data_lines.append(line[5:].lstrip())
                elif line.startswith("event:"):
                    pass
        except Exception as e:
            self._error = e
        finally:
            self._endpoint_ev.set()
            self._fail_all("레거시 SSE 스트림이 닫혔습니다.")

    def _dispatch(self, payload):
        text = payload.strip()
        if not text:
            return
        if self.endpoint is None and text.startswith("http"):
            self.endpoint = text
            self._endpoint_ev.set()
            return
        if self.endpoint is None and text.startswith("/"):
            self.endpoint = urllib.parse.urljoin(self.url, text)
            self._endpoint_ev.set()
            return
        try:
            obj = json.loads(text)
        except Exception:
            return
        items = obj if isinstance(obj, list) else [obj]
        for it in items:
            if isinstance(it, dict) and it.get("id") is not None:
                with self._lock:
                    entry = self._pending.pop(it["id"], None)
                if entry:
                    ev, box = entry
                    box["response"] = it
                    ev.set()

    def _fail_all(self, msg):
        with self._lock:
            items = list(self._pending.values())
            self._pending.clear()
        for ev, box in items:
            box["error"] = MCPError(msg)
            ev.set()

    def request(self, method, params, timeout, notification=False):
        if not self._endpoint_ev.wait(min(timeout, 10)):
            err = self._error or "레거시 SSE 서버에서 endpoint 이벤트를 받지 못했습니다."
            raise MCPError(str(err))
        if self.endpoint is None:
            raise MCPError(f"레거시 SSE 서버 연결 실패: {self._error or 'endpoint 없음'}")
        self._seq += 1
        rid = self._seq
        payload = {"jsonrpc": "2.0", "method": method}
        if params is not None:
            payload["params"] = params
        if not notification:
            payload["id"] = rid
        ev = None
        box = {}
        if not notification:
            ev = threading.Event()
            with self._lock:
                self._pending[rid] = (ev, box)
        data = json.dumps(payload, ensure_ascii=False).encode("utf-8")
        req = urllib.request.Request(self.endpoint, data=data, method="POST")
        req.add_header("Content-Type", "application/json")
        for k, v in self.headers.items():
            req.add_header(k, v)
        try:
            urllib.request.urlopen(req, timeout=min(timeout, 15)).close()
        except Exception as e:
            raise MCPError(f"SSE 메시지 전송 실패: {e}")
        if notification:
            return None
        if not ev.wait(timeout):
            raise MCPError(f"MCP 서버 응답 시간 초과 ({method})")
        if "error" in box:
            raise box["error"]
        resp = box.get("response") or {}
        if resp.get("error") is not None:
            err = resp["error"]
            raise MCPError(f"MCP 서버 오류: {err.get('message') if isinstance(err, dict) else err}")
        return resp.get("result") or {}

    def close(self):
        self._closed = True
        try:
            if self._resp:
                self._resp.close()
        except Exception:
            pass
        self._fail_all("연결이 해제되었습니다.")


def normalize_tool(t: dict) -> dict:
    schema = t.get("inputSchema")
    if not isinstance(schema, dict):
        schema = {"type": "object", "properties": {}}
    ann = t.get("annotations") if isinstance(t.get("annotations"), dict) else {}
    return {
        "name": str(t.get("name")),
        "description": str(t.get("description") or ""),
        "inputSchema": schema,
        "annotations": ann,
    }


def flatten_tool_result(result) -> str:
    """MCP tools/call 결과(content 배열)를 사람/모델이 읽기 쉬운 텍스트로 펼친다."""
    if not isinstance(result, dict):
        return "" if result is None else str(result)
    parts = []
    content = result.get("content")
    if isinstance(content, list):
        for item in content:
            if not isinstance(item, dict):
                parts.append(str(item))
                continue
            kind = item.get("type")
            if kind == "text":
                parts.append(str(item.get("text", "")))
            elif kind == "image":
                parts.append(f"[이미지 결과: {item.get('mimeType', 'image')}]")
            elif kind == "audio":
                parts.append(f"[오디오 결과: {item.get('mimeType', 'audio')}]")
            elif kind == "resource":
                r = item.get("resource") or {}
                if r.get("text"):
                    parts.append(str(r.get("text")))
                else:
                    parts.append(f"[리소스: {r.get('uri', '')}]")
            elif kind == "resource_link":
                parts.append(f"[리소스 링크: {item.get('uri', '')}]")
            else:
                parts.append(json.dumps(item, ensure_ascii=False)[:2000])
    if not parts:
        if result.get("structuredContent") is not None:
            parts.append(json.dumps(result["structuredContent"], ensure_ascii=False, indent=2))
        else:
            parts.append(json.dumps(result, ensure_ascii=False, indent=2))
    return "\n".join(p for p in parts if p is not None and str(p) != "")


# ======================================================================
# 서버 런타임/매니저
# ======================================================================
class ServerRuntime:
    def __init__(self, sid: str, raw: dict, local_env: dict = None):
        self.id = sid
        self.raw = dict(raw or {})
        self.local_env = {str(k): str(v) for k, v in (local_env or {}).items()}
        self.name = str(self.raw.get("name") or sid)
        self.description = str(self.raw.get("description") or "")
        self.note = str(self.raw.get("note") or "")
        transport = str(self.raw.get("transport") or "").lower().strip()
        if not transport:
            transport = "stdio" if self.raw.get("command") else "http"
        if transport in ("stdio", "local"):
            self.transport = "stdio"
        elif transport in ("http", "streamable-http", "streamable_http", "sse", "http-sse", "remote"):
            self.transport = "http"
        else:
            self.transport = "stdio"
        self.enabled = bool(self.raw.get("enabled", False))
        self.status = "disconnected" if self.enabled else "disabled"
        self.error = None
        self.tools = []
        self.server_info = None
        self.protocol_version = None
        self.missing_env = []
        self.connected_at = None
        self.client = None
        self.lock = threading.RLock()

    def spec(self):
        """${ENV} 치환을 적용한 실행 스펙."""
        missing = set()
        out = {}
        if self.transport == "stdio":
            out["command"] = expand_env_string(str(self.raw.get("command") or ""), missing, self.local_env)
            out["args"] = expand_env_any(list(self.raw.get("args") or []), missing, self.local_env)
            env = expand_env_any(dict(self.raw.get("env") or {}), missing, self.local_env)
            out["env"] = {str(k): str(v) for k, v in env.items()}
            out["cwd"] = self.raw.get("cwd") or None
        else:
            out["url"] = expand_env_string(str(self.raw.get("url") or ""), missing, self.local_env)
            headers = expand_env_any(dict(self.raw.get("headers") or {}), missing, self.local_env)
            out["headers"] = {str(k): str(v) for k, v in headers.items()}
        out["missing"] = sorted(missing)
        return out

    def summary(self):
        tools = []
        if self.status == "connected":
            for t in self.tools:
                tools.append({
                    "name": t["name"],
                    "description": t.get("description", ""),
                    "readOnly": is_read_only_tool(t),
                    "inputSchema": t.get("inputSchema") or {"type": "object", "properties": {}},
                })
        return {
            "id": self.id,
            "name": self.name,
            "description": self.description,
            "note": self.note,
            "transport": self.transport,
            "enabled": self.enabled,
            "status": self.status,
            "error": self.error,
            "missingEnv": self.missing_env,
            "hasSecrets": bool(self.local_env),
            "secretVars": sorted(self.local_env.keys()),
            "toolCount": len(tools),
            "tools": tools,
            "connectedAt": self.connected_at,
        }


class MCPManager:
    def __init__(self, config_path: str):
        self.config_path = os.path.abspath(config_path)
        root, _ext = os.path.splitext(self.config_path)
        self.state_path = root + ".state.json"
        # 화면에서 입력한 비밀값(API 키/토큰)은 이 로컬 파일에만 저장한다 (mcp-config.json 에는 ${VAR} 참조만)
        self.local_path = root + ".local.json"
        self.lock = threading.RLock()
        self.servers = {}
        self.order = []
        self.local_envs = {}
        self.load_error = None
        self.ollama_url = DEFAULT_OLLAMA
        self.connect_timeout = 30.0
        self.tool_timeout = 120.0
        self.http_timeout = 25.0
        self.config_mtime = None
        self.reload()

    # ---- config / state ----
    def _read_local(self):
        """mcp-config.local.json (서버별 로컬 비밀값) 을 읽는다."""
        try:
            if os.path.isfile(self.local_path):
                with open(self.local_path, "r", encoding="utf-8-sig") as f:
                    lc = json.load(f)
                if isinstance(lc, dict) and isinstance(lc.get("servers"), dict):
                    out = {}
                    for sid, ent in lc["servers"].items():
                        if isinstance(ent, dict) and isinstance(ent.get("env"), dict):
                            out[str(sid)] = {str(k): str(v) for k, v in ent["env"].items() if isinstance(v, str)}
                    return out
        except Exception:
            pass
        return {}

    def _write_local(self, envs_by_sid: dict):
        payload = {"_comment": LOCAL_CONFIG_COMMENT, "servers": {}}
        for sid, env in envs_by_sid.items():
            if env:
                payload["servers"][str(sid)] = {"env": {str(k): str(v) for k, v in env.items()}}
        if not payload["servers"]:
            # 남은 비밀값이 없으면 파일을 지운다
            try:
                if os.path.isfile(self.local_path):
                    os.remove(self.local_path)
            except Exception as e:
                log(f"로컬 비밀값 파일 삭제 실패: {e}")
            return
        tmp = self.local_path + ".tmp"
        with open(tmp, "w", encoding="utf-8") as f:
            json.dump(payload, f, ensure_ascii=False, indent=2)
        try:
            os.chmod(tmp, 0o600)
        except Exception:
            pass
        os.replace(tmp, self.local_path)

    def reload(self):
        with self.lock:
            self.servers = {}
            self.order = []
            self.load_error = None
            if not os.path.isfile(self.config_path):
                self.load_error = (
                    f"설정 파일이 없습니다: {self.config_path} — 같은 폴더의 mcp-config.example.json 을 "
                    "mcp-config.json 으로 복사해 주세요."
                )
                return
            try:
                with open(self.config_path, "r", encoding="utf-8-sig") as f:
                    cfg = json.load(f)
                self.config_mtime = os.path.getmtime(self.config_path)
            except Exception as e:
                self.load_error = f"mcp-config.json 을 읽지 못했습니다: {e}"
                return
            if not isinstance(cfg, dict):
                self.load_error = "mcp-config.json 형식이 올바르지 않습니다 (최상위가 객체여야 합니다)."
                return
            env_ollama = os.environ.get("OLLAMA_URL")
            self.ollama_url = str(env_ollama or cfg.get("ollama_url") or DEFAULT_OLLAMA).rstrip("/")
            try:
                self.connect_timeout = float(cfg.get("connect_timeout_sec") or 30)
            except Exception:
                self.connect_timeout = 30.0
            try:
                self.tool_timeout = float(cfg.get("tool_timeout_sec") or 120)
            except Exception:
                self.tool_timeout = 120.0
            try:
                self.http_timeout = float(cfg.get("http_timeout_sec") or 25)
            except Exception:
                self.http_timeout = 25.0
            state = {}
            try:
                if os.path.isfile(self.state_path):
                    with open(self.state_path, "r", encoding="utf-8") as f:
                        st = json.load(f)
                    if isinstance(st, dict) and isinstance(st.get("enabled"), dict):
                        state = st["enabled"]
            except Exception:
                state = {}
            servers = cfg.get("servers")
            if not isinstance(servers, dict):
                self.load_error = "mcp-config.json 에 servers 객체가 없습니다."
                return
            self.local_envs = self._read_local()
            for sid, raw in servers.items():
                if not isinstance(raw, dict):
                    continue
                rt = ServerRuntime(str(sid), raw, self.local_envs.get(str(sid)))
                if str(sid) in state:
                    rt.enabled = bool(state[str(sid)])
                    rt.status = "disconnected" if rt.enabled else "disabled"
                try:
                    rt.missing_env = rt.spec()["missing"]
                except Exception:
                    rt.missing_env = []
                self.servers[str(sid)] = rt
                self.order.append(str(sid))

    def save_state(self):
        data = {"enabled": {sid: bool(self.servers[sid].enabled) for sid in self.order}}
        try:
            tmp = self.state_path + ".tmp"
            with open(tmp, "w", encoding="utf-8") as f:
                json.dump(data, f, ensure_ascii=False, indent=2)
            os.replace(tmp, self.state_path)
        except Exception as e:
            log(f"상태 저장 실패: {e}")

    def maybe_reload(self):
        try:
            if os.path.isfile(self.config_path):
                m = os.path.getmtime(self.config_path)
                if self.config_mtime is not None and m != self.config_mtime:
                    # 바뀐 설정이 있으면 연결을 모두 정리하고 다시 읽는다
                    self.disconnect_all()
                    self.reload()
        except Exception:
            pass

    # ---- 서버 추가/저장/삭제 (화면의 MCP 추가 모달에서 호출) ----
    def save_server(self, payload: dict):
        """서버 하나를 mcp-config.json 에 저장한다.

        - 리터럴 비밀값(헤더·env)은 mcp-config.local.json 에만 쓰고 설정에는 ${VAR} 참조를 남긴다.
        - 응답에는 비밀값을 절대 되돌려 주지 않는다 (summary 의 secretVars 이름 목록만).
        """
        if not isinstance(payload, dict):
            return {"ok": False, "error": "요청 형식이 올바르지 않습니다."}
        name = str(payload.get("name") or "").strip()[:80]
        sid_in = str(payload.get("id") or "").strip().lower()
        sid = re.sub(r"[^a-z0-9_-]+", "_", sid_in).strip("_-")[:40]
        if not sid:
            base = re.sub(r"[^a-z0-9]+", "_", (name or payload.get("command") or "").lower()).strip("_")[:28]
            if payload.get("url"):
                try:
                    host = urllib.parse.urlparse(str(payload.get("url"))).hostname or ""
                    cand = re.sub(r"[^a-z0-9]+", "_", host.lower()).strip("_")[:28]
                    if cand:
                        base = cand
                except Exception:
                    pass
            base = base or "mcp_server"
            sid = base
            n = 2
            with self.lock:
                existing = set(self.servers.keys()) | set(self._read_local().keys())
            while sid in existing and n <= 60:
                sid = (base[:34] + "_" + str(n))[:40]
                n += 1

        transport = str(payload.get("transport") or "").strip().lower()
        if transport not in ("http", "stdio"):
            transport = "http" if payload.get("url") else ("stdio" if payload.get("command") else "")
        if transport not in ("http", "stdio"):
            return {"ok": False, "error": "HTTP 주소(url) 또는 로컬 명령(command) 중 하나가 필요합니다."}

        try:
            with open(self.config_path, "r", encoding="utf-8-sig") as f:
                cfg = json.load(f)
            if not isinstance(cfg, dict):
                cfg = {}
        except Exception:
            cfg = {}
        servers = cfg.get("servers") if isinstance(cfg.get("servers"), dict) else {}

        envs_by_sid = self._read_local()
        local_env = dict(envs_by_sid.get(sid) or {})
        prev = servers.get(sid) if isinstance(servers.get(sid), dict) else {}

        entry = {
            "name": name or str(prev.get("name") or sid),
            "description": str(payload.get("description") or "")[:400],
            "note": str(payload.get("note") or "")[:800],
            "transport": transport,
            "enabled": bool(payload.get("enabled", True)),
        }

        if transport == "http":
            url = str(payload.get("url") or "").strip()
            if not url:
                return {"ok": False, "error": "HTTP 서버는 URL 이 필요합니다."}
            p = urllib.parse.urlparse(url)
            if p.scheme not in ("http", "https") or not p.netloc:
                return {"ok": False, "error": "URL 형식이 올바르지 않습니다: " + url}
            if any(ch.isspace() for ch in url):
                return {"ok": False, "error": "URL 에 공백이 있습니다."}
            headers_out = {}
            # HTTP 서버에서 헤더가 ${VAR} 로 참조하는 비밀값을 폼의 env 로 함께 넘겨받을 수 있다
            env_in_http = payload.get("env") if isinstance(payload.get("env"), dict) else {}
            for k, v in env_in_http.items():
                key = str(k).strip()
                if not re.match(r"^[A-Za-z_][A-Za-z0-9_]*$", key):
                    continue
                sval = str(v)
                if not sval or "${" in sval:
                    continue
                local_env[key] = sval[:8000]
            headers_in = payload.get("headers") if isinstance(payload.get("headers"), dict) else {}
            for k, v in headers_in.items():
                hname = str(k).strip()[:80]
                if not hname or not re.match(r"^[A-Za-z0-9!#$%&'*+.^_`|~-]+$", hname):
                    continue
                sval = str(v).strip()
                if not sval:
                    continue
                if "${" in sval:
                    headers_out[hname] = sval[:2000]
                    continue
                # 리터럴 비밀값 → 로컬 파일에 저장하고 ${VAR} 참조로 바꾼다
                prefix = ""
                secret = sval
                m = re.match(r"^(bearer|token|basic)\s+(.+)$", sval, re.I)
                if m:
                    prefix = m.group(1) + " "
                    secret = m.group(2).strip()
                var = "MCP_%s_%s" % (sid.upper().replace("-", "_"), re.sub(r"[^A-Za-z0-9]+", "_", hname).strip("_").upper())
                var = re.sub(r"_+", "_", var)[:60]
                local_env[var] = secret
                headers_out[hname] = (prefix + "${" + var + "}").strip()
            entry["url"] = url
            entry["headers"] = headers_out
        else:
            command = str(payload.get("command") or "").strip()[:400]
            if not command:
                return {"ok": False, "error": "stdio 서버는 command 가 필요합니다."}
            args_in = payload.get("args")
            if isinstance(args_in, str):
                args_list = [ln.strip() for ln in args_in.splitlines() if ln.strip()]
            elif isinstance(args_in, list):
                args_list = [str(a) for a in args_in if str(a).strip() != ""]
            else:
                args_list = []
            env_out = {}
            env_in = payload.get("env") if isinstance(payload.get("env"), dict) else {}
            for k, v in env_in.items():
                key = str(k).strip()
                if not re.match(r"^[A-Za-z_][A-Za-z0-9_]*$", key):
                    continue
                sval = str(v)
                if not sval:
                    continue
                if "${" in sval:
                    env_out[key] = sval[:4000]
                    continue
                local_env[key] = sval[:8000]
                env_out[key] = "${" + key + "}"
            entry["command"] = command
            entry["args"] = args_list[:60]
            entry["env"] = env_out
            if payload.get("cwd"):
                entry["cwd"] = str(payload.get("cwd"))[:400]

        servers[sid] = entry
        cfg["servers"] = servers

        with self.lock:
            for old in list(self.servers.values()):
                if old.id == sid:
                    try:
                        self.disconnect_all()
                    except Exception:
                        pass
            try:
                tmp = self.config_path + ".tmp"
                with open(tmp, "w", encoding="utf-8") as f:
                    json.dump(cfg, f, ensure_ascii=False, indent=2)
                os.replace(tmp, self.config_path)
            except Exception as e:
                return {"ok": False, "error": f"mcp-config.json 저장 실패: {e}"}

            if local_env:
                envs_by_sid[sid] = local_env
            else:
                envs_by_sid.pop(sid, None)
            try:
                self._write_local(envs_by_sid)
            except Exception as e:
                log(f"로컬 비밀값 저장 실패: {e}")

            self.disconnect_all()
            self.reload()
            rt = self.servers.get(sid)
            if rt is not None:
                with rt.lock:
                    rt.enabled = bool(entry["enabled"])
                    rt.status = "disconnected" if rt.enabled else "disabled"
                    rt.error = None
                    try:
                        rt.missing_env = rt.spec()["missing"]
                    except Exception:
                        rt.missing_env = []
            self.save_state()
            summary = rt.summary() if rt is not None else None
        return {"ok": True, "id": sid, "created": sid != sid_in, "server": summary}

    def delete_server(self, sid: str):
        sid = str(sid or "").strip()
        if not sid:
            return {"ok": False, "error": "삭제할 서버 id 가 필요합니다."}
        with self.lock:
            try:
                with open(self.config_path, "r", encoding="utf-8-sig") as f:
                    cfg = json.load(f)
            except Exception as e:
                return {"ok": False, "error": f"mcp-config.json 을 읽지 못했습니다: {e}"}
            servers = cfg.get("servers") if isinstance(cfg.get("servers"), dict) else {}
            if sid not in servers:
                return {"ok": False, "error": "설정에 없는 서버입니다: " + sid}
            s = self.servers.get(sid)
            if s is not None:
                with s.lock:
                    self._disconnect_locked(s)
            del servers[sid]
            cfg["servers"] = servers
            try:
                tmp = self.config_path + ".tmp"
                with open(tmp, "w", encoding="utf-8") as f:
                    json.dump(cfg, f, ensure_ascii=False, indent=2)
                os.replace(tmp, self.config_path)
            except Exception as e:
                return {"ok": False, "error": f"mcp-config.json 저장 실패: {e}"}
            envs_by_sid = self._read_local()
            if sid in envs_by_sid:
                envs_by_sid.pop(sid, None)
                try:
                    self._write_local(envs_by_sid)
                except Exception as e:
                    log(f"로컬 비밀값 삭제 실패: {e}")
            self.disconnect_all()
            self.reload()
            self.save_state()
        return {"ok": True, "id": sid}

    # ---- connect / disconnect ----
    def _disconnect_locked(self, s: ServerRuntime):
        client = s.client
        s.client = None
        s.tools = []
        s.connected_at = None
        if client is not None:
            try:
                client.close()
            except Exception:
                pass

    def disconnect_all(self):
        with self.lock:
            for sid in self.order:
                s = self.servers[sid]
                with s.lock:
                    self._disconnect_locked(s)
                    s.status = "disconnected" if s.enabled else "disabled"
                    s.error = None

    def _make_client(self, s: ServerRuntime):
        spec = s.spec()
        s.missing_env = spec["missing"]
        if s.transport == "stdio":
            if spec["missing"]:
                raise MCPError("환경변수가 설정되지 않았습니다: " + ", ".join(spec["missing"]))
            if not spec["command"]:
                raise MCPError("stdio 서버에 command 가 없습니다.")
            client = StdioClient(
                spec["command"], spec["args"], spec["env"], cwd=spec["cwd"],
                init_timeout=max(self.connect_timeout, 5),
            )
            client.start()
            return client
        if not spec["url"]:
            raise MCPError("http 서버에 url 이 없습니다.")
        if spec["missing"]:
            raise MCPError(
                "환경변수가 설정되지 않았습니다: " + ", ".join(spec["missing"]) +
                " — PowerShell에서 setx 로 설정한 뒤 브리지/창을 다시 시작하세요."
            )
        parsed = urllib.parse.urlparse(spec["url"])
        if parsed.scheme not in ("http", "https") or not parsed.netloc:
            raise MCPError(f"url 형식이 올바르지 않습니다: {spec['url']}")
        return HttpClient(spec["url"], spec["headers"], init_timeout=self.http_timeout)

    def connect(self, sid: str):
        with self.lock:
            s = self.servers.get(sid)
        if s is None:
            return {"ok": False, "id": sid, "error": "설정에 없는 서버입니다."}
        with s.lock:
            if not s.enabled:
                return {"ok": False, "id": sid, "error": "서버가 꺼져 있습니다. 먼저 토글을 켜 주세요."}
            self._disconnect_locked(s)
            s.status = "connecting"
            s.error = None
            client = None
            try:
                client = self._make_client(s)
                client.initialize()
                tools = client.list_tools(timeout=max(self.connect_timeout, 10))
                s.client = client
                s.tools = tools
                s.server_info = client.server_info
                s.protocol_version = client.protocol_version
                s.status = "connected"
                s.error = None
                s.connected_at = time.time()
                log(f"[MCP] {s.id} 연결됨 · 도구 {len(tools)}개")
            except Exception as e:
                if client is not None:
                    try:
                        client.close()
                    except Exception:
                        pass
                s.client = None
                s.tools = []
                s.status = "error"
                s.error = str(e) if isinstance(e, MCPError) else f"연결 중 오류: {e}"
                log(f"[MCP] {s.id} 연결 실패: {s.error}")
            return {"ok": s.status == "connected", "id": sid, "error": s.error, "server": s.summary()}

    def connect_enabled(self):
        """켜져 있는 모든 서버를 동시에 연결한다."""
        with self.lock:
            ids = [sid for sid in self.order if self.servers[sid].enabled]
        results = {}

        def worker(x):
            results[x] = self.connect(x)

        threads = [threading.Thread(target=worker, args=(sid,), daemon=True) for sid in ids]
        for t in threads:
            t.start()
        for t in threads:
            t.join(timeout=self.connect_timeout + self.http_timeout + 15)
        return [results.get(sid) or {"ok": False, "id": sid, "error": "연결 시간 초과"} for sid in ids]

    def set_enabled(self, sid: str, enabled: bool):
        with self.lock:
            s = self.servers.get(sid)
        if s is None:
            return {"ok": False, "error": "설정에 없는 서버입니다."}
        with s.lock:
            if enabled:
                s.enabled = True
                if s.status == "disabled":
                    s.status = "disconnected"
                s.error = None
            else:
                s.enabled = False
                self._disconnect_locked(s)
                s.status = "disabled"
                s.error = None
        self.save_state()
        return {"ok": True, "server": s.summary()}

    def call_tool(self, sid: str, tool_name: str, arguments: dict):
        started = time.time()
        with self.lock:
            s = self.servers.get(sid)
        if s is None:
            return {"ok": False, "error": f"설정에 없는 MCP 서버입니다: {sid}", "duration_ms": 0}
        with s.lock:
            if not s.enabled:
                return {"ok": False, "error": f"'{s.name}' 서버가 꺼져 있습니다.", "duration_ms": 0}
            if s.status != "connected" or s.client is None:
                return {"ok": False, "error": f"'{s.name}' 서버가 연결되어 있지 않습니다. MCP 패널에서 다시 연결해 주세요.", "duration_ms": 0}
            known = any(t["name"] == tool_name for t in s.tools)
            if not known:
                return {"ok": False, "error": f"'{s.name}' 서버에 '{tool_name}' 도구가 없습니다.", "duration_ms": 0}
            client = s.client
            try:
                result = client.call_tool(tool_name, arguments if isinstance(arguments, dict) else {}, timeout=self.tool_timeout)
            except Exception as e:
                dur = int((time.time() - started) * 1000)
                msg = str(e) if isinstance(e, MCPError) else f"도구 실행 오류: {e}"
                return {"ok": False, "error": msg, "duration_ms": dur}
        dur = int((time.time() - started) * 1000)
        text = flatten_tool_result(result)
        is_error = bool(isinstance(result, dict) and result.get("isError"))
        return {
            "ok": True,
            "server": sid,
            "tool": tool_name,
            "duration_ms": dur,
            "isError": is_error,
            "text": text,
            "content": result.get("content") if isinstance(result, dict) else None,
            "structuredContent": result.get("structuredContent") if isinstance(result, dict) else None,
        }

    # ---- payload ----
    def servers_payload(self):
        with self.lock:
            servers = [self.servers[sid].summary() for sid in self.order]
            total = 0
            for s in servers:
                if s["enabled"] and s["status"] == "connected":
                    total += s["toolCount"]
            return {
                "ok": True,
                "bridge": {
                    "name": BRIDGE_NAME,
                    "version": BRIDGE_VERSION,
                    "port": SERVER_PORT,
                    "configPath": self.config_path,
                    "localConfigPath": self.local_path,
                    "ollamaUrl": self.ollama_url,
                    "loadError": self.load_error,
                },
                "servers": servers,
                "toolsTotal": total,
            }

    def close(self):
        self.disconnect_all()


# ======================================================================
# HTTP 서버
# ======================================================================
SERVER_PORT = DEFAULT_PORT
MANAGER: MCPManager = None  # type: ignore


class BridgeHandler(BaseHTTPRequestHandler):
    server_version = "LocalAIChatMCPBridge/" + BRIDGE_VERSION
    protocol_version = "HTTP/1.0"

    # ---- helpers ----
    def log_message(self, fmt, *args):
        # 기본 액세스 로그는 소음이 많아 /mcp 요청만 자세히 남긴다
        try:
            if "/mcp/" in (self.path or ""):
                log("%s %s" % (self.command, self.path))
        except Exception:
            pass

    def _send_json(self, status, obj):
        body = json.dumps(obj, ensure_ascii=False).encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("Referrer-Policy", "no-referrer")
        self.send_header("Connection", "close")
        self.end_headers()
        try:
            self.wfile.write(body)
        except (BrokenPipeError, ConnectionResetError):
            pass

    def _send_text(self, status, text, ctype="text/plain; charset=utf-8"):
        body = text.encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("Connection", "close")
        self.end_headers()
        try:
            self.wfile.write(body)
        except (BrokenPipeError, ConnectionResetError):
            pass

    def _local_check(self):
        """Host/Origin 이 로컬(127.0.0.1/localhost)인지 검사한다. (DNS 리바인딩/외부 페이지 차단)"""
        host = (self.headers.get("Host") or "").strip().lower()
        hostname = host.split(":")[0].strip("[]")
        if hostname not in ("127.0.0.1", "localhost", "::1", ""):
            self._send_json(403, {"ok": False, "error": "로컬 주소(127.0.0.1/localhost)에서만 접근할 수 있습니다."})
            return False
        origin = self.headers.get("Origin")
        if origin:
            try:
                p = urllib.parse.urlparse(origin)
                if (p.hostname or "").lower() not in ("127.0.0.1", "localhost", "::1"):
                    self._send_json(403, {"ok": False, "error": "허용되지 않은 Origin 입니다."})
                    return False
            except Exception:
                self._send_json(403, {"ok": False, "error": "허용되지 않은 Origin 입니다."})
                return False
        return True

    def _read_json_body(self):
        try:
            length = int(self.headers.get("Content-Length") or 0)
        except ValueError:
            length = 0
        if length > MAX_BODY_BYTES:
            raise ValueError("요청 본문이 너무 큽니다.")
        raw = self.rfile.read(length) if length > 0 else b""
        if not raw:
            return {}
        try:
            data = json.loads(raw.decode("utf-8"))
        except Exception:
            raise ValueError("JSON 본문을 해석할 수 없습니다.")
        if not isinstance(data, dict):
            raise ValueError("JSON 본문은 객체여야 합니다.")
        return data

    # ---- GET ----
    def do_GET(self):
        parsed = urllib.parse.urlparse(self.path)
        path = parsed.path
        if path.startswith("/api/"):
            if not self._local_check():
                return
            self._proxy_ollama("GET")
            return
        if not self._local_check():
            return
        if path in ("/", "/index.html", "/local-ai-chat.html"):
            self._serve_html()
            return
        if path in STATIC_FILES:
            self._serve_static(STATIC_FILES[path])
            return
        if path == "/mcp/health":
            mgr = MANAGER
            self._send_json(200, {
                "ok": True,
                "name": BRIDGE_NAME,
                "version": BRIDGE_VERSION,
                "configExists": os.path.isfile(mgr.config_path),
                "servers": len(mgr.servers),
            })
            return
        if path == "/mcp/servers":
            try:
                MANAGER.maybe_reload()
                self._send_json(200, MANAGER.servers_payload())
            except Exception as e:
                self._send_json(500, {"ok": False, "error": f"서버 목록을 만들지 못했습니다: {e}"})
            return
        if path == "/favicon.ico":
            self._send_text(204, "")
            return
        self._send_json(404, {"ok": False, "error": "찾을 수 없는 경로입니다."})

    # ---- POST ----
    def do_POST(self):
        parsed = urllib.parse.urlparse(self.path)
        path = parsed.path
        if not self._local_check():
            return
        if path.startswith("/api/"):
            self._proxy_ollama("POST")
            return
        try:
            body = self._read_json_body()
        except ValueError as e:
            self._send_json(400, {"ok": False, "error": str(e)})
            return
        mgr = MANAGER
        if path == "/mcp/servers/toggle":
            sid = str(body.get("id") or "")
            if not sid:
                self._send_json(400, {"ok": False, "error": "서버 id 가 필요합니다."})
                return
            enabled = bool(body.get("enabled"))
            res = mgr.set_enabled(sid, enabled)
            self._send_json(200 if res.get("ok") else 404, res)
            return
        if path == "/mcp/servers/connect":
            sid = body.get("id")
            try:
                mgr.maybe_reload()
                if sid:
                    res = mgr.connect(str(sid))
                    self._send_json(200, res)
                else:
                    results = mgr.connect_enabled()
                    self._send_json(200, {"ok": True, "results": results})
            except Exception as e:
                self._send_json(500, {"ok": False, "error": f"연결 중 오류: {e}"})
            return
        if path == "/mcp/tools/call":
            sid = str(body.get("server") or "")
            tool = str(body.get("tool") or "")
            args = body.get("arguments")
            if args is None:
                args = {}
            if not isinstance(args, dict):
                self._send_json(400, {"ok": False, "error": "arguments 는 JSON 객체여야 합니다."})
                return
            if not sid or not tool:
                self._send_json(400, {"ok": False, "error": "server 와 tool 을 지정해야 합니다."})
                return
            res = mgr.call_tool(sid, tool, args)
            self._send_json(200, res)
            return
        if path == "/mcp/servers/save":
            res = mgr.save_server(body)
            self._send_json(200 if res.get("ok") else 400, res)
            return
        if path == "/mcp/servers/delete":
            sid = str(body.get("id") or "")
            res = mgr.delete_server(sid)
            self._send_json(200 if res.get("ok") else 404, res)
            return
        if path == "/mcp/reload":
            mgr.disconnect_all()
            mgr.reload()
            self._send_json(200, mgr.servers_payload())
            return
        self._send_json(404, {"ok": False, "error": "찾을 수 없는 경로입니다."})

    def do_OPTIONS(self):
        # CORS 사전 요청은 허용하지 않는다 (같은 출처의 화면만 사용)
        self._send_json(405, {"ok": False, "error": "지원하지 않는 메서드입니다."})

    # ---- static ----
    def _serve_static(self, filename):
        fp = os.path.join(BASE_DIR, filename)
        if not os.path.isfile(fp):
            self._send_json(404, {"ok": False, "error": "파일을 찾을 수 없습니다: " + filename})
            return
        try:
            with open(fp, "rb") as f:
                data = f.read()
        except Exception as e:
            self._send_text(500, f"파일을 읽지 못했습니다: {e}")
            return
        is_js = filename.endswith(".js")
        self.send_response(200)
        self.send_header("Content-Type", "application/javascript; charset=utf-8" if is_js else "text/plain; charset=utf-8")
        self.send_header("Content-Length", str(len(data)))
        self.send_header("Cache-Control", "no-store")
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("Referrer-Policy", "no-referrer")
        if not is_js:
            self.send_header("Content-Disposition", 'attachment; filename="%s"' % filename)
        self.send_header("Connection", "close")
        self.end_headers()
        try:
            self.wfile.write(data)
        except (BrokenPipeError, ConnectionResetError):
            pass

    def _serve_html(self):
        if not os.path.isfile(HTML_FILE):
            self._send_text(404, "local-ai-chat.html 파일을 찾을 수 없습니다.", "text/plain; charset=utf-8")
            return
        try:
            with open(HTML_FILE, "rb") as f:
                data = f.read()
        except Exception as e:
            self._send_text(500, f"HTML 파일을 읽지 못했습니다: {e}")
            return
        self.send_response(200)
        self.send_header("Content-Type", "text/html; charset=utf-8")
        self.send_header("Content-Length", str(len(data)))
        self.send_header("Cache-Control", "no-store")
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("Referrer-Policy", "no-referrer")
        self.send_header("Connection", "close")
        self.end_headers()
        try:
            self.wfile.write(data)
        except (BrokenPipeError, ConnectionResetError):
            pass

    # ---- Ollama proxy ----
    def _proxy_ollama(self, method):
        parsed = urllib.parse.urlparse(self.path)
        base = MANAGER.ollama_url.rstrip("/")
        tp = urllib.parse.urlparse(base)
        scheme = tp.scheme or "http"
        host = tp.hostname or "localhost"
        port = tp.port or (443 if scheme == "https" else 80)
        prefix = tp.path.rstrip("/")
        path_q = prefix + parsed.path + (("?" + parsed.query) if parsed.query else "")
        try:
            length = int(self.headers.get("Content-Length") or 0)
        except ValueError:
            length = 0
        body = None
        if length > 0:
            body = self.rfile.read(min(length, MAX_BODY_BYTES))
        headers = {}
        ctype = self.headers.get("Content-Type")
        if ctype:
            headers["Content-Type"] = ctype
        conn = None
        try:
            conn_cls = http.client.HTTPSConnection if scheme == "https" else http.client.HTTPConnection
            conn = conn_cls(host, port, timeout=600)
            conn.connect()
            conn.request(method, path_q, body=body, headers=headers)
            resp = conn.getresponse()
        except (ConnectionRefusedError, OSError) as e:
            if conn is not None:
                try:
                    conn.close()
                except Exception:
                    pass
            self._send_json(502, {
                "error": (
                    f"Ollama 서버에 연결할 수 없습니다 ({base}): {e}\n"
                    "작업 표시줄의 라마 아이콘을 확인하거나 PowerShell에서 ollama serve 를 실행하세요."
                )
            })
            return
        try:
            self.send_response(resp.status)
            self.send_header("Content-Type", resp.getheader("Content-Type") or "application/json; charset=utf-8")
            self.send_header("Cache-Control", "no-store")
            self.send_header("X-Content-Type-Options", "nosniff")
            self.send_header("Connection", "close")
            self.end_headers()
            while True:
                try:
                    chunk = resp.read(2048)
                except Exception:
                    break
                if not chunk:
                    break
                try:
                    self.wfile.write(chunk)
                    self.wfile.flush()
                except (BrokenPipeError, ConnectionResetError):
                    break
        finally:
            try:
                conn.close()
            except Exception:
                pass

    def do_DELETE(self):
        self._send_json(405, {"ok": False, "error": "지원하지 않는 메서드입니다."})


class BridgeServer(ThreadingHTTPServer):
    daemon_threads = True
    allow_reuse_address = True


def main(argv=None):
    global SERVER_PORT, MANAGER
    try:
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
        sys.stderr.reconfigure(encoding="utf-8", errors="replace")
    except Exception:
        pass
    ap = argparse.ArgumentParser(description="로컬 AI 채팅 MCP 브리지 (표준 라이브러리 전용)")
    ap.add_argument("--config", default=DEFAULT_CONFIG, help="mcp-config.json 경로")
    ap.add_argument("--port", type=int, default=DEFAULT_PORT, help="포트 (기본 8765, 127.0.0.1 에만 바인딩)")
    args = ap.parse_args(argv)

    SERVER_PORT = int(args.port)
    MANAGER = MCPManager(args.config)
    atexit.register(MANAGER.close)

    try:
        server = BridgeServer((HOST, SERVER_PORT), BridgeHandler)
    except OSError as e:
        print(f"[오류] 127.0.0.1:{SERVER_PORT} 포트를 열 수 없습니다: {e}")
        print("       이미 브리지가 실행 중이라면 브라우저에서 http://127.0.0.1:%d/local-ai-chat.html 을 여세요." % SERVER_PORT)
        return 1

    print("=" * 62)
    print("  로컬 AI 채팅 · MCP 브리지 시작")
    print("=" * 62)
    print(f"  주소         : http://127.0.0.1:{SERVER_PORT}/local-ai-chat.html")
    print(f"  설정 파일    : {MANAGER.config_path}")
    if MANAGER.load_error:
        print(f"  [설정] {MANAGER.load_error}")
    else:
        print(f"  MCP 서버     : {len(MANAGER.order)}개 (켜짐 {sum(1 for s in MANAGER.servers.values() if s.enabled)}개)")
    print(f"  Ollama 중계  : {MANAGER.ollama_url}")
    print("  이 창을 닫으면 브리지와 MCP 연결이 종료됩니다. (최소화해 두고 쓰세요)")
    print("=" * 62)

    try:
        server.serve_forever(poll_interval=0.25)
    except KeyboardInterrupt:
        print("\n종료합니다...")
    finally:
        try:
            server.server_close()
        except Exception:
            pass
        MANAGER.close()
    return 0


if __name__ == "__main__":
    sys.exit(main())
