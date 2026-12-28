#!/bin/bash
# Mac에서 더블클릭: 핸드폰에서도 열 수 있게 켭니다. 컴퓨터 화면의 "📱 핸드폰으로 열기" QR을 핸드폰으로 찍으세요.
cd "$(dirname "$0")" || exit 1
if ! command -v node >/dev/null 2>&1; then
  echo "Node.js가 설치되어 있지 않습니다. https://nodejs.org 에서 설치한 뒤 다시 실행해 주세요."
  read -r -p "엔터를 누르면 창이 닫힙니다."
  exit 1
fi
caffeinate -i node server.js --phone --open
