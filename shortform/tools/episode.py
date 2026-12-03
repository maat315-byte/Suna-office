"""에피소드 JSON(장면·자막·효과음·엔딩 카드) → 9:16 숏폼 렌더링.

python tools/episode.py episodes/ep03.json

- scenes[].image 가 없으면 장면 설명이 적힌 자리표시 화면을 만든다 (그림을 넣고 다시 실행하면 완성본).
- cues[].voice 에 음성 파일을 넣으면 그 자막 시작 시각에 배치한다.
- 그래픽(배너·자막 바·카드)은 PIL 로 PNG 레이어를 만들고 FFmpeg 로 합성한다.
"""
from __future__ import annotations

import json
import subprocess
import sys
from pathlib import Path

from PIL import Image, ImageDraw, ImageFont

W, H, FPS = 1080, 1920, 30
NB = "/usr/share/fonts/truetype/nanum/NanumGothicBold.ttf"
NS = "/usr/share/fonts/truetype/nanum/NanumSquareB.ttf"
EMOJI = "/usr/share/fonts/truetype/noto/NotoColorEmoji.ttf"
COLORS = {"white": "#FFFFFF"}


def rgb(c: str, st: dict) -> str:
    return st.get(c) or COLORS.get(c) or c


def is_emoji(ch: str) -> bool:
    o = ord(ch)
    return o >= 0x1F000 or 0x2600 <= o <= 0x27BF or o == 0xFE0F


def split_runs(text: str):
    runs, cur, mode = [], "", None
    for ch in text:
        m = is_emoji(ch)
        if ch == "️":
            continue
        if mode is not None and m != mode:
            runs.append((cur, mode)); cur = ""
        cur += ch; mode = m
    if cur:
        runs.append((cur, mode))
    return runs


def emoji_img(ch: str, size: int) -> Image.Image:
    f = ImageFont.truetype(EMOJI, 109)
    im = Image.new("RGBA", (136, 128), (0, 0, 0, 0))
    ImageDraw.Draw(im).text((0, 0), ch, font=f, embedded_color=True)
    im = im.crop(im.getbbox() or (0, 0, 1, 1))
    return im.resize((int(im.width * size / im.height), size), Image.LANCZOS)


def draw_line(im: Image.Image, parts, cy: int, cx: int = W // 2, stroke=None):
    """parts: [(text, font_path, size, color)] — 가운데 정렬, 이모지 자동 처리. '|' 사이는 강조색(parts 에서 처리)."""
    d = ImageDraw.Draw(im)
    pieces = []
    for text, fp, size, color in parts:
        f = ImageFont.truetype(fp, size)
        for run, emo in split_runs(text):
            if emo:
                for ch in run:
                    e = emoji_img(ch, int(size * 1.05))
                    pieces.append(("img", e, e.width + size // 8))
            else:
                pieces.append(("txt", (run, f, color), d.textlength(run, font=f)))
    x = cx - sum(p[2] for p in pieces) / 2
    for kind, obj, w in pieces:
        if kind == "img":
            im.alpha_composite(obj, (int(x), int(cy - obj.height / 2)))
        else:
            run, f, color = obj
            kw = {"stroke_width": stroke[0], "stroke_fill": stroke[1]} if stroke else {}
            d.text((x, cy), run, font=f, fill=color, anchor="lm", **kw)
        x += w


def fit(text: str, size: int, maxw: int = 1000, fp: str = NB) -> int:
    d = ImageDraw.Draw(Image.new("RGBA", (1, 1)))
    while size > 30 and d.textlength(text, font=ImageFont.truetype(fp, size)) > maxw:
        size -= 2
    return size


def blank():
    return Image.new("RGBA", (W, H), (0, 0, 0, 0))


def make_placeholder(label: str, idx: int, st: dict, path: Path):
    im = Image.new("RGBA", (W, H), "#E9E2D6")
    d = ImageDraw.Draw(im)
    for y in range(H):  # 은은한 세로 그라데이션
        t = y / H
        d.line([(0, y), (W, y)], fill=(int(236 - 30 * t), int(226 - 34 * t), int(212 - 40 * t)))
    d.rounded_rectangle([90, 620, 990, 1180], 36, outline="#8A8178", width=5)
    draw_line(im, [(f"SCENE {idx + 1} · 그림 넣을 자리", NB, 46, "#6B6259")], 700)
    for i, ln in enumerate(label.split("\n")):
        draw_line(im, [(ln, NB, fit(ln, 54, 820), "#3A332D")], 820 + i * 80)
    draw_line(im, [(f"scenes[{idx}].image", NB, 34, "#8A8178")], 1110)
    im.convert("RGB").save(path)


def make_card(c: dict, st: dict, path: Path):
    im = Image.new("RGBA", (W, H), rgb("cream", st))
    g, y = rgb("green", st), rgb("yellow", st)
    draw_line(im, [(c["header"], NB, 50, g)], 330)
    draw_line(im, [(c["emoji"], NB, 170, g)], 560)
    draw_line(im, [(c["word"], NS, 190, y)], 820, stroke=(8, g))
    draw_line(im, [(c["rom"], NB, 52, "#8A8178")], 975)
    draw_line(im, [(c["mean"], NB, 62, g)], 1065)
    if c.get("warn"):
        draw_line(im, [(c["warn"], NB, 48, "#D9480F")], 1175)
    im.convert("RGB").save(path)


def make_end(e: dict, st: dict, path: Path):
    g, y = rgb("green", st), rgb("yellow", st)
    im = Image.new("RGBA", (W, H), g)
    d = ImageDraw.Draw(im)
    d.rounded_rectangle([70, 260, 1010, 640], 40, fill=rgb("cream", st))
    draw_line(im, [("Save this ▼", NB, 44, g)], 330)
    (w1, m1), (w2, m2) = e["summary"]
    draw_line(im, [(w1, NS, 96, y)], 440, cx=300, stroke=(5, g))
    draw_line(im, [(m1, NB, 40, g)], 545, cx=300)
    draw_line(im, [("vs", NB, 52, "#8A8178")], 450)
    draw_line(im, [(w2, NS, 96, y)], 440, cx=780, stroke=(5, g))
    draw_line(im, [(m2, NB, 40, g)], 545, cx=780)
    cy = 800
    for text, color, size in e["lines"]:
        parts = []
        for i, seg in enumerate(text.split("|")):  # |강조| 는 노란색
            if seg:
                parts.append((seg, NB, size, y if i % 2 else rgb(color, st)))
        draw_line(im, parts, cy)
        cy += int(size * 1.9)
    im.convert("RGB").save(path)


def make_banner(b: dict, st: dict, path: Path):
    im = blank()
    d = ImageDraw.Draw(im)
    g = rgb("green", st)
    cy = 330
    for text, color, size in b["lines"]:
        size = fit(text, size, 940)
        tw = d.textlength(text, font=ImageFont.truetype(NB, size)) + size * 0.6
        h = int(size * 1.45)
        d.rectangle([W / 2 - tw / 2 - 30, cy - h / 2, W / 2 + tw / 2 + 30, cy + h / 2], fill=g)
        draw_line(im, [(text, NB, size, rgb(color, st))], cy)
        cy += h
    im.save(path)


def make_cue(c: dict, st: dict, path: Path):
    im = blank()
    d = ImageDraw.Draw(im)
    t, b = st["bar_top"], st["bar_bottom"]
    d.rectangle([0, t, W, b], fill=rgb("green", st))
    d.rectangle([0, t, W, t + 8], fill=rgb("yellow", st))
    draw_line(im, [(c["ko"], NB, fit(c["ko"], 66), "#FFFFFF")], t + 68)
    draw_line(im, [(c["ro"], NB, fit(c["ro"], 34), rgb("romaji", st))], t + 140)
    draw_line(im, [(c["en"], NB, fit(c["en"], 58), rgb("yellow", st))], t + 205)
    im.save(path)


SFX = {
    "scratch": "anoisesrc=d=0.35:c=white:a=0.6,bandpass=f=1800:w=1400,afade=t=out:st=0.05:d=0.3",
    "ding": "sine=f=1318.5:d=0.35,afade=t=out:st=0.02:d=0.33,volume=0.35",
    "chime": "aevalsrc='0.3*sin(2*PI*1318.5*t)*exp(-6*t)+0.25*sin(2*PI*1975.5*t)*exp(-5*(t-0.12))*gte(t,0.12)':d=0.9",
}


def main(cfg_path: str):
    cfg_path = Path(cfg_path).resolve()
    cfg = json.loads(cfg_path.read_text(encoding="utf-8"))
    base = cfg_path.parent.parent  # shortform/
    st = cfg["style"]
    out = base / cfg["output"]
    work = out.with_name(out.stem + "_work")
    work.mkdir(parents=True, exist_ok=True)
    total = float(cfg["duration"])

    args, fc, n = [], [], 0
    # 1) 장면 배경
    vlabels = []
    for i, s in enumerate(cfg["scenes"]):
        d = s["end"] - s["start"]
        p = work / f"scene{i}.png"
        if s.get("image"):
            p = (cfg_path.parent / s["image"]).resolve()
        elif s.get("card"):
            make_card(s["card"], st, p)
        elif s.get("end_card"):
            make_end(cfg["end_card"], st, p)
        else:
            make_placeholder(s.get("label", ""), i, st, p)
        args += ["-loop", "1", "-framerate", str(FPS), "-t", f"{d:.3f}", "-i", str(p)]
        zoom = "" if (s.get("card") or s.get("end_card")) else \
            f",scale={int(W*1.06)}:{int(H*1.06)},crop={W}:{H}:'(iw-{W})/2':'(ih-{H})/2-{int(H*0.03)}*t/{d:.3f}'"
        fc.append(f"[{n}:v]scale={W}:{H}:force_original_aspect_ratio=increase,crop={W}:{H}{zoom},"
                  f"setsar=1,fps={FPS},format=yuv420p[s{i}]")
        vlabels.append(f"[s{i}]")
        n += 1
    fc.append("".join(vlabels) + f"concat=n={len(vlabels)}:v=1:a=0[bg]")
    cur = "bg"

    # 2) 배너·자막 레이어
    layers = []
    if cfg.get("banner"):
        p = work / "banner.png"; make_banner(cfg["banner"], st, p)
        layers.append((p, cfg["banner"]["start"], cfg["banner"]["end"]))
    for i, c in enumerate(cfg["cues"]):
        p = work / f"cue{i}.png"; make_cue(c, st, p)
        layers.append((p, c["start"], c["end"]))
    for i, (p, a, b) in enumerate(layers):
        args += ["-i", str(p)]
        fc.append(f"[{cur}][{n}:v]overlay=0:0:enable='between(t,{a},{b - 0.001})'[o{i}]")
        cur, n = f"o{i}", n + 1

    # 3) 오디오: 무음 바탕 + 대사 음성 + 효과음
    fc.append(f"anullsrc=r=48000:cl=stereo,atrim=duration={total}[sil]")
    amix = ["[sil]"]
    for i, c in enumerate(cfg["cues"]):
        if c.get("voice"):
            args += ["-i", str((cfg_path.parent / c["voice"]).resolve())]
            ms = int(c["start"] * 1000)
            fc.append(f"[{n}:a]aresample=48000,aformat=channel_layouts=stereo,adelay={ms}|{ms}[vo{i}]")
            amix.append(f"[vo{i}]"); n += 1
    for i, s in enumerate(cfg.get("sfx", [])):
        ms = int(s["t"] * 1000)
        fc.append(f"{SFX[s['type']]},aresample=48000,aformat=channel_layouts=stereo,adelay={ms}|{ms}[fx{i}]")
        amix.append(f"[fx{i}]")
    fc.append("".join(amix) + f"amix=inputs={len(amix)}:duration=first:normalize=0,"
              f"alimiter=limit=0.9[aout]")

    script = work / "filter.txt"
    script.write_text(";\n".join(fc), encoding="utf-8")
    cmd = ["ffmpeg", "-v", "error", "-y", *args, "-filter_complex_script", str(script),
           "-map", f"[{cur}]", "-map", "[aout]", "-t", str(total), "-r", str(FPS),
           "-c:v", "libx264", "-preset", "medium", "-crf", "18", "-pix_fmt", "yuv420p",
           "-c:a", "aac", "-b:a", "192k", "-movflags", "+faststart", str(out)]
    r = subprocess.run(cmd, capture_output=True, text=True)
    if r.returncode:
        (work / "error.log").write_text(r.stderr, encoding="utf-8")
        sys.exit(f"렌더링 실패 — {work / 'error.log'}\n{r.stderr[-1500:]}")
    missing = [i for i, s in enumerate(cfg["scenes"]) if not (s.get("image") or s.get("card") or s.get("end_card"))]
    nvo = sum(1 for c in cfg["cues"] if c.get("voice"))
    print(f"완료: {out}")
    if missing or nvo < len(cfg["cues"]):
        print(f"  자리표시 장면 {len(missing)}개 {missing}, 음성 {nvo}/{len(cfg['cues'])}개 — JSON 에 파일을 넣고 다시 실행하세요")


if __name__ == "__main__":
    main(sys.argv[1] if len(sys.argv) > 1 else "episodes/ep03.json")
