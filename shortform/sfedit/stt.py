"""Whisper(faster-whisper) 음성 인식: 원어 자막 + 영어 번역. 결과는 JSON 캐시."""
from __future__ import annotations

import hashlib
import json
import logging
import time
from pathlib import Path

log = logging.getLogger("sfedit")


def _cache_key(audio: Path, wcfg: dict, task: str) -> str:
    h = hashlib.sha1()
    with open(audio, "rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    for k in ("model", "language", "beam_size", "vad_filter", "initial_prompt"):
        h.update(str(wcfg.get(k)).encode())
    h.update(task.encode())
    return h.hexdigest()[:16]


_MODEL = None


def _model(wcfg: dict):
    global _MODEL
    if _MODEL is None:
        try:
            from faster_whisper import WhisperModel
        except ImportError as e:
            raise RuntimeError("faster-whisper 가 없습니다: pip install -r requirements.txt") from e
        log.info("Whisper 모델 로딩: %s (%s/%s)", wcfg["model"], wcfg["device"], wcfg["compute_type"])
        _MODEL = WhisperModel(wcfg["model"], device=wcfg["device"], compute_type=wcfg["compute_type"])
    return _MODEL


def load_wav16k(path: Path):
    """16kHz mono PCM16 WAV → float32 numpy (PyAV 디코더 버전 문제 회피)."""
    import wave

    import numpy as np
    with wave.open(str(path), "rb") as w:
        if w.getframerate() != 16000 or w.getnchannels() != 1 or w.getsampwidth() != 2:
            raise RuntimeError(f"Whisper 입력은 16kHz mono PCM16 이어야 합니다: {path}")
        data = w.readframes(w.getnframes())
    return np.frombuffer(data, dtype=np.int16).astype(np.float32) / 32768.0


def run_whisper(audio: Path, wcfg: dict, cache_dir: Path, task: str = "transcribe") -> list[dict]:
    """반환: [{start, end, text, words:[{start,end,word}]}]"""
    key = _cache_key(audio, wcfg, task)
    cache = cache_dir / f"whisper_{task}_{key}.json"
    if cache.exists():
        log.info("Whisper %s: 캐시 사용 (%s)", task, cache.name)
        return json.loads(cache.read_text(encoding="utf-8"))

    model = _model(wcfg)
    t0 = time.time()
    segments, info = model.transcribe(
        load_wav16k(audio),
        language=wcfg.get("language") or None,
        task=task,
        beam_size=wcfg.get("beam_size", 5),
        vad_filter=wcfg.get("vad_filter", True),
        word_timestamps=(task == "transcribe"),
        initial_prompt=wcfg.get("initial_prompt"),
        condition_on_previous_text=False,
    )
    out = []
    for s in segments:
        words = [{"start": round(w.start, 3), "end": round(w.end, 3), "word": w.word}
                 for w in (s.words or [])]
        text = s.text.strip()
        if text:
            out.append({"start": round(s.start, 3), "end": round(s.end, 3),
                        "text": text, "words": words})
    log.info("Whisper %s 완료: %d 구간, 언어=%s, %.1fs 소요",
             task, len(out), info.language, time.time() - t0)
    cache.write_text(json.dumps(out, ensure_ascii=False, indent=1), encoding="utf-8")
    return out


def translate_segments(audio: Path, segs: list[dict], wcfg: dict, cache_dir: Path) -> list[dict]:
    """원어 구간마다 그 오디오만 잘라 영어로 번역 → 원어 자막과 1:1 로 시간이 맞는다."""
    key = _cache_key(audio, wcfg, "translate_seg") + hashlib.sha1(
        json.dumps([(s["start"], s["end"]) for s in segs]).encode()).hexdigest()[:6]
    cache = cache_dir / f"whisper_translate_{key}.json"
    if cache.exists():
        log.info("Whisper translate: 캐시 사용 (%s)", cache.name)
        return json.loads(cache.read_text(encoding="utf-8"))
    model = _model(wcfg)
    wav = load_wav16k(audio)
    sr, t0, out = 16000, time.time(), []
    for s in segs:
        a = max(0, int((s["start"] - 0.2) * sr))
        b = min(len(wav), int((s["end"] + 0.2) * sr))
        pieces, _ = model.transcribe(
            wav[a:b], language=wcfg.get("language") or None, task="translate",
            beam_size=wcfg.get("beam_size", 5), vad_filter=False,
            condition_on_previous_text=False, without_timestamps=True)
        text = " ".join(p.text.strip() for p in pieces).strip()
        if text:
            out.append({"start": s["start"], "end": s["end"], "text": text, "words": []})
    log.info("Whisper translate 완료: %d/%d 구간 번역, %.1fs 소요", len(out), len(segs), time.time() - t0)
    cache.write_text(json.dumps(out, ensure_ascii=False, indent=1), encoding="utf-8")
    return out


def all_words(segments: list[dict]) -> list[dict]:
    words = []
    for s in segments:
        if s["words"]:
            words.extend(s["words"])
        else:  # 단어 타임스탬프가 없으면 구간 전체를 하나의 단어로
            words.append({"start": s["start"], "end": s["end"], "word": s["text"]})
    return words
