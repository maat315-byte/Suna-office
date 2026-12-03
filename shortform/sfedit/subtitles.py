"""자막 만들기: Whisper 결과 → 짧은 숏폼 자막 조각 → 한/영 이중 ASS + SRT."""
from __future__ import annotations

import re
from pathlib import Path

from .timeline import TimeMap


# ---------- 시간/텍스트 유틸 ----------

def _srt_ts(t: float) -> str:
    ms = int(round(t * 1000))
    h, ms = divmod(ms, 3_600_000)
    m, ms = divmod(ms, 60_000)
    s, ms = divmod(ms, 1000)
    return f"{h:02d}:{m:02d}:{s:02d},{ms:03d}"


def _ass_ts(t: float) -> str:
    cs = int(round(t * 100))
    h, cs = divmod(cs, 360_000)
    m, cs = divmod(cs, 6000)
    s, cs = divmod(cs, 100)
    return f"{h}:{m:02d}:{s:02d}.{cs:02d}"


def wrap(text: str, max_chars: int) -> list[str]:
    """공백 단위 줄바꿈. 한 단어가 너무 길면 글자 단위로 자른다."""
    lines, cur = [], ""
    for word in text.split():
        while len(word) > max_chars:
            if cur:
                lines.append(cur)
                cur = ""
            lines.append(word[:max_chars])
            word = word[max_chars:]
        if not cur:
            cur = word
        elif len(cur) + 1 + len(word) <= max_chars:
            cur += " " + word
        else:
            lines.append(cur)
            cur = word
    if cur:
        lines.append(cur)
    return lines


def parse_srt(path: str | Path) -> list[dict]:
    raw = Path(path).read_text(encoding="utf-8-sig")
    cues = []
    for block in re.split(r"\n\s*\n", raw.strip()):
        lines = block.strip().splitlines()
        for i, l in enumerate(lines):
            m = re.match(r"(\d+):(\d+):(\d+)[,.](\d+)\s*-->\s*(\d+):(\d+):(\d+)[,.](\d+)", l)
            if m:
                g = [int(x) for x in m.groups()]
                s = g[0] * 3600 + g[1] * 60 + g[2] + g[3] / 1000
                e = g[4] * 3600 + g[5] * 60 + g[6] + g[7] / 1000
                text = " ".join(x.strip() for x in lines[i + 1:] if x.strip())
                if text:
                    cues.append({"start": s, "end": e, "text": text})
                break
    return cues


# ---------- 조각내기 ----------

def chunk_segments(segments: list[dict], max_chars: int, max_dur: float) -> list[dict]:
    """Whisper 구간을 화면에 한 번에 보여줄 짧은 조각으로. 각 조각에 seg 인덱스 기록."""
    limit = max_chars * 2  # 최대 두 줄
    chunks = []
    for si, seg in enumerate(segments):
        words = seg.get("words") or [{"start": seg["start"], "end": seg["end"], "word": seg["text"]}]
        cur, cs, ce = "", None, None
        for w in words:
            token = w["word"].strip()
            if not token:
                continue
            cand = (cur + " " + token).strip()
            gap = (w["start"] - ce) if ce is not None else 0
            if cur and (len(cand) > limit or w["end"] - cs > max_dur or gap > 0.5):
                chunks.append({"start": cs, "end": ce, "text": cur, "seg": si})
                cur, cs = token, w["start"]
            else:
                cur = cand
                cs = w["start"] if cs is None else cs
            ce = w["end"]
        if cur:
            chunks.append({"start": cs, "end": ce, "text": cur, "seg": si})
    return chunks


def attach_secondary(chunks: list[dict], primary_segs: list[dict], secondary_segs: list[dict]) -> None:
    """번역 구간을 시간이 가장 많이 겹치는 원어 구간에 붙이고, 그 구간의 조각들에 글자 수 비율로 나눠 준다."""
    by_seg: dict[int, list[str]] = {}
    for ts in secondary_segs:
        best, best_ov = None, 0.0
        for i, ps in enumerate(primary_segs):
            ov = min(ts["end"], ps["end"]) - max(ts["start"], ps["start"])
            if ov > best_ov:
                best, best_ov = i, ov
        if best is None:  # 겹침이 없으면 가장 가까운 구간
            best = min(range(len(primary_segs)),
                       key=lambda i: abs(primary_segs[i]["start"] - ts["start"]), default=None)
        if best is not None:
            by_seg.setdefault(best, []).append(ts["text"])

    for si, texts in by_seg.items():
        words = " ".join(texts).split()
        mine = [c for c in chunks if c["seg"] == si]
        if not mine:
            continue
        total = sum(len(c["text"]) for c in mine) or 1
        pos = 0
        for k, c in enumerate(mine):
            if k == len(mine) - 1:
                n = len(words) - pos
            else:
                n = round(len(words) * len(c["text"]) / total)
            c["secondary"] = " ".join(words[pos:pos + n])
            pos += n


def cues_from_srt(primary: list[dict], secondary: list[dict] | None) -> list[dict]:
    out = [dict(c, seg=i) for i, c in enumerate(primary)]
    if secondary:
        attach_secondary(out, primary, secondary)
    return out


def remap(chunks: list[dict], tmap: TimeMap) -> list[dict]:
    out = []
    for c in chunks:
        span = tmap.map_span(c["start"], c["end"])
        if span:
            out.append({**c, "start": span[0], "end": span[1]})
    # 겹침 제거 + 너무 짧은 자막은 다음 자막 시작 전까지 늘림
    for i, c in enumerate(out):
        nxt = out[i + 1]["start"] if i + 1 < len(out) else tmap.total
        c["end"] = min(max(c["end"], c["start"] + 0.6), nxt)
    return [c for c in out if c["end"] - c["start"] >= 0.1]


# ---------- 출력 ----------

def _ass_color(hex_color: str, alpha: int = 0) -> str:
    h = hex_color.lstrip("#")
    r, g, b = h[0:2], h[2:4], h[4:6]
    return f"&H{alpha:02X}{b}{g}{r}".upper()


def _style(name: str, st: dict, align: int, margin_side: int, margin_v: int) -> str:
    return (f"Style: {name},{st['font']},{st['size']},{_ass_color(st['color'])},"
            f"{_ass_color(st['color'])},{_ass_color(st['outline_color'])},{_ass_color('#000000', 0x80)},"
            f"{-1 if st.get('bold') else 0},0,0,0,100,100,0,0,1,{st['outline']},{st['shadow']},"
            f"{align},{margin_side},{margin_side},{margin_v},1")


def _ass_escape(t: str) -> str:
    return t.replace("\\", "＼").replace("{", "(").replace("}", ")")


def write_ass(cues: list[dict], scfg: dict, width: int, height: int, path: Path) -> None:
    align = {"bottom": 2, "center": 5, "top": 8}[scfg.get("position", "bottom")]
    p, s = scfg["primary"], scfg["secondary"]
    lines = [
        "[Script Info]", "ScriptType: v4.00+", f"PlayResX: {width}", f"PlayResY: {height}",
        "WrapStyle: 2", "ScaledBorderAndShadow: yes", "YCbCr Matrix: TV.709", "",
        "[V4+ Styles]",
        "Format: Name, Fontname, Fontsize, PrimaryColour, SecondaryColour, OutlineColour, BackColour, "
        "Bold, Italic, Underline, StrikeOut, ScaleX, ScaleY, Spacing, Angle, BorderStyle, Outline, Shadow, "
        "Alignment, MarginL, MarginR, MarginV, Encoding",
        _style("Primary", p, align, scfg["margin_side"], scfg["margin_bottom"]),
        _style("Secondary", s, align, scfg["margin_side"], scfg["margin_bottom"]),
        "", "[Events]",
        "Format: Layer, Start, End, Style, Name, MarginL, MarginR, MarginV, Effect, Text",
    ]
    for c in cues:
        text = "\\N".join(_ass_escape(l) for l in wrap(c["text"], scfg["max_chars_primary"]))
        sec = c.get("secondary", "").strip() if scfg.get("bilingual", True) else ""
        if sec:
            sec_text = "\\N".join(_ass_escape(l) for l in wrap(sec, scfg["max_chars_secondary"]))
            text += "\\N{\\rSecondary}" + sec_text
        lines.append(f"Dialogue: 0,{_ass_ts(c['start'])},{_ass_ts(c['end'])},Primary,,0,0,0,,{text}")
    path.write_text("\n".join(lines) + "\n", encoding="utf-8")


def write_srt(cues: list[dict], path: Path, key: str = "text", offset: float = 0.0) -> None:
    blocks = []
    n = 0
    for c in cues:
        t = c.get(key, "").strip()
        if not t:
            continue
        n += 1
        blocks.append(f"{n}\n{_srt_ts(c['start'] + offset)} --> {_srt_ts(c['end'] + offset)}\n{t}\n")
    path.write_text("\n".join(blocks), encoding="utf-8")
