"""
modules/video_builder.py — FFmpeg Direct Video Assembly (9:16) + Word-Synced Karaoke Subtitles
==============================================================================================
Assembles a 1080×1920 (9:16) YouTube Short with:
  - Ken Burns zoom effect per image (via FFmpeg zoompan filter)
  - Automated EDL dead-silence trimming (FFmpeg silenceremove when word timings aren't fixed)
  - Word-level synced karaoke ASS subtitles (using Edge-TTS WordBoundary JSON when available,
    falling back to clean word-chunk timing)
  - Optional background music mixing with automatic volume ducking
  - All operations via FFmpeg subprocess — zero MoviePy dependency
"""

import asyncio
import json
import os
import re
import shutil
import subprocess
import sys
from pathlib import Path

BASE_DIR = getattr(sys, "_MEIPASS", os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
LOCAL_FFMPEG = os.path.join(BASE_DIR, "ffmpeg", "ffmpeg.exe")
LOCAL_FFPROBE = os.path.join(BASE_DIR, "ffmpeg", "ffprobe.exe")
FFMPEG = LOCAL_FFMPEG if os.path.exists(LOCAL_FFMPEG) else "ffmpeg"
FFPROBE = LOCAL_FFPROBE if os.path.exists(LOCAL_FFPROBE) else "ffprobe"

from config import VIDEO_FPS, VIDEO_HEIGHT, VIDEO_WIDTH, get_logger, resolve_aspect_ratio
from core.utils import get_user_conf

log = get_logger("video_builder")

# ── Subtitle styling ──────────────────────────────────────────────────────────
WORDS_PER_CHUNK = 4
ASS_FONT_NAME = "Arial"
ASS_FONT_SIZE = 54                 # Crisp readable size at 1080x1920 PlayRes
ASS_PRIMARY_COLOR = "&H0000FFFF"   # Active karaoke highlight (Yellow in AABBGGRR)
ASS_SECONDARY_COLOR = "&H00FFFFFF" # Unspoken text (White)
ASS_OUTLINE_COLOR = "&H00000000"   # Black outline
ASS_OUTLINE_WIDTH = 4


def _strip_emojis(text: str) -> str:
    """Remove emojis and problematic Unicode symbols while keeping Latin/Devanagari."""
    return re.sub(r"[^\w\s.,!?'\"\-+=]", "", text)


def get_audio_duration(audio_path: str | Path) -> float:
    """Get duration of an audio file in seconds using ffprobe."""
    cmd = [
        FFPROBE,
        "-v", "error",
        "-show_entries", "format=duration",
        "-of", "default=noprint_wrappers=1:nokey=1",
        str(audio_path),
    ]
    result = subprocess.run(cmd, capture_output=True, text=True, timeout=30)
    if result.returncode != 0:
        raise RuntimeError(f"ffprobe failed: {result.stderr}")
    return float(result.stdout.strip())


def _seconds_to_ass_time(seconds: float) -> str:
    """Convert seconds to ASS time format: H:MM:SS.CC"""
    seconds = max(0.0, seconds)
    h = int(seconds // 3600)
    m = int((seconds % 3600) // 60)
    s = int(seconds % 60)
    cs = int((seconds % 1) * 100)
    return f"{h}:{m:02d}:{s:02d}.{cs:02d}"


def _hex_to_ass(hex_color: str | None, fallback: str) -> str:
    cleaned = (hex_color or "").strip().lstrip("#")
    if len(cleaned) != 6 or not all(c in "0123456789abcdefABCDEF" for c in cleaned):
        return fallback
    r, g, b = cleaned[0:2], cleaned[2:4], cleaned[4:6]
    return f"&H00{b.upper()}{g.upper()}{r.upper()}"


def _ass_header(
    width: int = VIDEO_WIDTH,
    height: int = VIDEO_HEIGHT,
    caption_style: dict | None = None,
) -> str:
    cs = caption_style or {}
    is_landscape = width > height
    base_font = 46 if is_landscape else (50 if width == height else ASS_FONT_SIZE)
    scale = float(cs.get("font_size_scale") or 1.0)
    font_size = max(28, min(int(round(base_font * scale)), 88))
    primary = _hex_to_ass(cs.get("primary_color"), ASS_PRIMARY_COLOR)
    secondary = _hex_to_ass(cs.get("secondary_color"), ASS_SECONDARY_COLOR)
    outline_w = int(cs.get("outline_width") or ASS_OUTLINE_WIDTH)

    pos = str(cs.get("position") or "bottom").lower()
    if pos == "center":
        alignment = 5
        margin_v = 40
    elif pos == "top":
        alignment = 8
        margin_v = 120 if not is_landscape else 60
    else:
        alignment = 2
        margin_v = 70 if is_landscape else (120 if width == height else 260)

    margin_x = 100 if is_landscape else 60
    return f"""[Script Info]
Title: YT-Short Creator AI Subtitles
ScriptType: v4.00+
PlayResX: {width}
PlayResY: {height}
WrapStyle: 0

[V4+ Styles]
Format: Name, Fontname, Fontsize, PrimaryColour, SecondaryColour, OutlineColour, BackColour, Bold, Italic, Underline, StrikeOut, ScaleX, ScaleY, Spacing, Angle, BorderStyle, Outline, Shadow, Alignment, MarginL, MarginR, MarginV, Encoding
Style: Default,{ASS_FONT_NAME},{font_size},{primary},{secondary},{ASS_OUTLINE_COLOR},&H80000000,1,0,0,0,100,100,0,0,1,{outline_w},2,{alignment},{margin_x},{margin_x},{margin_v},1

[Events]
Format: Layer, Start, End, Style, Name, MarginL, MarginR, MarginV, Effect, Text
"""


def _generate_karaoke_ass_from_timings(
    word_timings: list[dict],
    output_path: str | Path,
    width: int = VIDEO_WIDTH,
    height: int = VIDEO_HEIGHT,
    caption_style: dict | None = None,
) -> str:
    """
    Build word-level synced karaoke ASS subtitles using captured WordBoundary
    timestamps (`[{"word": str, "start": float, "end": float}, ...]`).
    """
    cs = caption_style or {}
    wpc = max(1, min(int(cs.get("words_per_chunk") or WORDS_PER_CHUNK), 6))
    use_upper = bool(cs.get("uppercase", False))
    ass_content = _ass_header(width, height, caption_style=cs)
    chunks = [word_timings[i:i + wpc] for i in range(0, len(word_timings), wpc)]

    for group in chunks:
        if not group:
            continue
        start_time = group[0]["start"]
        end_time = max(group[-1]["end"], start_time + 0.15)
        start_str = _seconds_to_ass_time(start_time)
        end_str = _seconds_to_ass_time(end_time)

        karaoke_parts = []
        for item in group:
            dur_cs = max(int(round((item["end"] - item["start"]) * 100)), 5)
            safe_word = _strip_emojis(str(item["word"])).replace("\\", "\\\\").strip()
            if use_upper:
                safe_word = safe_word.upper()
            if safe_word:
                karaoke_parts.append(f"{{\\kf{dur_cs}}}{safe_word}")

        if karaoke_parts:
            line_text = " ".join(karaoke_parts)
            ass_content += f"Dialogue: 0,{start_str},{end_str},Default,,0,0,0,,{line_text}\n"

    with open(output_path, "w", encoding="utf-8") as f:
        f.write(ass_content)

    log.info(f"ASS karaoke subtitles: {len(chunks)} synced groups → {output_path}")
    return str(output_path)


def _generate_ass_subtitles(
    text: str,
    audio_duration: float,
    output_path: str | Path,
    word_timings: list[dict] | None = None,
    width: int = VIDEO_WIDTH,
    height: int = VIDEO_HEIGHT,
    caption_style: dict | None = None,
) -> str:
    """
    Generate an ASS subtitle file. Uses exact word-level karaoke timings if
    provided and ASCII/Latin-friendly, otherwise falls back to evenly timed chunks.
    """
    cs = caption_style or {}
    wpc = max(1, min(int(cs.get("words_per_chunk") or WORDS_PER_CHUNK), 6))
    use_upper = bool(cs.get("uppercase", False))

    if word_timings:
        sample = " ".join(str(w.get("word", "")) for w in word_timings[:10])
        if any("a" <= ch.lower() <= "z" for ch in sample):
            return _generate_karaoke_ass_from_timings(
                word_timings, output_path, width=width, height=height, caption_style=cs
            )

    clean_text = _strip_emojis(text).strip() or "YT-Short Creator AI"
    if use_upper:
        clean_text = clean_text.upper()
    words = clean_text.split()
    chunks = [" ".join(words[i:i + wpc]) for i in range(0, len(words), wpc)] or [clean_text]
    chunk_duration = audio_duration / len(chunks)

    ass_content = _ass_header(width, height, caption_style=cs)
    for idx, chunk_text in enumerate(chunks):
        start_str = _seconds_to_ass_time(idx * chunk_duration)
        end_str = _seconds_to_ass_time((idx + 1) * chunk_duration)
        safe_text = chunk_text.replace("\\", "\\\\")
        # Even karaoke highlight across words in chunk
        chunk_words = safe_text.split()
        per_word_cs = max(int((chunk_duration * 100) / max(len(chunk_words), 1)), 5)
        karaoke_line = " ".join(f"{{\\kf{per_word_cs}}}{w}" for w in chunk_words)
        ass_content += f"Dialogue: 0,{start_str},{end_str},Default,,0,0,0,,{karaoke_line}\n"

    with open(output_path, "w", encoding="utf-8") as f:
        f.write(ass_content)

    log.info(f"ASS subtitles: {len(chunks)} chunks → {output_path}")
    return str(output_path)


def _run_ffmpeg_sync(cmd: list[str], step_name: str) -> None:
    log.debug(f"FFmpeg [{step_name}]: {' '.join(cmd[:6])}…")
    result = subprocess.run(cmd, capture_output=True, text=True, timeout=600)
    if result.returncode != 0:
        log.error(f"FFmpeg [{step_name}] stderr: {result.stderr[-500:]}")
        raise RuntimeError(f"FFmpeg [{step_name}] failed: {result.stderr[-300:]}")


async def _run_ffmpeg(cmd: list[str], step_name: str) -> None:
    await asyncio.to_thread(_run_ffmpeg_sync, cmd, step_name)


async def build_video(
    image_paths: list[Path],
    audio_path: Path,
    voiceover_text: str,
    title: str,
    workspace_dir: Path,
    output_filename: str = "final_short.mp4",
    english_subtitle_text: str = "",
    user_config: dict | None = None,
    style_blueprint: dict | None = None,
) -> Path:
    """
    Assemble the final 1080×1920 Short from images + audio + synced karaoke subtitles.
    """
    out_path = workspace_dir / output_filename
    ar = resolve_aspect_ratio(get_user_conf("pipeline.aspect_ratio", user_config, "9:16"))
    vid_w = ar["width"]
    vid_h = ar["height"]
    log.info(f"Building video: {title!r} ({vid_w}x{vid_h}, FFmpeg direct)")

    sub_text = english_subtitle_text or voiceover_text
    temp_dir = workspace_dir / "ffmpeg_build"
    temp_dir.mkdir(parents=True, exist_ok=True)

    # Check if Edge-TTS captured word-level timings
    word_timings = None
    timings_path = Path(audio_path).with_suffix(".words.json")
    if timings_path.exists():
        try:
            with open(timings_path, "r", encoding="utf-8") as tf:
                word_timings = json.load(tf)
        except Exception:
            word_timings = None

    trim_silence = bool(get_user_conf("pipeline.trim_silence", user_config, True))
    bgm_enabled = bool(get_user_conf("pipeline.bgm_enabled", user_config, False))
    bgm_path = str(get_user_conf("pipeline.bgm_path", user_config, "") or "").strip()

    try:
        effective_audio = Path(audio_path)

        # ── STEP 0 (EDL): Trim dead silences when not using fixed word timings ─
        if trim_silence and not word_timings:
            trimmed_audio = temp_dir / "voiceover_trimmed.mp3"
            trim_cmd = [
                FFMPEG, "-y",
                "-i", str(audio_path),
                "-af", "silenceremove=stop_periods=-1:stop_duration=0.45:stop_threshold=-38dB",
                "-c:a", "libmp3lame", "-q:a", "2",
                str(trimmed_audio),
            ]
            try:
                await _run_ffmpeg(trim_cmd, "edl_silence_trim")
                if trimmed_audio.exists() and trimmed_audio.stat().st_size > 1000:
                    effective_audio = trimmed_audio
                    log.info("  Step 0 (EDL): Dead silences trimmed ✓")
            except Exception as exc:
                log.warning(f"Silence trim skipped ({exc})")

        total_duration = get_audio_duration(str(effective_audio))
        log.info(f"Audio duration: {total_duration:.2f}s")

        n = len(image_paths)
        duration_per_image = total_duration / n
        log.info(f"Images: {n} × {duration_per_image:.2f}s each")

        # ── STEP 1: Prepare each scene (Real Video Clip OR Dynamic Motion Image) ─
        VIDEO_EXTS = {".mp4", ".webm", ".mov", ".mkv", ".avi"}
        scene_clips: list[Path] = []
        for idx, media_path in enumerate(image_paths, start=1):
            media_path = Path(media_path)
            scene_path = temp_dir / f"scene_{idx:02d}.mp4"
            if media_path.suffix.lower() in VIDEO_EXTS:
                log.info(f"  Step 1: Real video clip → scene {idx}/{n} ({vid_w}x{vid_h}, {duration_per_image:.2f}s)")
                cmd = [
                    FFMPEG, "-y",
                    "-stream_loop", "-1",
                    "-i", str(media_path),
                    "-t", f"{duration_per_image:.2f}",
                    "-vf", (
                        f"setpts=PTS-STARTPTS,"
                        f"scale={vid_w}:{vid_h}:force_original_aspect_ratio=increase,"
                        f"crop={vid_w}:{vid_h},"
                        f"setsar=1,"
                        f"fps={VIDEO_FPS}"
                    ),
                    "-an",
                    "-c:v", "libx264",
                    "-preset", "veryfast",
                    "-pix_fmt", "yuv420p",
                    "-r", str(VIDEO_FPS),
                    "-video_track_timescale", "90000",
                    str(scene_path),
                ]
                await _run_ffmpeg(cmd, f"video_clip_{idx}")
            else:
                log.info(f"  Step 1: Dynamic motion → scene {idx}/{n} ({vid_w}x{vid_h})")
                d_frames = max(int(duration_per_image * VIDEO_FPS), 1)
                # Alternate 4 dynamic camera moves across scenes so the video feels alive
                move = (idx - 1) % 4
                if move == 0:
                    # Punch zoom-in
                    zp = f"zoompan=z='min(zoom+0.0022,1.35)':x='iw/2-(iw/zoom/2)':y='ih/2-(ih/zoom/2)':d={d_frames}:s={vid_w}x{vid_h}:fps={VIDEO_FPS}"
                elif move == 1:
                    # Smooth zoom-out
                    zp = f"zoompan=z='max(1.30-0.0018*on,1.0)':x='iw/2-(iw/zoom/2)':y='ih/2-(ih/zoom/2)':d={d_frames}:s={vid_w}x{vid_h}:fps={VIDEO_FPS}"
                elif move == 2:
                    # Pan left -> right at slight zoom
                    zp = f"zoompan=z='1.18':x='(iw-iw/zoom)*on/{d_frames}':y='ih/2-(ih/zoom/2)':d={d_frames}:s={vid_w}x{vid_h}:fps={VIDEO_FPS}"
                else:
                    # Pan right -> left at slight zoom
                    zp = f"zoompan=z='1.18':x='(iw-iw/zoom)*(1-on/{d_frames})':y='ih/2-(ih/zoom/2)':d={d_frames}:s={vid_w}x{vid_h}:fps={VIDEO_FPS}"

                cmd = [
                    FFMPEG, "-y",
                    "-loop", "1",
                    "-i", str(media_path),
                    "-vf", (
                        f"scale={vid_w * 2}:{vid_h * 2}:force_original_aspect_ratio=increase,"
                        f"crop={vid_w * 2}:{vid_h * 2},"
                        f"{zp},"
                        f"setsar=1,"
                        f"setpts=PTS-STARTPTS"
                    ),
                    "-t", f"{duration_per_image:.2f}",
                    "-c:v", "libx264",
                    "-preset", "veryfast",
                    "-pix_fmt", "yuv420p",
                    "-r", str(VIDEO_FPS),
                    "-video_track_timescale", "90000",
                    str(scene_path),
                ]
                await _run_ffmpeg(cmd, f"dynamic_motion_{idx}")
            scene_clips.append(scene_path)

        # ── STEP 2: Concatenate scenes ────────────────────────────────────
        log.info("  Step 2: Concatenating scenes")
        concat_list_path = temp_dir / "concat_list.txt"
        with open(concat_list_path, "w", encoding="utf-8") as f:
            for clip in scene_clips:
                safe_path = str(clip.absolute()).replace("\\", "/")
                f.write(f"file '{safe_path}'\n")

        concat_path = temp_dir / "concatenated.mp4"
        await _run_ffmpeg([
            FFMPEG, "-y",
            "-f", "concat", "-safe", "0",
            "-i", str(concat_list_path),
            "-c", "copy",
            str(concat_path),
        ], "concatenate")

        # ── STEP 3: Mix voiceover (+ optional ducked BGM) ─────────────────
        no_subs_path = temp_dir / "no_subs.mp4"
        if bgm_enabled and bgm_path and Path(bgm_path).exists():
            await _run_ffmpeg([
                FFMPEG, "-y",
                "-i", str(concat_path),
                "-i", str(effective_audio),
                "-stream_loop", "-1", "-i", bgm_path,
                "-filter_complex", "[2:a]volume=0.08[bgm];[1:a][bgm]amix=inputs=2:duration=first:dropout_transition=2[aout]",
                "-map", "0:v", "-map", "[aout]",
                "-c:v", "copy", "-c:a", "aac", "-shortest",
                str(no_subs_path),
            ], "mix_audio_bgm")
            log.info("  Step 3: Voiceover + ducked BGM mixed ✓")
        else:
            await _run_ffmpeg([
                FFMPEG, "-y",
                "-i", str(concat_path),
                "-i", str(effective_audio),
                "-c:v", "copy", "-c:a", "aac", "-shortest",
                str(no_subs_path),
            ], "mix_audio")
            log.info("  Step 3: Audio mixed ✓")

        # ── STEP 4: Generate word-synced karaoke ASS subtitles ────────────
        caption_style = (style_blueprint or {}).get("caption_style") if isinstance(style_blueprint, dict) else None
        ass_path = temp_dir / "subtitles.ass"
        _generate_ass_subtitles(
            sub_text,
            total_duration,
            ass_path,
            word_timings=word_timings,
            width=vid_w,
            height=vid_h,
            caption_style=caption_style,
        )

        # ── STEP 5: Apply optional Reference Color Grade + Burn subtitles ─
        grade_vf = ""
        if isinstance(style_blueprint, dict) and style_blueprint.get("color_grade"):
            from modules.style_analyzer import COLOR_GRADE_FILTERS
            grade_vf = COLOR_GRADE_FILTERS.get(str(style_blueprint["color_grade"]), "")

        ass_filter_path = str(ass_path).replace("\\", "/").replace(":", "\\:")
        vf_chain = f"{grade_vf},ass='{ass_filter_path}'" if grade_vf else f"ass='{ass_filter_path}'"
        await _run_ffmpeg([
            FFMPEG, "-y",
            "-i", str(no_subs_path),
            "-vf", vf_chain,
            "-c:v", "libx264", "-preset", "fast", "-crf", "18",
            "-c:a", "copy",
            str(out_path),
        ], "burn_subtitles")
        log.info(f"Video rendered → {out_path}")
        return out_path

    finally:
        log.debug("Cleaning up temp FFmpeg files …")
        shutil.rmtree(temp_dir, ignore_errors=True)
