"""FFmpeg/FFprobe 실행 래퍼. 모든 명령과 실패 로그를 기록한다."""
from __future__ import annotations

import json
import logging
import shlex
import shutil
import subprocess
from pathlib import Path

log = logging.getLogger("sfedit")


class FFmpegError(RuntimeError):
    pass


def require_binaries() -> None:
    for b in ("ffmpeg", "ffprobe"):
        if not shutil.which(b):
            raise FFmpegError(f"{b} 를 찾을 수 없습니다. FFmpeg 를 설치하세요 (README 참고).")


def run_ffmpeg(args: list[str], desc: str, log_dir: Path | None = None) -> None:
    cmd = ["ffmpeg", "-hide_banner", "-y", "-loglevel", "error", "-stats", *args]
    log.info("▶ %s", desc)
    log.debug("CMD: %s", shlex.join(cmd))
    proc = subprocess.run(cmd, capture_output=True, text=True)
    if proc.returncode != 0:
        tail = "\n".join(proc.stderr.strip().splitlines()[-30:])
        if log_dir:
            safe = "".join(c if c.isalnum() else "_" for c in desc)[:40]
            (log_dir / f"ffmpeg_error_{safe}.log").write_text(
                shlex.join(cmd) + "\n\n" + proc.stderr, encoding="utf-8")
        log.error("FFmpeg 실패 (%s):\n%s", desc, tail)
        raise FFmpegError(f"FFmpeg 단계 실패: {desc}")


def probe(path: str | Path) -> dict:
    cmd = ["ffprobe", "-v", "error", "-print_format", "json",
           "-show_format", "-show_streams", str(path)]
    proc = subprocess.run(cmd, capture_output=True, text=True)
    if proc.returncode != 0:
        raise FFmpegError(f"ffprobe 실패: {path}\n{proc.stderr.strip()}")
    data = json.loads(proc.stdout)
    v = next((s for s in data["streams"] if s["codec_type"] == "video"), None)
    a = next((s for s in data["streams"] if s["codec_type"] == "audio"), None)
    dur = float(data["format"].get("duration") or 0)
    info = {"duration": dur, "has_video": v is not None, "has_audio": a is not None}
    if v:
        info["width"], info["height"] = int(v["width"]), int(v["height"])
    return info


def escape_filter_path(p: str | Path) -> str:
    """subtitles/ass 필터 인자용 경로 이스케이프."""
    s = str(Path(p).resolve())
    return s.replace("\\", "\\\\").replace(":", "\\:").replace("'", "\\'").replace(",", "\\,")


def hex_to_ffmpeg(color: str) -> str:
    return "0x" + color.lstrip("#")


def font_file(pattern: str) -> str:
    """fontconfig 패턴(예: 'NanumGothic:style=Bold')을 실제 파일 경로로."""
    if Path(pattern).exists():
        return pattern
    try:
        out = subprocess.run(["fc-match", "-f", "%{file}", pattern],
                             capture_output=True, text=True, check=True).stdout.strip()
        if out:
            return out
    except (FileNotFoundError, subprocess.CalledProcessError):
        pass
    raise FFmpegError(f"폰트를 찾을 수 없습니다: {pattern}")
