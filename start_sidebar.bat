@echo off
chcp 65001 >nul
cd /d "%~dp0"

echo [1/2] 启动本地服务（保持此黑窗开着，关掉服务就停）...
start "SWCopilot-Server" cmd /k "python server.py"

timeout /t 2 /nobreak >nul

set "BROWSER="
if exist "%ProgramFiles%\Google\Chrome\Application\chrome.exe" set "BROWSER=%ProgramFiles%\Google\Chrome\Application\chrome.exe"
if not defined BROWSER if exist "%ProgramFiles(x86)%\Google\Chrome\Application\chrome.exe" set "BROWSER=%ProgramFiles(x86)%\Google\Chrome\Application\chrome.exe"
if not defined BROWSER if exist "%ProgramFiles(x86)%\Microsoft\Edge\Application\msedge.exe" set "BROWSER=%ProgramFiles(x86)%\Microsoft\Edge\Application\msedge.exe"
if not defined BROWSER if exist "%ProgramFiles%\Microsoft\Edge\Application\msedge.exe" set "BROWSER=%ProgramFiles%\Microsoft\Edge\Application\msedge.exe"

if not defined BROWSER (
  echo [x] 没找到 Chrome / Edge，请手动打开 http://127.0.0.1:8765
  pause
  exit /b 1
)

echo [2/2] 打开 380 宽的侧栏小窗：http://127.0.0.1:8765
start "" "%BROWSER%" --app=http://127.0.0.1:8765 --window-size=380,940

echo.
echo 下一步：点一下这个侧栏小窗，按 Win+Ctrl+T 把它置顶（PowerToys 的 Always On Top）。
echo 再按一次 Win+Ctrl+T 取消置顶。
pause
