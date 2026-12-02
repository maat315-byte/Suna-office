"""편집 규칙(JSON) 로딩: 기본값 위에 사용자 설정을 깊은 병합한다."""
from __future__ import annotations

import copy
import json
from pathlib import Path

DEFAULT_CONFIG = Path(__file__).resolve().parent.parent / "configs" / "default.json"


def _strip_comments(obj):
    if isinstance(obj, dict):
        return {k: _strip_comments(v) for k, v in obj.items() if not k.startswith("_")}
    return obj


def deep_merge(base: dict, override: dict) -> dict:
    out = copy.deepcopy(base)
    for k, v in override.items():
        if isinstance(v, dict) and isinstance(out.get(k), dict):
            out[k] = deep_merge(out[k], v)
        else:
            out[k] = copy.deepcopy(v)
    return out


def load_config(path: str | Path | None) -> dict:
    with open(DEFAULT_CONFIG, encoding="utf-8") as f:
        cfg = _strip_comments(json.load(f))
    if path:
        path = Path(path)
        if not path.exists():
            raise FileNotFoundError(f"설정 파일이 없습니다: {path}")
        with open(path, encoding="utf-8") as f:
            try:
                user = json.load(f)
            except json.JSONDecodeError as e:
                raise ValueError(f"설정 파일 JSON 문법 오류 ({path}): {e}") from e
        cfg = deep_merge(cfg, _strip_comments(user))
        # 상대 경로(BGM·인트로 등)는 설정 파일 위치 기준으로 해석
        base = path.resolve().parent
        for section in ("bgm", "intro", "outro"):
            f_ = cfg.get(section, {}).get("file")
            if f_ and not Path(f_).is_absolute() and not Path(f_).exists():
                cand = base / f_
                if cand.exists():
                    cfg[section]["file"] = str(cand)
    validate(cfg)
    return cfg


def validate(cfg: dict) -> None:
    o = cfg["output"]
    if o["width"] % 2 or o["height"] % 2:
        raise ValueError("output.width/height 는 짝수여야 합니다 (x264 요구사항)")
    if cfg["reframe"]["mode"] not in ("blur", "crop", "pad"):
        raise ValueError("reframe.mode 는 blur | crop | pad 중 하나여야 합니다")
    if cfg["silence"]["method"] not in ("whisper", "ffmpeg"):
        raise ValueError("silence.method 는 whisper | ffmpeg 중 하나여야 합니다")
    if not 0 <= cfg["bgm"]["volume"] <= 2:
        raise ValueError("bgm.volume 은 0~2 사이여야 합니다")
