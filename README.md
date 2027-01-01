# 로컬 AI 채팅 (Local AI Chat)

내 PC에서 돌아가는 **Ollama**(`http://localhost:11434`)와 대화하는 웹 채팅 앱입니다.
브라우저만 있으면 바로 쓸 수 있고, 대화 내용은 **이 브라우저(localStorage)에만** 저장됩니다.

- **공개 사이트 (Vercel)**: https://local-ai-chat-quabo14s-projects.vercel.app
- **소스 (GitHub)**: https://github.com/QUABO14/local-ai-chat

## 바로 사용하기 (일반 채팅)

1. 사이트에 접속합니다. (로그인 없이 바로 사용 가능 — 게스트 모드)
2. PC에서 **Ollama**를 실행합니다. (작업 표시줄 오른쪽 아래 라마 아이콘)
3. 모델이 없다면 PowerShell에서 한 번만: `ollama pull qwen2.5:3b`
4. 처음 한 번, 사이트 주소를 Ollama에 허용합니다 (PowerShell):

   ```powershell
   setx OLLAMA_ORIGINS "https://local-ai-chat-quabo14s-projects.vercel.app"
   ```

   실행 후 작업 표시줄에서 Ollama를 **완전히 종료했다가 다시 실행**하세요.
   Chrome이 "로컬 네트워크 액세스" 권한을 물으면 **허용**을 누르세요.
5. 채팅 화면 왼쪽 위 점이 초록색이 되면 모델을 고르고 대화를 시작합니다.

> ⚠️ 사이트는 HTTPS라서 PC의 Ollama가 켜져 있지 않으면 "Ollama 연결 안됨"으로 표시됩니다.
> 이때는 위 2~4번을 확인하거나, 아래 **MCP 브리지**를 받아 로컬 주소(`http://127.0.0.1:8765`)로 여세요.

## 연결 진단 (원클릭 점검 · 명령어 복사)

채팅 화면 왼쪽 위의 **연결 상태 점**(●)을 누르면 **연결 진단** 패널이 열리고, 아래 4가지를 자동으로 점검합니다.

1. **Ollama 서버 응답** — `GET {서버 주소}/api/tags` (타임아웃·HTTP 403·응답 없음 구분)
2. **CORS · 출처 허용** — 지금 열린 사이트의 `origin`을 자동으로 넣은 `OLLAMA_ORIGINS` 안내, HTTPS 페이지 → HTTP Ollama 주의사항
3. **설치된 모델** — 0개면 `ollama pull qwen2.5:3b` 안내, 선택한 모델이 없으면 **사용하기** 버튼으로 바로 변경
4. **MCP 브리지 (선택 기능)** — `http://127.0.0.1:8765/mcp/health` 응답 확인. 꺼져 있어도 일반 채팅에는 지장 없음

실패하면 원인을 다음 중 하나로 분류해 보여 줍니다:
`미실행/포트 닫힘` · `CORS 또는 브라우저 로컬 네트워크 차단` · `HTTPS/혼합 콘텐츠/권한 차단` · `모델 없음` · `타임아웃` · `MCP 브리지 미실행`

점검 결과 아래에는 **Windows PowerShell / cmd / macOS·Linux** 탭별로 해결 명령어가 나오고,
현재 사이트의 `origin`이 자동으로 들어갑니다. 각 명령은 **복사** 버튼으로 바로 복사됩니다.

- 서버 주소 입력칸은 흔한 오타(`htttp://`, `http:/`, `http://` 생략)와 끝 슬래시를 자동으로 정리하고, **기본값**(`http://127.0.0.1:11434`) 버튼으로 되돌릴 수 있습니다.
- 연결이 안 된 상태에서 메시지를 보내면 `Failed to fetch` 대신 한 줄 원인과 **연결 진단 열기** 버튼이 바로 나타납니다.
- **설정** 모달의 주소 칸 아래 **다시 테스트** 버튼으로 저장 전 주소도 바로 확인할 수 있습니다(확인 중 / 성공 · 모델 N개 / 실패 · 원인).

## MCP 브리지 (선택 — 파일·브라우저·GitHub 도구)

사이트의 **MCP 도구** 패널이나 **설정 → 함께 받는 파일**에서 아래 3개 파일을 내려받아 한 폴더에 두고
`start-local-ai.bat` 을 더블클릭하세요.

| 파일 | 설명 |
|---|---|
| `mcp-bridge.py` | Ollama 중계 + MCP 브리지 (Python 3 필요) |
| `mcp-config.example.json` | MCP 서버 설정 예시 (bat이 `mcp-config.json` 으로 자동 복사) |
| `start-local-ai.bat` | `http://127.0.0.1:8765` 로 화면을 열고 브리지를 켭니다 |

브리지는 `127.0.0.1` 에만 열리고, 비밀 값은 `mcp-config.json` 이 아니라 환경변수(`${VAR}`)나
같은 폴더의 `mcp-config.local.json` 으로만 참조됩니다.

### MCP 서버 추가 — Codex / Claude 처럼 간단하게

브리지로 연 화면(`http://127.0.0.1:8765`)의 **MCP 도구** 패널 → **`+ MCP 추가`** 버튼:

- **원클릭 프리셋 6종** — `Roblox Studio` · `GitHub` · `ForgeGUI` · `Tripo 3D` · `Higgsfield` · `파일 시스템`.
  프리셋을 누르면 주소/명령이 자동으로 채워지고, 사용자는 **API 키만 붙여넣고 [저장하고 추가]** 하면 끝입니다.
  (Roblox Studio 는 키가 필요 없어 바로 추가됩니다.)
- **직접 추가** — 원하는 HTTP URL(+인증 헤더/키) 또는 로컬 stdio 명령어·인자·환경변수.
- **JSON 붙여넣기** — Claude Desktop · Cursor · Codex 에서 쓰던 `mcpServers` JSON 묶음을 그대로 붙여넣으면 한 번에 가져옵니다.
- 목록의 각 서버에 붙은 휴지통 버튼으로 삭제하면 그 서버의 저장된 키도 함께 지워집니다.

저장 API: `POST /mcp/servers/save`, `POST /mcp/servers/delete` (로컬 브리지 전용, `127.0.0.1` + 같은 출처만 허용).

**비밀값 처리** — 화면에서 입력한 API 키/토큰은 `mcp-config.json` 이 아니라 같은 폴더의
`mcp-config.local.json`(로컬 파일, POSIX 600)에만 저장되고 설정에는 `${VAR}` 참조만 남습니다.
`GET /mcp/servers` 응답에도 값은 절대 나오지 않습니다(변수 이름과 `hasSecrets` 여부만).
이 파일들은 `.gitignore` 에 있어 공개 저장소·Vercel 사이트로 나가지 않습니다.

## GitHub 로그인 (선택)

사이드바 아래 **GitHub로 로그인** 버튼 — Supabase Auth(무료)를 사용합니다. 로그인은 선택이며,
**대화는 로그인 여부와 상관없이 항상 이 브라우저에만 저장**됩니다. (게스트 모드 그대로 사용 가능)
로그인하면 GitHub 아바타·이름(또는 이메일)과 로그아웃 버튼이 표시됩니다.

현재 공개 사이트 상태: **GitHub 로그인 켜짐** (`githubLoginReady: true`, Supabase GitHub provider Enabled)

- 현재 Supabase 프로젝트 URL: `https://cthdopxxgygcyhubmkjj.supabase.co`
- GitHub OAuth Callback URL: `https://cthdopxxgygcyhubmkjj.supabase.co/auth/v1/callback`
- 로그인 후 돌아올 주소: `https://local-ai-chat-quabo14s-projects.vercel.app`, `http://127.0.0.1:8765`

```js
window.LOCAL_AI_CHAT_CONFIG = {
  supabaseUrl: 'https://<프로젝트-ref>.supabase.co',
  supabaseAnonKey: '<anon publishable key>',
  githubLoginReady: true,   // GitHub OAuth App 을 Supabase에 넣은 뒤 true 로
  googleLoginReady: false   // Google 로그인은 나중에 쓸 수 있게 자리만 남겨 둠
};
```

처음부터 켜는 방법:

1. Supabase 무료 프로젝트를 만듭니다. (Free 플랜: 활성 프로젝트 2개까지)
2. **Project Settings → API Keys** 에서 `Project URL` 과 `publishable` 키를 `config.js` 에 넣습니다.
3. GitHub → **Settings → Developer settings → OAuth Apps → New OAuth App**:
   - Homepage URL: 사이트 주소 (예: `https://local-ai-chat-quabo14s-projects.vercel.app`)
   - Authorization callback URL: `https://<프로젝트-ref>.supabase.co/auth/v1/callback`
   - Client ID 와 Client Secret 을 받습니다. (Client Secret 은 화면·저장소에 남기지 말고 Supabase에만 입력)
4. **Authentication → Sign In / Providers → GitHub** 를 켜고 Client ID / Client Secret 을 넣고 Save.
5. **Authentication → URL Configuration → Redirect URLs** 에 사이트 주소를 추가합니다.
6. `githubLoginReady: true` 로 바꿔 push 하면 Vercel 자동 재배포 후 버튼이 바로 동작합니다.

값이 비어 있거나 `githubLoginReady` 가 `false` 이면 버튼은 "설정 전 / 준비 중" 안내만 조용히 보여 주고,
오류를 내지 않습니다.


## 배포 (Vercel)

이 저장소는 빌드가 없는 **정적 사이트**입니다. Vercel에서 `Import Git Repository` → `QUABO14/local-ai-chat` →
Framework Preset `Other`, Build Command 없음, Output Directory `.` 로 배포하면 끝입니다.
(`vercel.json` 이 다운로드 파일 3개의 Content-Type/첨부 헤더를 지정합니다.)

## 파일 구성

```
index.html                 채팅 앱 (단일 파일, 외부 의존성 없음)
config.js                  로그인 설정 (Supabase URL / anon key / GitHub·Google 로그인 플래그)
mcp-bridge.py              로컬 MCP 브리지 + Ollama 중계 (127.0.0.1:8765)
mcp-config.example.json    MCP 서버 설정 예시
start-local-ai.bat         Windows 런처 (브리지 실행 + 브라우저 열기)
vercel.json                정적 헤더 설정
```
