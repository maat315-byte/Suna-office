# sfedit — 9:16 숏폼 자동편집기 (FFmpeg + Whisper)

가로·세로 아무 영상이나 넣으면 **명령 한 줄**로 아래 작업을 모두 처리합니다.

| 단계 | 하는 일 |
|---|---|
| 음성 인식 | Whisper(faster-whisper)로 단어 단위 타임스탬프 추출 |
| 무음 컷 | 말이 없는 구간을 자동으로 잘라냄 (Whisper 또는 FFmpeg 음량 기준) |
| 컷편집 | 지정한 구간 삭제(`--cut`), 사용 범위 지정(`--trim`) |
| 9:16 변환 | 1080×1920, 흐린 배경 채움 / 가운데 크롭 / 검은 여백 |
| 이중 자막 | 한국어 자막 + 영어 번역 자막을 영상에 입히고 `.srt` 파일로도 저장 |
| 인트로/아웃트로 | 영상 파일을 붙이거나, 문구만 주면 텍스트 카드를 자동 생성 |
| BGM | 반복 재생, 볼륨, 말할 때 자동으로 줄이기(덕킹), 페이드 인/아웃 |
| 렌더링 | H.264 + AAC, 음량 -14 LUFS 정규화, 웹 재생 최적화(faststart) |

편집 규칙(자막 폰트·크기·색·여백, BGM 볼륨, 무음 기준 등)은 모두 `configs/default.json`에 있습니다.

---

## 1. 설치

필요한 것: **Python 3.10+**, **FFmpeg(libass 포함)**, **한글 폰트**

```bash
# Ubuntu / Debian
sudo apt install ffmpeg fonts-nanum
# macOS
brew install ffmpeg && brew install --cask font-nanum-gothic

cd shortform
pip install -r requirements.txt      # faster-whisper
```

Whisper 모델은 처음 실행할 때 Hugging Face에서 자동으로 받습니다(`small` 약 480MB). 인터넷 연결이 필요합니다.

## 2. 가장 빠른 실행

```bash
cd shortform
python -m sfedit 원본.mp4
```

→ `원본_short.mp4`(9:16, 무음 컷 + 한/영 자막)와 `원본_short.ko.srt`, `원본_short.en.srt`가 생깁니다.

## 3. 전부 다 넣은 한 줄

```bash
python -m sfedit 원본.mp4 -o 결과.mp4 \
  --bgm music.mp3 --bgm-volume 0.15 \
  --intro intro.mp4 --outro-text "구독 & 좋아요" \
  --cut 0:05-0:08.5 --cut 1:10-1:12
```

## 4. 샘플로 직접 시험해 보기

```bash
sudo apt install espeak-ng            # 샘플 음성(TTS)용
python tools/make_sample.py samples   # 44초짜리 16:9 원본 + BGM + 1:1 인트로 생성
python -m sfedit samples/sample_input.mp4 -o out/demo.mp4 \
  --bgm samples/bgm.mp3 --intro samples/intro_square.mp4 --outro-text "구독 & 좋아요"
```

샘플 음성은 기계음 TTS라 한국어 인식 결과가 엉뚱하게 나옵니다. 이 샘플은 무음 컷, 자막 배치, 렌더링 확인용입니다.
사람 목소리로 녹음한 영상을 넣으면 정상적으로 인식됩니다.

## 5. 옵션

| 옵션 | 설명 |
|---|---|
| `-o 결과.mp4` | 출력 파일 (기본 `<원본>_short.mp4`) |
| `-c 규칙.json` | 편집 규칙 파일. 바꾸고 싶은 항목만 적으면 나머지는 기본값 |
| `--bgm 파일` / `--bgm-volume 0.15` | BGM, 볼륨(0~2) |
| `--intro 파일` / `--outro 파일` | 인트로·아웃트로 영상 (어떤 비율이든 9:16으로 맞춤) |
| `--intro-text "문구"` / `--outro-text "문구"` | 텍스트 카드 자동 생성 |
| `--cut 0:05-0:08.5` | 그 구간 삭제 (여러 번 사용 가능) |
| `--trim 0:02-1:30` | 이 범위만 사용 |
| `--no-silence-cut` | 무음 컷 끄기 |
| `--silence-method ffmpeg` | Whisper 대신 소리 크기로 무음 판단 (더 빠름) |
| `--no-subs` / `--mono` | 자막 끄기 / 한국어 자막만 |
| `--language en` / `--model medium` | Whisper 언어·모델 |
| `--sub-primary ko.srt --sub-secondary en.srt` | Whisper 대신 직접 만든 자막 사용 (**원본 영상 기준 시간**) |
| `--transcribe-only` | 렌더링 없이 원본 시간 기준 자막만 생성 (`<결과>.source.srt`, `<결과>.source.en.srt`) |
| `--dry-run` | 남길 구간과 자막만 출력 |
| `--keep-work` | 중간 파일 보존 |
| `-v` | 자세한 로그 |

## 6. 편집 규칙 JSON

`configs/default.json`을 복사해 바꾸고 싶은 값만 남기면 됩니다. 예: `configs/my_channel.json`

```json
{
  "subtitles": {
    "margin_bottom": 450,
    "primary":   { "font": "NanumSquareRound", "size": 80, "color": "#FFFFFF" },
    "secondary": { "size": 44, "color": "#7FE3FF" }
  },
  "bgm":   { "file": "assets/bgm.mp3", "volume": 0.12 },
  "outro": { "text": "구독 & 좋아요", "subtext": "@my_channel" },
  "silence": { "min_silence": 0.4, "padding": 0.12 }
}
```

```bash
python -m sfedit 원본.mp4 -c configs/my_channel.json
```

주요 항목:

| 키 | 뜻 | 기본값 |
|---|---|---|
| `output.width/height/fps` | 출력 해상도·프레임 | 1080 / 1920 / 30 |
| `output.crf`, `output.loudnorm`, `output.target_lufs` | 화질(낮을수록 고화질), 음량 정규화 | 20, true, -14 |
| `reframe.mode` | `blur` 흐린 배경 · `crop` 가운데 크롭 · `pad` 검은 여백 | blur |
| `silence.min_silence` | 이 길이(초) 이상 쉬면 잘라냄 | 0.6 |
| `silence.padding` | 말 앞뒤로 남길 여유(초) | 0.15 |
| `whisper.model` | tiny / base / small / medium / large-v3 | small |
| `whisper.translate_to_en` | 영어 번역 자막 만들기 | true |
| `subtitles.position` | bottom / center / top | bottom |
| `subtitles.margin_bottom`, `margin_side` | 자막 여백(px, 1080×1920 기준) | 380, 90 |
| `subtitles.max_chars_primary/secondary` | 한 줄 최대 글자 수 (한 화면 최대 2줄) | 16 / 34 |
| `subtitles.primary/secondary` | 폰트 이름, 크기, 굵게, 색, 외곽선, 그림자 | 나눔고딕 74 / 46 |
| `bgm.volume` | BGM 볼륨 (0~2) | 0.18 |
| `bgm.ducking`, `duck_ratio` | 말할 때 BGM 자동 감소, 감소 강도 | true, 8 |
| `bgm.cover_intro_outro` | 인트로·아웃트로에도 BGM | true |
| `intro/outro.text`, `subtext`, `duration` | 텍스트 카드 문구·길이 | 비어 있음 = 생략 |

폰트 이름은 `fc-list : family`로 확인할 수 있습니다.
설정 파일 안의 상대 경로(BGM 등)는 설정 파일이 있는 폴더를 기준으로 찾습니다.

## 7. 동작 방식

```
원본 ─▶ 16kHz 음성 추출 ─▶ Whisper 인식(단어 타임스탬프) ─▶ 구간별 영어 번역
                               │
        수동 컷/trim ──────────┼─▶ 남길 구간 계산 ─▶ 자막 시간을 편집본 기준으로 변환 ─▶ subs.ass
                               │
원본 ─▶ [구간 잘라 이어붙이기 → 9:16 변환 → 자막 입히기] ─▶ main.mp4
인트로/아웃트로 ─▶ 9:16 정규화 또는 텍스트 카드
[인트로 + main + 아웃트로] + BGM(반복·덕킹·페이드) ─▶ 음량 정규화 ─▶ 결과.mp4
```

- Whisper 결과는 `~/.cache/sfedit/`에 캐시되어, 같은 영상을 설정만 바꿔 다시 렌더링하면 인식을 건너뜁니다.
  (`SFEDIT_CACHE` 환경변수로 위치 변경 가능)
- 영어 자막은 한국어 구간마다 그 오디오만 잘라 번역하므로 두 자막의 시간이 항상 맞습니다.
  Whisper의 번역 기능은 **영어로만** 번역합니다.

## 8. 문제 해결

실행할 때마다 `<결과>_work/edit.log`에 모든 FFmpeg 명령과 오류가 기록됩니다.
FFmpeg 단계가 실패하면 `ffmpeg_error_*.log`에 전체 오류 출력이 남습니다.

| 증상 | 해결 |
|---|---|
| `ffmpeg 를 찾을 수 없습니다` | FFmpeg 설치 (1번) |
| 자막 글자가 □로 나옴 | 한글 폰트 설치, `fc-list \| grep -i nanum`으로 확인 |
| `No such filter: 'ass'` | libass가 포함된 FFmpeg 필요 (`ffmpeg -filters \| grep ass`) |
| Whisper 모델 다운로드 실패 | `huggingface.co`와 그 CDN 접속 허용 필요 |
| 말 앞뒤가 잘림 | `silence.padding`을 0.25 정도로 키우기 |
| 쉬는 부분이 너무 많이 남음 | `silence.min_silence`를 0.4로 낮추기 |
| 자막 오타 | 아래 "자막 고쳐서 다시 렌더링" 참고 |
| BGM이 너무 큼/작음 | `--bgm-volume` 또는 `bgm.volume` 조절 |

### 자막 고쳐서 다시 렌더링

```bash
python -m sfedit 원본.mp4 -o 결과.mp4 --transcribe-only      # 결과.source.srt / 결과.source.en.srt
# → 두 SRT 파일의 오타를 텍스트 편집기로 수정
python -m sfedit 원본.mp4 -o 결과.mp4 --sub-primary 결과.source.srt --sub-secondary 결과.source.en.srt
```

## 9. 파일 구조

```
shortform/
├── configs/default.json   편집 규칙
├── sfedit/
│   ├── cli.py             명령줄 + 전체 흐름
│   ├── config.py          설정 로딩·검증
│   ├── stt.py             Whisper 인식·번역·캐시
│   ├── timeline.py        컷/무음 구간 계산, 시간 변환
│   ├── subtitles.py       자막 조각내기, ASS/SRT 출력
│   ├── render.py          FFmpeg 렌더링
│   └── ffmpeg_utils.py    FFmpeg 실행·로그
├── tools/make_sample.py   테스트용 샘플 생성
└── requirements.txt
```
