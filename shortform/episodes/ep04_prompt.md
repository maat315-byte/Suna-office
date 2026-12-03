## 🛠️ 클로드 코드 Ep.4 제작 프롬프트
### 30초 초압축 · 브랜드 딥그린 스타일 통일판

### 복사용 프롬프트
`episodes/ep03.json`과 동일한 9:16 숏폼 파이프라인(1080x1920, 30fps, `tools/episode.py`)으로 **Ep.4「라훌의 물 칭찬 참사」** 영상을 **총 30초** 길이로 만들어줘. 설정 파일은 `episodes/ep04.json`으로 저장해줘.

**1. 디자인·레이아웃 규칙 (Ep.3 스타일 유지)**
- 상단 훅 배너 + 하단 자막 바 배경은 **브랜드 딥그린(#2C5530)**, 자막 바 상단 경계선과 영어 자막은 노란색 포인트.
- 자막은 `한글(흰색) / 로마자 발음(연회색) / 영어 뜻(노란색)` 3줄 구성, 긴 문장은 2초 이내로 분할.
- 자막 바 위치는 Ep.3과 동일(1300–1565px), 릴스 하단 UI 영역 침범 금지.
- 엔딩 카드 화살표는 텍스트 `→` 사용.

**2. 30초 타임라인 & 대본**
- **0–3초 [훅]** 상단 배너: `I praised the WATER... and the chef looked hurt?! 😳`
  - 라훌(국밥집, 숟가락 내려놓고 활짝 웃으며): "사장님! 물이 진짜 맛있어요!" (`sa-jang-nim! mu-ri jin-jja ma-si-sseo-yo!` / Boss! The water is really good!)
  - (사장님 표정 굳음·정적 효과음)
- **3–8초 [수습]** 린(급히 속삭이며): "잠깐! 식당에서 물만 칭찬하면 음식이 별로라는 뜻이에요!" (`jam-kkan! sik-dang-e-seo mul-man ching-chan-ha-myeon eum-si-gi byeol-lo-ra-neun tteu-si-e-yo!` / Wait! Praising only the water means the food wasn't good!)
- **8–18초 [핵심 2컷]**
  - 컷1: "물이 맛있네요 → 음식은 별로…" (`mu-ri ma-sin-ne-yo → eum-si-geun byeol-lo...` / "Nice water" → the food was meh...) — 한국 리뷰에서 쓰는 돌려 말하기 표시
  - 컷2: "칭찬은 메인 요리부터! → 국밥이 진짜 맛있어요" (`guk-ba-bi jin-jja ma-si-sseo-yo` / Praise the main dish first!)
- **18–25초 [해결]**
  - 라훌(다급하게 국밥 그릇 들며): "아… 국밥이 진짜 맛있어요! 물도요!" (`a... guk-ba-bi jin-jja ma-si-sseo-yo! mul-do-yo!` / Ah... the gukbap is amazing! The water too!)
  - 사장님(활짝 웃으며 공깃밥 추가): "오~ 잘 아네! 밥 더 줄게요~" (`o~ jal a-ne! bap deo jul-kke-yo~` / Oh~ you get it! Have more rice~)
- **25–30초 [저장용 요약 + CTA 엔딩 카드]**
  - 상단 요약: `물이 맛있네요 (Food was meh) vs 국밥이 맛있어요 (Real compliment)`
  - 하단 CTA: `YOUR TURN! Comment 맛있어요 ▼` / `→ Send to a friend who eats in Korea` / `Follow for Ep.5` / `@korean_essay`

**3. 소재 출처 (참고용)**
- 어썸코리아 `AbjmQnwcp74` "전세계에서 오직 한국어만 가능한 표현에 충격받은 외국인들"에 나온 식당 리뷰 "물이 참 맛있더라" 반어 표현을 바탕으로 한 소재. 장면·대사는 우리 채널 오리지널로 새로 작성.

**4. 소재(그림·음성)**
- 장면 그림 4개(0–3초 라훌 국밥집 / 3–8초 린 속삭임 / 18–21.5초 라훌 다급 / 21.5–25초 사장님 밥 추가)와 대사 음성이 있으면 `scenes[].image`, `cues[].voice`에 넣고, 없으면 Ep.3처럼 자리표시 화면으로 먼저 렌더링해줘.

파일명은 `output_ep04_v1.mp4`로 저장해줘.
