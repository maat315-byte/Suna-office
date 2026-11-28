# 선아님 비서실

A cute 3D clay-style personal assistant office dashboard.

- `index.html` — the dashboard. Six tabs: `🗺️ 전체 지도` plus the five rooms `🎯 지휘실` · `📋 프로젝트 운영팀` · `📣 마케팅 운영팀` · `💰 재무지원팀` · `☕ 라운지`. Tapping a room pin on the office map (or its tab) opens that room.
- `office-map.webp` / `office-map.png` — the office map artwork
- `apple-touch-icon.png` — home-screen icon (iOS: Share → Add to Home Screen)

Each room shows a `노션에서 이 부서 열기 ↗` button that opens that room's Notion page in a new tab,
plus that room's `2027 Q1` goals as a checklist, an inline `+ 할 일 추가` field for items you add
yourself (each with a `×` to delete it), and a memo pad. The Notion pages open only for their owner's logged-in account.

Check marks, the to-dos you add, the memo pad, and the motion toggle are saved only in the visitor's own browser
(`localStorage`, keys `suna_office_v5_*`). Nothing is sent anywhere, and the repository holds no accounts, no analytics, no personal data.
