"""테스트용 샘플 만들기: 16:9 원본(한국어 음성 + 무음 구간), 합성 BGM, 1:1 인트로 클립.

python tools/make_sample.py samples/
espeak-ng 가 필요합니다 (apt install espeak-ng).
"""
from __future__ import annotations

import subprocess
import sys
from pathlib import Path

SENTENCES = [
    ("안녕하세요. 오늘은 숏폼 영상을 자동으로 편집하는 방법을 알려드릴게요.", 2.5),
    ("먼저 원본 영상을 넣으면 말이 없는 구간을 찾아서 잘라냅니다.", 3.0),
    ("그 다음 위스퍼가 자막을 만들고 영어 번역도 함께 붙여줍니다.", 1.2),
    ("마지막으로 배경음악과 인트로, 아웃트로를 붙여서 세로 영상으로 완성합니다.", 2.8),
    ("구독과 좋아요 부탁드립니다. 감사합니다.", 2.0),
]
LEAD_SILENCE = 2.0


def sh(cmd: list[str]) -> None:
    r = subprocess.run(cmd, capture_output=True, text=True)
    if r.returncode:
        sys.exit(f"명령 실패: {' '.join(cmd)}\n{r.stderr[-2000:]}")


def main(out_dir: str) -> None:
    d = Path(out_dir)
    d.mkdir(parents=True, exist_ok=True)
    tmp = d / "_tts"
    tmp.mkdir(exist_ok=True)

    # 1) 문장별 TTS + 문장 뒤 무음 → 하나의 음성 트랙
    concat_list = []
    sil = tmp / "lead.wav"
    sh(["ffmpeg", "-y", "-f", "lavfi", "-i", "anullsrc=r=22050:cl=mono", "-t", str(LEAD_SILENCE), str(sil)])
    concat_list.append(sil)
    for i, (text, pause) in enumerate(SENTENCES):
        w = tmp / f"s{i}.wav"
        sh(["espeak-ng", "-v", "ko", "-s", "150", "-w", str(w), text])
        p = tmp / f"p{i}.wav"
        sh(["ffmpeg", "-y", "-f", "lavfi", "-i", "anullsrc=r=22050:cl=mono", "-t", str(pause), str(p)])
        concat_list += [w, p]
    lst = tmp / "list.txt"
    lst.write_text("".join(f"file '{x.resolve()}'\n" for x in concat_list))
    voice = tmp / "voice.wav"
    sh(["ffmpeg", "-y", "-f", "concat", "-safe", "0", "-i", str(lst), "-ar", "48000", "-ac", "2", str(voice)])
    # 실제 녹음처럼 아주 작은 배경 잡음 추가
    noisy = tmp / "voice_noise.wav"
    sh(["ffmpeg", "-y", "-i", str(voice), "-f", "lavfi", "-i", "anoisesrc=a=0.002:c=pink:r=48000",
        "-filter_complex", "[1:a]aformat=channel_layouts=stereo[n];[0:a][n]amix=inputs=2:duration=first:normalize=0",
        str(noisy)])

    # 2) 16:9 원본 영상 (움직이는 테스트 패턴 + 타임코드)
    sh(["ffmpeg", "-y", "-f", "lavfi", "-i", "testsrc2=s=1920x1080:r=30", "-i", str(noisy),
        "-vf", "drawtext=fontfile=/usr/share/fonts/truetype/nanum/NanumGothicBold.ttf:"
               "text='원본 16\\:9  %{pts\\:hms}':fontsize=64:fontcolor=white:box=1:boxcolor=black@0.5:"
               "x=(w-text_w)/2:y=60",
        "-shortest", "-c:v", "libx264", "-preset", "veryfast", "-crf", "23", "-pix_fmt", "yuv420p",
        "-c:a", "aac", "-b:a", "160k", str(d / "sample_input.mp4")])

    # 3) 합성 BGM (부드러운 코드 + 리듬), 20초 — 루프 재생 테스트용
    expr = ("0.18*sin(2*PI*220*t)*(0.6+0.4*sin(2*PI*0.5*t))"
            "+0.12*sin(2*PI*277.18*t)+0.10*sin(2*PI*329.63*t)"
            "+0.25*sin(2*PI*55*t)*exp(-8*mod(t,0.5))")
    sh(["ffmpeg", "-y", "-f", "lavfi", "-i", f"aevalsrc='{expr}|{expr}':s=48000:d=20",
        "-af", "afade=t=in:d=0.05,afade=t=out:st=19.9:d=0.1", "-c:a", "libmp3lame", "-b:a", "192k",
        str(d / "bgm.mp3")])

    # 4) 1:1 인트로 클립 (오디오 없음 → 정규화 테스트)
    sh(["ffmpeg", "-y", "-f", "lavfi", "-i", "mandelbrot=s=1080x1080:r=30", "-t", "1.5",
        "-vf", "drawtext=fontfile=/usr/share/fonts/truetype/nanum/NanumGothicBold.ttf:"
               "text='INTRO':fontsize=150:fontcolor=white:x=(w-text_w)/2:y=(h-text_h)/2,format=yuv420p",
        "-c:v", "libx264", "-preset", "veryfast", str(d / "intro_square.mp4")])
    print(f"샘플 생성 완료: {d.resolve()}")


if __name__ == "__main__":
    main(sys.argv[1] if len(sys.argv) > 1 else "samples")
