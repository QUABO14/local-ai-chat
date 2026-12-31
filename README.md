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

## MCP 브리지 (선택 — 파일·브라우저·GitHub 도구)

사이트의 **MCP 도구** 패널이나 **설정 → 함께 받는 파일**에서 아래 3개 파일을 내려받아 한 폴더에 두고
`start-local-ai.bat` 을 더블클릭하세요.

| 파일 | 설명 |
|---|---|
| `mcp-bridge.py` | Ollama 중계 + MCP 브리지 (Python 3 필요) |
| `mcp-config.example.json` | MCP 서버 설정 예시 (bat이 `mcp-config.json` 으로 자동 복사) |
| `start-local-ai.bat` | `http://127.0.0.1:8765` 로 화면을 열고 브리지를 켭니다 |

브리지는 `127.0.0.1` 에만 열리고, 비밀 값은 `mcp-config.json` 이 아니라 환경변수(`${VAR}`)로 참조합니다.

## Google 로그인 (선택)

사이드바 아래 **Google로 로그인** 버튼 — Supabase Auth(무료)를 사용합니다. 로그인은 선택이며,
**대화는 로그인 여부와 상관없이 항상 이 브라우저에만 저장**됩니다. (게스트 모드 그대로 사용 가능)

켜는 방법: `config.js` 의 두 값만 채우면 됩니다.

```js
window.LOCAL_AI_CHAT_CONFIG = {
  supabaseUrl: 'https://<프로젝트-ref>.supabase.co',
  supabaseAnonKey: '<anon publishable key>'
};
```

1. Supabase 무료 프로젝트를 만듭니다. (Free 플랜: 활성 프로젝트 2개까지)
2. **Project Settings → API** 에서 `Project URL` 과 `anon public` 키를 `config.js` 에 넣습니다.
3. **Authentication → Providers → Google** 을 켜고, Google Cloud Console 에서 만든 OAuth 2.0 클라이언트의
   Client ID / Client Secret 을 넣습니다.
   - Google Cloud Console → **승인된 리디렉션 URI** 에 `https://<프로젝트-ref>.supabase.co/auth/v1/callback` 추가
4. **Authentication → URL Configuration → Redirect URLs** 에 사이트 주소(예: `https://local-ai-chat.vercel.app`)를 추가합니다.
5. 값을 바꾼 뒤 Vercel에 다시 배포(push)하면 버튼이 바로 동작합니다.

값이 비어 있으면 버튼은 "아직 설정 전" 안내만 조용히 보여 주고, 오류를 내지 않습니다.

## 배포 (Vercel)

이 저장소는 빌드가 없는 **정적 사이트**입니다. Vercel에서 `Import Git Repository` → `QUABO14/local-ai-chat` →
Framework Preset `Other`, Build Command 없음, Output Directory `.` 로 배포하면 끝입니다.
(`vercel.json` 이 다운로드 파일 3개의 Content-Type/첨부 헤더를 지정합니다.)

## 파일 구성

```
index.html                 채팅 앱 (단일 파일, 외부 의존성 없음)
config.js                  Google 로그인 설정 (Supabase URL / anon key)
mcp-bridge.py              로컬 MCP 브리지 + Ollama 중계 (127.0.0.1:8765)
mcp-config.example.json    MCP 서버 설정 예시
start-local-ai.bat         Windows 런처 (브리지 실행 + 브라우저 열기)
vercel.json                정적 헤더 설정
```
