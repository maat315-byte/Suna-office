@echo off
chcp 65001 >nul
rem 더블클릭: 핸드폰에서도 열 수 있게 켭니다. 컴퓨터 화면의 "핸드폰으로 열기" QR을 핸드폰으로 찍으세요.
cd /d "%~dp0"
where node >nul 2>nul
if errorlevel 1 (
  echo Node.js가 설치되어 있지 않습니다. https://nodejs.org 에서 설치한 뒤 다시 실행해 주세요.
  pause
  exit /b 1
)
node server.js --phone --open
pause
