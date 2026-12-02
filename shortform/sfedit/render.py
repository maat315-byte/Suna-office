"""FFmpeg 렌더 단계: 컷+9:16+자막 → 인트로/아웃트로 → BGM 믹스 + 최종 인코딩."""
from __future__ import annotations

from pathlib import Path

from .ffmpeg_utils import escape_filter_path, font_file, hex_to_ffmpeg, probe, run_ffmpeg

AUDIO_FMT = "aresample=48000,aformat=sample_fmts=fltp:channel_layouts=stereo"


def _enc_video(o: dict, final: bool = False) -> list[str]:
    crf = o["crf"] if final else max(o["crf"] - 4, 10)  # 중간 파일은 화질 여유 있게
    return ["-c:v", "libx264", "-preset", o["preset"], "-crf", str(crf),
            "-pix_fmt", "yuv420p", "-r", str(o["fps"])]


def reframe_filter(src: str, dst: str, o: dict, r: dict) -> str:
    """임의 비율 영상 → W×H 세로 영상."""
    W, H, fps = o["width"], o["height"], o["fps"]
    z = r.get("zoom", 1.0)
    tail = f"setsar=1,fps={fps},format=yuv420p"
    if r["mode"] == "crop":
        return (f"[{src}]scale={int(W*z)}:{int(H*z)}:force_original_aspect_ratio=increase,"
                f"crop={W}:{H},{tail}[{dst}]")
    if r["mode"] == "pad":
        return (f"[{src}]scale={W}:{H}:force_original_aspect_ratio=decrease,"
                f"pad={W}:{H}:(ow-iw)/2:(oh-ih)/2:black,{tail}[{dst}]")
    b = r.get("blur_strength", 24)
    fw, fh = int(W * z) // 2 * 2, int(H * z) // 2 * 2
    return (f"[{src}]split=2[{dst}_a][{dst}_b];"
            f"[{dst}_a]scale={W//4}:{H//4}:force_original_aspect_ratio=increase,crop={W//4}:{H//4},"
            f"boxblur={max(1, b//4)}:2,scale={W}:{H},eq=brightness=-0.08[{dst}_bg];"
            f"[{dst}_b]scale={fw}:{fh}:force_original_aspect_ratio=decrease,crop='min(iw,{W})':'min(ih,{H})'[{dst}_fg];"
            f"[{dst}_bg][{dst}_fg]overlay=(W-w)/2:(H-h)/2,{tail}[{dst}]")


def render_main(src: Path, keep: list[tuple[float, float]], has_audio: bool, ass: Path | None,
                cfg: dict, out: Path, log_dir: Path) -> None:
    """원본에서 keep 구간만 이어붙이고 9:16 변환 + 자막을 입힌다."""
    o, fade = cfg["output"], cfg["cut"]["audio_fade"]
    parts, vlabels, alabels = [], [], []
    for i, (a, b) in enumerate(keep):
        parts.append(f"[0:v]trim=start={a}:end={b},setpts=PTS-STARTPTS[v{i}]")
        vlabels.append(f"[v{i}]")
        if has_audio:
            d = b - a
            f = min(fade, d / 4)
            parts.append(f"[0:a]atrim=start={a}:end={b},asetpts=PTS-STARTPTS,{AUDIO_FMT},"
                         f"afade=t=in:d={f:.3f},afade=t=out:st={d - f:.3f}:d={f:.3f}[a{i}]")
            alabels.append(f"[a{i}]")
    n = len(keep)
    if has_audio:
        parts.append("".join(v + a for v, a in zip(vlabels, alabels)) + f"concat=n={n}:v=1:a=1[vc][ac]")
    else:
        parts.append("".join(vlabels) + f"concat=n={n}:v=1:a=0[vc]")
        total = sum(b - a for a, b in keep)
        parts.append(f"anullsrc=r=48000:cl=stereo,atrim=duration={total:.3f}[ac]")
    parts.append(reframe_filter("vc", "vr", o, cfg["reframe"]))
    vout = "vr"
    if ass:
        parts.append(f"[vr]ass=filename='{escape_filter_path(ass)}'[vs]")
        vout = "vs"
    fc = ";\n".join(parts)
    script = log_dir / "main_filter.txt"
    script.write_text(fc, encoding="utf-8")
    run_ffmpeg(["-i", str(src), "-filter_complex_script", str(script),
                "-map", f"[{vout}]", "-map", "[ac]", *_enc_video(o),
                "-c:a", "aac", "-b:a", o["audio_bitrate"], str(out)],
               f"컷편집+9:16+자막 ({n}개 구간)", log_dir)


def _drawtext(text: str, fontfile: str, size: int, color: str, y: str, tf: Path) -> str:
    tf.write_text(text, encoding="utf-8")
    return (f"drawtext=fontfile='{escape_filter_path(fontfile)}':textfile='{escape_filter_path(tf)}':"
            f"fontsize={size}:fontcolor={hex_to_ffmpeg(color)}:x=(w-text_w)/2:y={y}:"
            f"borderw=3:bordercolor=black@0.6")


def render_card(kind: str, c: dict, cfg: dict, out: Path, log_dir: Path) -> bool:
    """인트로/아웃트로 준비. 파일이 있으면 9:16 정규화, 없으면 텍스트 카드 생성."""
    o = cfg["output"]
    W, H, fps = o["width"], o["height"], o["fps"]
    if c.get("file"):
        src = Path(c["file"])
        if not src.exists():
            raise FileNotFoundError(f"{kind} 파일이 없습니다: {src}")
        info = probe(src)
        fc = [reframe_filter("0:v", "v", o, cfg["reframe"])]
        args = ["-i", str(src)]
        if info["has_audio"]:
            fc.append(f"[0:a]{AUDIO_FMT}[a]")
        else:
            args += ["-f", "lavfi", "-t", f"{info['duration']:.3f}", "-i", "anullsrc=r=48000:cl=stereo"]
            fc.append(f"[1:a]{AUDIO_FMT}[a]")
        run_ffmpeg([*args, "-filter_complex", ";".join(fc), "-map", "[v]", "-map", "[a]",
                    "-shortest", *_enc_video(o), "-c:a", "aac", "-b:a", o["audio_bitrate"], str(out)],
                   f"{kind} 영상 정규화", log_dir)
        return True
    if not c.get("text"):
        return False
    d = float(c["duration"])
    ff = font_file(c["font"])
    vf = [_drawtext(c["text"], ff, c["font_size"], c["text_color"],
                    "(h-text_h)/2-60" if c.get("subtext") else "(h-text_h)/2",
                    log_dir / f"{kind}_text.txt")]
    if c.get("subtext"):
        vf.append(_drawtext(c["subtext"], ff, int(c["font_size"] * 0.55), c["sub_color"],
                            "(h/2)+60", log_dir / f"{kind}_sub.txt"))
    fd = min(0.3, d / 4)
    vf.append(f"fade=t=in:d={fd},fade=t=out:st={d - fd}:d={fd},format=yuv420p")
    run_ffmpeg(["-f", "lavfi", "-i", f"color=c={hex_to_ffmpeg(c['bg_color'])}:s={W}x{H}:r={fps}:d={d}",
                "-f", "lavfi", "-i", "anullsrc=r=48000:cl=stereo",
                "-vf", ",".join(vf), "-t", str(d), *_enc_video(o),
                "-c:a", "aac", "-b:a", o["audio_bitrate"], str(out)],
               f"{kind} 텍스트 카드 생성", log_dir)
    return True


def render_final(pieces: list[Path], main_index: int, cfg: dict, out: Path, log_dir: Path) -> None:
    """조각 이어붙이기 + BGM(덕킹/페이드) 믹스 + 라우드니스 정규화 + 최종 인코딩."""
    o, bg = cfg["output"], cfg["bgm"]
    durs = [probe(p)["duration"] for p in pieces]
    total = sum(durs)
    args = []
    for p in pieces:
        args += ["-i", str(p)]
    n = len(pieces)
    fc = ["".join(f"[{i}:v][{i}:a]" for i in range(n)) + f"concat=n={n}:v=1:a=1[v][voice]"]
    amap = "[voice]"
    if bg.get("file"):
        bgm = Path(bg["file"])
        if not bgm.exists():
            raise FileNotFoundError(f"BGM 파일이 없습니다: {bgm}")
        args += ["-stream_loop", "-1", "-i", str(bgm)]
        if bg.get("cover_intro_outro", True):
            start, length = 0.0, total
        else:
            start, length = sum(durs[:main_index]), durs[main_index]
        fo = min(bg["fade_out"], length / 3)
        fc.append(f"[{n}:a]{AUDIO_FMT},atrim=duration={length:.3f},asetpts=PTS-STARTPTS,"
                  f"volume={bg['volume']},afade=t=in:d={bg['fade_in']},"
                  f"afade=t=out:st={length - fo:.3f}:d={fo:.3f},"
                  f"adelay={int(start * 1000)}|{int(start * 1000)},apad=whole_dur={total:.3f}[bgm]")
        if bg.get("ducking", True):
            fc.append("[voice]asplit=2[vmix][vsc]")
            fc.append(f"[bgm][vsc]sidechaincompress=threshold={bg['duck_threshold']}:"
                      f"ratio={bg['duck_ratio']}:attack=20:release=350[bgmd]")
            fc.append("[vmix][bgmd]amix=inputs=2:duration=first:normalize=0[mix]")
        else:
            fc.append("[voice][bgm]amix=inputs=2:duration=first:normalize=0[mix]")
        amap = "[mix]"
    if o.get("loudnorm", True):
        fc.append(f"{amap}loudnorm=I={o['target_lufs']}:TP=-1.5:LRA=11,{AUDIO_FMT}[aout]")
        amap = "[aout]"
    script = log_dir / "final_filter.txt"
    script.write_text(";\n".join(fc), encoding="utf-8")
    run_ffmpeg([*args, "-filter_complex_script", str(script), "-map", "[v]", "-map", amap,
                *_enc_video(o, final=True), "-c:a", "aac", "-b:a", o["audio_bitrate"],
                "-t", f"{total:.3f}", "-movflags", "+faststart", str(out)],
               f"최종 렌더링 ({n}개 조각, {total:.1f}s)", log_dir)
