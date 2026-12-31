@echo off
chcp 65001 >nul
setlocal EnableExtensions
title 로컬 AI 채팅 (MCP 브리지)
cd /d "%~dp0"

rem ======================================================================
rem  로컬 AI 채팅 런처  (index.html, mcp-bridge.py 와 같은 폴더)
rem   1) mcp-config.json 이 없으면 mcp-config.example.json 을 복사해 만듭니다.
rem   2) Ollama http://localhost:11434 연결을 확인합니다.
rem   3) mcp-bridge.py 를 최소화된 창으로 띄워 127.0.0.1:8765 에서
rem      채팅 화면 + Ollama 중계 + MCP 도구 연결을 한 번에 제공합니다.
rem   4) 브라우저를 자동으로 엽니다.  Python이 없으면 HTML만 바로 엽니다.
rem   - 관리자 권한, 시스템 설정 변경, 인터넷 다운로드, 패키지 설치는 하지 않습니다.
rem ======================================================================

set "PORT=8765"
set "PAGE=%~dp0index.html"
if not exist "%PAGE%" set "PAGE=%~dp0local-ai-chat.html"
set "BRIDGE=%~dp0mcp-bridge.py"
set "CONFIG=%~dp0mcp-config.json"
set "EXAMPLE=%~dp0mcp-config.example.json"
set "URL=http://127.0.0.1:%PORT%/"
set "HEALTH=http://127.0.0.1:%PORT%/mcp/health"

if not exist "%PAGE%" (
  echo.
  echo  [오류] 이 bat 파일과 같은 폴더에 index.html 이 있어야 합니다.
  echo.
  pause
  exit /b 1
)

echo.
echo  ==============================================
echo   로컬 AI 채팅 + MCP 브리지 시작 준비 중...
echo  ==============================================
echo.

rem --- 1) MCP 설정 파일 자동 준비 ---------------------------------------
if not exist "%CONFIG%" (
  if exist "%EXAMPLE%" (
    copy /y "%EXAMPLE%" "%CONFIG%" >nul
    echo  [OK] mcp-config.example.json 을 mcp-config.json 으로 복사했습니다.
    echo       모든 MCP 서버는 기본 꺼짐 상태입니다. 채팅 화면의 MCP 버튼에서 켜세요.
    echo.
  ) else (
    echo  [알림] mcp-config.example.json 이 없어 mcp-config.json 을 자동으로 만들지 못했습니다.
    echo    채팅 화면과 일반 대화는 그대로 사용할 수 있습니다.
    echo.
  )
)

rem --- 2) Ollama 실행 확인 ---------------------------------------------
powershell -NoProfile -Command "try { $r = Invoke-WebRequest -UseBasicParsing -Uri 'http://localhost:11434/api/tags' -TimeoutSec 3; if ($r.StatusCode -eq 200) { exit 0 } else { exit 1 } } catch { exit 1 }" >nul 2>nul
if errorlevel 1 (
  echo  [알림] Ollama 서버가 응답하지 않습니다: http://localhost:11434
  echo    - 작업 표시줄 오른쪽 아래의 라마 아이콘을 확인하세요.
  echo    - 안 보이면 PowerShell 에서  ollama serve  를 실행하세요.
  echo    - 모델이 없다면  ollama pull qwen2.5:3b  로 먼저 받으세요.
  echo    채팅 화면은 그대로 엽니다.
  echo.
) else (
  echo  [OK] Ollama 연결 확인됨 - http://localhost:11434
  echo.
)

rem --- 3) 이미 브리지가 살아 있으면 재사용 ------------------------------
powershell -NoProfile -Command "try { $r = Invoke-WebRequest -UseBasicParsing -Uri '%HEALTH%' -TimeoutSec 2; if ($r.StatusCode -eq 200) { exit 0 } else { exit 1 } } catch { exit 1 }" >nul 2>nul
if not errorlevel 1 (
  echo  [OK] 이미 실행 중인 MCP 브리지를 그대로 사용합니다.
  echo.
  goto open
)

rem --- 4) Python 찾기 ---------------------------------------------------
set "PY="
py -3 -c "import sys" >nul 2>nul
if not errorlevel 1 set "PY=py -3"
if not defined PY (
  python -c "import sys" >nul 2>nul
  if not errorlevel 1 set "PY=python"
)
if not defined PY goto no_python
if not exist "%BRIDGE%" goto plain_server

echo  MCP 브리지를 최소화된 새 창으로 엽니다: http://127.0.0.1:%PORT%
echo  채팅을 마친 뒤 최소화된 "Local AI Chat MCP Bridge" 창은 닫아도 됩니다.
start "Local AI Chat MCP Bridge" /min cmd /k %PY% "%BRIDGE%" --port %PORT%

set /a TRIES=0
:wait_bridge
timeout /t 1 /nobreak >nul
powershell -NoProfile -Command "try { $r = Invoke-WebRequest -UseBasicParsing -Uri '%HEALTH%' -TimeoutSec 1; if ($r.StatusCode -eq 200) { exit 0 } else { exit 1 } } catch { exit 1 }" >nul 2>nul
if not errorlevel 1 goto open
set /a TRIES+=1
if %TRIES% LSS 8 goto wait_bridge
echo  [알림] 브리지 응답이 아직 없습니다. 첫 실행이 느리거나 오류가 났을 수 있어요.
echo    최소화된 "Local AI Chat MCP Bridge" 창을 복원해 메시지를 확인해 보세요.
echo    브라우저는 먼저 엽니다.
goto open

:plain_server
echo  로컬 서버를 최소화된 새 창으로 엽니다: http://127.0.0.1:%PORT%
echo  MCP 브리지 파일(mcp-bridge.py)이 없어 일반 서버로 엽니다.
echo  채팅을 마친 뒤 최소화된 "Local AI Chat Server" 창은 닫아도 됩니다.
start "Local AI Chat Server" /min cmd /c %PY% -m http.server %PORT% --bind 127.0.0.1
timeout /t 2 /nobreak >nul
goto open

:no_python
echo  [알림] Python 3 이 없어 HTML 파일을 브라우저로 바로 엽니다.
echo    이 경우 MCP 도구는 사용할 수 없습니다. (일반 대화는 가능)
echo    연결이 안 되면 PowerShell 에서  setx OLLAMA_ORIGINS "*"  실행 후
echo    Ollama 를 다시 시작하세요.
start "" "%PAGE%"
goto done

:open
echo  브라우저를 엽니다: %URL%
start "" "%URL%"

:done
echo.
echo  이 창은 닫아도 됩니다. 브라우저에서 채팅을 계속 사용하세요.
timeout /t 3 /nobreak >nul
endlocal
exit /b 0
