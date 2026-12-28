@echo off
chcp 65001 >nul
rem 더블클릭하면 피드백 페이지가 켜지고 브라우저가 열립니다.
cd /d "%~dp0"
where node >nul 2>nul
if errorlevel 1 (
  echo Node.js가 설치되어 있지 않습니다. https://nodejs.org 에서 설치한 뒤 다시 실행해 주세요.
  pause
  exit /b 1
)
node server.js --open
pause
