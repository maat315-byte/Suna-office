"""구간 계산: 수동 컷 + 무음 컷 → 살릴 구간(keep), 원본 시각 → 편집본 시각 변환."""
from __future__ import annotations

import re
import subprocess

Interval = tuple[float, float]


def parse_time(s: str | float | int) -> float:
    """'1:02.5' / '01:02:03' / '62.5' → 초."""
    if isinstance(s, (int, float)):
        return float(s)
    s = s.strip()
    parts = s.split(":")
    if not 1 <= len(parts) <= 3:
        raise ValueError(f"시간 형식 오류: {s}")
    total = 0.0
    for p in parts:
        total = total * 60 + float(p)
    return total


def parse_range(s: str) -> Interval:
    m = re.fullmatch(r"\s*([\d:.]+)\s*-\s*([\d:.]+)\s*", s)
    if not m:
        raise ValueError(f"구간 형식 오류 (예: 0:05-0:08.5): {s}")
    a, b = parse_time(m.group(1)), parse_time(m.group(2))
    if b <= a:
        raise ValueError(f"구간 끝이 시작보다 빠릅니다: {s}")
    return a, b


def merge(intervals: list[Interval], gap: float = 0.0) -> list[Interval]:
    out: list[list[float]] = []
    for a, b in sorted(intervals):
        if out and a <= out[-1][1] + gap:
            out[-1][1] = max(out[-1][1], b)
        else:
            out.append([a, b])
    return [(a, b) for a, b in out]


def subtract(base: list[Interval], remove: list[Interval]) -> list[Interval]:
    result = []
    for a, b in base:
        cur = [(a, b)]
        for ra, rb in remove:
            nxt = []
            for ca, cb in cur:
                if rb <= ca or ra >= cb:
                    nxt.append((ca, cb))
                    continue
                if ra > ca:
                    nxt.append((ca, ra))
                if rb < cb:
                    nxt.append((rb, cb))
            cur = nxt
        result.extend(cur)
    return result


def intersect(x: list[Interval], y: list[Interval]) -> list[Interval]:
    out = []
    for a, b in x:
        for c, d in y:
            s, e = max(a, c), min(b, d)
            if e > s:
                out.append((s, e))
    return merge(out)


def speech_from_words(words: list[dict], min_silence: float, padding: float,
                      duration: float) -> list[Interval]:
    """Whisper 단어 타임스탬프 → 말하는 구간. min_silence 보다 짧은 쉼은 유지."""
    spans = [(w["start"], w["end"]) for w in words if w["end"] > w["start"]]
    if not spans:
        return []
    merged = merge(spans, gap=min_silence)
    return merge([(max(0.0, a - padding), min(duration, b + padding)) for a, b in merged])


def speech_from_ffmpeg(path: str, noise_db: float, min_silence: float, padding: float,
                       duration: float) -> list[Interval]:
    """ffmpeg silencedetect 로 무음 구간을 찾고 그 나머지를 말 구간으로."""
    cmd = ["ffmpeg", "-hide_banner", "-nostats", "-i", str(path), "-vn",
           "-af", f"silencedetect=noise={noise_db}dB:d={min_silence}", "-f", "null", "-"]
    err = subprocess.run(cmd, capture_output=True, text=True).stderr
    starts = [float(x) for x in re.findall(r"silence_start: ([\d.]+)", err)]
    ends = [float(x) for x in re.findall(r"silence_end: ([\d.]+)", err)]
    silences = []
    for i, s in enumerate(starts):
        e = ends[i] if i < len(ends) else duration
        # 말 앞뒤 여유(padding)만큼 무음 구간을 줄인다
        s2, e2 = s + padding, e - padding
        if e2 > s2:
            silences.append((s2, e2))
    return subtract([(0.0, duration)], silences)


def build_keep(duration: float, trim: Interval | None, removes: list[Interval],
               speech: list[Interval] | None, min_segment: float) -> list[Interval]:
    base = [trim] if trim else [(0.0, duration)]
    base = [(max(0.0, a), min(duration, b)) for a, b in base]
    keep = subtract(base, merge(removes))
    if speech is not None:
        keep = intersect(keep, speech)
    return [(round(a, 3), round(b, 3)) for a, b in keep if b - a >= min_segment]


class TimeMap:
    """원본 시각을 컷 편집 후 시각으로 변환."""

    def __init__(self, keep: list[Interval]):
        self.keep = keep
        self.offsets = []
        acc = 0.0
        for a, b in keep:
            self.offsets.append(acc)
            acc += b - a
        self.total = acc

    def map(self, t: float, side: str = "start") -> float | None:
        for (a, b), off in zip(self.keep, self.offsets):
            if a <= t <= b:
                return off + (t - a)
        # 잘린 구간 안의 시각: start 는 다음 구간 시작으로, end 는 이전 구간 끝으로
        if side == "start":
            for (a, _), off in zip(self.keep, self.offsets):
                if a > t:
                    return off
            return None
        prev = None
        for (a, b), off in zip(self.keep, self.offsets):
            if b < t:
                prev = off + (b - a)
        return prev

    def map_span(self, s: float, e: float) -> Interval | None:
        ms, me = self.map(s, "start"), self.map(e, "end")
        if ms is None or me is None or me - ms < 0.05:
            return None
        return ms, me
