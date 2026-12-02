"""명령 한 줄 숏폼 자동편집.

python -m sfedit input.mp4 -o out.mp4 [--config my.json] [--bgm music.mp3] ...
"""
from __future__ import annotations

import argparse
import json
import logging
import os
import sys
import time
from pathlib import Path

from . import render, subtitles, timeline
from .config import load_config
from .ffmpeg_utils import FFmpegError, probe, require_binaries, run_ffmpeg

log = logging.getLogger("sfedit")


def setup_logging(log_file: Path, verbose: bool) -> None:
    log.setLevel(logging.DEBUG)
    log.handlers.clear()
    fh = logging.FileHandler(log_file, encoding="utf-8")
    fh.setLevel(logging.DEBUG)
    fh.setFormatter(logging.Formatter("%(asctime)s %(levelname)s %(message)s"))
    ch = logging.StreamHandler(sys.stderr)
    ch.setLevel(logging.DEBUG if verbose else logging.INFO)
    ch.setFormatter(logging.Formatter("%(message)s"))
    log.addHandler(fh)
    log.addHandler(ch)


def build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(prog="sfedit", description="9:16 숏폼 자동편집 (FFmpeg + Whisper)")
    p.add_argument("input", help="원본 영상")
    p.add_argument("-o", "--output", help="결과 파일 (기본: <원본>_short.mp4)")
    p.add_argument("-c", "--config", help="편집 규칙 JSON (기본: configs/default.json)")
    p.add_argument("--bgm", help="BGM 파일 (설정의 bgm.file 대신)")
    p.add_argument("--bgm-volume", type=float, help="BGM 볼륨 0~2")
    p.add_argument("--intro", help="인트로 영상 파일")
    p.add_argument("--outro", help="아웃트로 영상 파일")
    p.add_argument("--intro-text", help="인트로 텍스트 카드 문구")
    p.add_argument("--outro-text", help="아웃트로 텍스트 카드 문구")
    p.add_argument("--cut", action="append", default=[], metavar="START-END",
                   help="잘라낼 구간 (여러 번 지정 가능), 예: --cut 0:05-0:08.5")
    p.add_argument("--trim", metavar="START-END", help="사용할 범위만 남김, 예: 0:02-1:30")
    p.add_argument("--no-silence-cut", action="store_true", help="무음 컷 끄기")
    p.add_argument("--silence-method", choices=["whisper", "ffmpeg"])
    p.add_argument("--no-subs", action="store_true", help="자막 끄기")
    p.add_argument("--mono", action="store_true", help="이중 자막 대신 원어 자막만")
    p.add_argument("--sub-primary", metavar="SRT", help="원어 자막을 Whisper 대신 이 SRT 로 (원본 시간 기준)")
    p.add_argument("--sub-secondary", metavar="SRT", help="영어 자막을 Whisper 번역 대신 이 SRT 로")
    p.add_argument("--language", help="Whisper 언어 코드 (ko, en, ja ...)")
    p.add_argument("--model", help="Whisper 모델 (tiny/base/small/medium/large-v3)")
    p.add_argument("--transcribe-only", action="store_true", help="자막(SRT)만 만들고 렌더링 생략")
    p.add_argument("--dry-run", action="store_true", help="편집 계획만 출력")
    p.add_argument("--keep-work", action="store_true", help="중간 파일 유지")
    p.add_argument("-v", "--verbose", action="store_true")
    return p


def apply_cli_overrides(cfg: dict, a: argparse.Namespace) -> None:
    if a.bgm:
        cfg["bgm"]["file"] = a.bgm
    if a.bgm_volume is not None:
        cfg["bgm"]["volume"] = a.bgm_volume
    if a.intro:
        cfg["intro"]["file"] = a.intro
    if a.outro:
        cfg["outro"]["file"] = a.outro
    if a.intro_text:
        cfg["intro"]["text"] = a.intro_text
    if a.outro_text:
        cfg["outro"]["text"] = a.outro_text
    if a.cut:
        cfg["cut"]["remove"] = list(cfg["cut"]["remove"]) + a.cut
    if a.trim:
        cfg["cut"]["trim"] = a.trim
    if a.no_silence_cut:
        cfg["silence"]["enabled"] = False
    if a.silence_method:
        cfg["silence"]["method"] = a.silence_method
    if a.no_subs:
        cfg["subtitles"]["enabled"] = False
    if a.mono:
        cfg["subtitles"]["bilingual"] = False
    if a.language:
        cfg["whisper"]["language"] = a.language
    if a.model:
        cfg["whisper"]["model"] = a.model


def main(argv: list[str] | None = None) -> int:
    a = build_parser().parse_args(argv)
    src = Path(a.input).resolve()
    out = Path(a.output).resolve() if a.output else src.with_name(src.stem + "_short.mp4")
    work = out.with_name(out.stem + "_work")
    work.mkdir(parents=True, exist_ok=True)
    setup_logging(work / "edit.log", a.verbose)
    t0 = time.time()
    try:
        return run(a, src, out, work, t0)
    except (FFmpegError, FileNotFoundError, ValueError, RuntimeError) as e:
        log.error("✖ 실패: %s", e)
        log.error("  자세한 로그: %s", work / "edit.log")
        return 1
    except Exception:
        log.exception("✖ 예상치 못한 오류 — 아래 트레이스백과 %s 를 확인하세요", work / "edit.log")
        return 2


def run(a, src: Path, out: Path, work: Path, t0: float) -> int:
    require_binaries()
    cfg = load_config(a.config)
    apply_cli_overrides(cfg, a)
    (work / "config.resolved.json").write_text(json.dumps(cfg, ensure_ascii=False, indent=2), encoding="utf-8")

    if not src.exists():
        raise FileNotFoundError(f"입력 영상이 없습니다: {src}")
    info = probe(src)
    if not info["has_video"]:
        raise ValueError("입력에 영상 스트림이 없습니다")
    dur = info["duration"]
    log.info("입력: %s (%dx%d, %.1fs, 오디오=%s)", src.name, info["width"], info["height"],
             dur, "있음" if info["has_audio"] else "없음")

    # 1) Whisper 음성 인식 (무음 컷·자막 공용)
    scfg, sil, wcfg = cfg["subtitles"], cfg["silence"], cfg["whisper"]
    need_stt = info["has_audio"] and (
        (sil["enabled"] and sil["method"] == "whisper")
        or (scfg["enabled"] and not a.sub_primary)
        or (scfg["enabled"] and scfg.get("bilingual") and wcfg.get("translate_to_en") and not a.sub_secondary))
    segs, trans = [], []
    if need_stt:
        from . import stt
        wav = work / "audio16k.wav"
        run_ffmpeg(["-i", str(src), "-vn", "-ac", "1", "-ar", "16000", "-c:a", "pcm_s16le", str(wav)],
                   "음성 추출 (16kHz)", work)
        cache = Path(os.environ.get("SFEDIT_CACHE", Path.home() / ".cache" / "sfedit"))
        cache.mkdir(parents=True, exist_ok=True)
        segs = stt.run_whisper(wav, wcfg, cache)
        if (scfg["enabled"] and scfg.get("bilingual") and wcfg.get("translate_to_en")
                and not a.sub_secondary and (wcfg.get("language") or "") != "en"):
            trans = stt.translate_segments(wav, segs, wcfg, cache)

    # 2) 살릴 구간 계산
    removes = [timeline.parse_range(r) for r in cfg["cut"]["remove"]]
    trim = timeline.parse_range(cfg["cut"]["trim"]) if cfg["cut"]["trim"] else None
    speech = None
    if sil["enabled"] and info["has_audio"]:
        if sil["method"] == "whisper":
            from .stt import all_words
            speech = timeline.speech_from_words(all_words(segs), sil["min_silence"], sil["padding"], dur)
        else:
            speech = timeline.speech_from_ffmpeg(str(src), sil["noise_db"], sil["min_silence"],
                                                 sil["padding"], dur)
        if not speech:
            log.warning("말소리를 찾지 못해 무음 컷을 건너뜁니다")
            speech = None
    keep = timeline.build_keep(dur, trim, removes, speech, cfg["cut"]["min_segment"])
    if not keep:
        raise ValueError("남는 구간이 없습니다. cut/trim/silence 설정을 확인하세요")
    tmap = timeline.TimeMap(keep)
    log.info("컷 결과: %.1fs → %.1fs (%d개 구간, %.0f%% 제거)",
             dur, tmap.total, len(keep), 100 * (1 - tmap.total / dur))
    (work / "keep_segments.json").write_text(json.dumps(keep), encoding="utf-8")

    # 3) 자막
    ass_path, cues = None, []
    if scfg["enabled"]:
        if a.sub_primary:
            prim = subtitles.parse_srt(a.sub_primary)
            sec = subtitles.parse_srt(a.sub_secondary) if a.sub_secondary else trans
            chunks = subtitles.cues_from_srt(prim, sec)
        else:
            chunks = subtitles.chunk_segments(segs, scfg["max_chars_primary"], scfg["max_duration"])
            sec = subtitles.parse_srt(a.sub_secondary) if a.sub_secondary else trans
            if sec and segs:
                subtitles.attach_secondary(chunks, segs, sec)
        if a.transcribe_only:  # 수정 후 --sub-primary 로 다시 넣을 수 있게 원본 시간 기준으로 저장
            ko = out.with_suffix(".source.srt")
            subtitles.write_srt(chunks, ko)
            if any(c.get("secondary") for c in chunks):
                subtitles.write_srt(chunks, out.with_suffix(".source.en.srt"), key="secondary")
            log.info("✔ 원본 시간 기준 자막 저장: %s (%d개, %.0fs)", ko, len(chunks), time.time() - t0)
            return 0
        cues = subtitles.remap(chunks, tmap)
        if cues:
            ass_path = work / "subs.ass"
            subtitles.write_ass(cues, scfg, cfg["output"]["width"], cfg["output"]["height"], ass_path)
            log.info("자막: %d개 (이중자막=%s)", len(cues),
                     "예" if scfg.get("bilingual") and any(c.get("secondary") for c in cues) else "아니오")
        else:
            log.warning("자막으로 쓸 음성이 없습니다")

    if a.dry_run:
        for i, (s, e) in enumerate(keep):
            log.info("  keep %2d: %7.2f → %7.2f", i, s, e)
        for c in cues[:50]:
            log.info("  [%6.2f-%6.2f] %s | %s", c["start"], c["end"], c["text"], c.get("secondary", ""))
        return 0

    # 4) 렌더: 본편 → 인트로/아웃트로 → 최종
    pieces, main_index = [], 0
    intro = work / "intro.mp4"
    if render.render_card("인트로", cfg["intro"], cfg, intro, work):
        pieces.append(intro)
        main_index = 1
    intro_len = probe(intro)["duration"] if pieces else 0.0

    if cues and scfg.get("export_srt", True):
        subtitles.write_srt(cues, out.with_suffix(".ko.srt" if wcfg.get("language") == "ko" else ".primary.srt"),
                            offset=intro_len)
        if any(c.get("secondary") for c in cues):
            subtitles.write_srt(cues, out.with_suffix(".en.srt"), key="secondary", offset=intro_len)
        log.info("SRT 저장: %s.*.srt", out.with_suffix(""))

    main = work / "main.mp4"
    render.render_main(src, keep, info["has_audio"], ass_path, cfg, main, work)
    pieces.append(main)
    outro = work / "outro.mp4"
    if render.render_card("아웃트로", cfg["outro"], cfg, outro, work):
        pieces.append(outro)
    render.render_final(pieces, main_index, cfg, out, work)

    fin = probe(out)
    log.info("✔ 완료: %s (%dx%d, %.1fs) — %.0f초 소요", out, fin["width"], fin["height"],
             fin["duration"], time.time() - t0)
    if not a.keep_work:
        for f in work.glob("*.mp4"):
            f.unlink()
        (work / "audio16k.wav").unlink(missing_ok=True)
    return 0
