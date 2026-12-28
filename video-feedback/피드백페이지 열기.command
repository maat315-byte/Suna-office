#!/bin/bash
# Mac에서 더블클릭하면 피드백 페이지가 켜지고 브라우저가 열립니다.
cd "$(dirname "$0")" || exit 1
if ! command -v node >/dev/null 2>&1; then
  echo "Node.js가 설치되어 있지 않습니다. https://nodejs.org 에서 설치한 뒤 다시 실행해 주세요."
  read -r -p "엔터를 누르면 창이 닫힙니다."
  exit 1
fi
(sleep 1; open "http://127.0.0.1:4321") &
exec node server.js
