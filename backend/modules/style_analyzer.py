"""
modules/style_analyzer.py — Reference Video Style Cloner (100% Free, CPU-Only)
==============================================================================
Analyzes an optional reference video (YouTube/Reel URL via yt-dlp OR uploaded MP4)
using 100% free CPU tools to extract a structured `StyleBlueprint` JSON:
  1. FFprobe + FFmpeg scene detection (`scdet`) -> cut frequency / pacing & scene count
  2. faster-whisper (CPU int8) -> speaking speed (WPM) & hook transcript
  3. Gemini 2.5 Flash (multimodal, free tier) on 5 sampled keyframes -> caption style,
     color grade preset, visual mood, and hook blueprint
"""

import asyncio
import json
import os
import re
import shutil
import subprocess
import tempfile
from pathlib import Path

from config import GEMINI_MODEL, get_logger
from core.utils import get_user_conf
from modules.video_builder import FFMPEG, FFPROBE, get_audio_duration
from modules.voicer import extract_word_timings_whisper

log = get_logger("style_analyzer")

COLOR_GRADE_FILTERS: dict[str, str] = {
    "clean_natural": "",
    "cinematic_contrast": "eq=contrast=1.14:saturation=1.12:brightness=-0.02",
    "warm_vintage": "eq=contrast=1.06:saturation=0.92:brightness=0.02,colorbalance=rs=0.08:gs=0.02:bs=-0.08",
    "cool_cyber": "eq=contrast=1.18:saturation=1.22:brightness=-0.03,colorbalance=rs=-0.06:gs=0.02:bs=0.10",
    "vibrant_pop": "eq=contrast=1.10:saturation=1.30:brightness=0.02",
    "moody_dark": "eq=contrast=1.20:saturation=0.85:brightness=-0.07",
}


def hex_to_ass_color(hex_color: str, fallback: str = "&H0000FFFF") -> str:
    """Convert '#RRGGBB' hex string to ASS '&H00BBGGRR' format."""
    cleaned = (hex_color or "").strip().lstrip("#")
    if len(cleaned) != 6 or not all(c in "0123456789abcdefABCDEF" for c in cleaned):
        return fallback
    r, g, b = cleaned[0:2], cleaned[2:4], cleaned[4:6]
    return f"&H00{b.upper()}{g.upper()}{r.upper()}"


def _download_reference_url(url: str, out_dir: Path) -> Path:
    """Download a reference video (max 720p MP4) via yt-dlp."""
    import yt_dlp

    out_tmpl = str(out_dir / "ref_video.%(ext)s")
    ydl_opts = {
        "format": "best[height<=720][ext=mp4]/best[height<=720]/best",
        "outtmpl": out_tmpl,
        "quiet": True,
        "no_warnings": True,
        "noplaylist": True,
        "socket_timeout": 20,
    }
    with yt_dlp.YoutubeDL(ydl_opts) as ydl:
        ydl.download([url])

    for candidate in out_dir.glob("ref_video.*"):
        if candidate.is_file() and candidate.stat().st_size > 1000:
            return candidate
    raise RuntimeError("Failed to download reference video from URL.")


def _measure_video_pacing(video_path: Path) -> dict:
    """Use ffprobe + FFmpeg scene detection to measure duration and average cut speed."""
    duration = 30.0
    try:
        duration = get_audio_duration(video_path)
    except Exception:
        pass

    # Cap analysis window to first 60s for fast CPU execution
    analyze_dur = min(duration, 60.0)
    cut_times: list[float] = []
    try:
        cmd = [
            FFMPEG, "-t", f"{analyze_dur:.1f}",
            "-i", str(video_path),
            "-vf", "select='gt(scene,0.32)',showinfo",
            "-f", "null", "-",
        ]
        res = subprocess.run(cmd, capture_output=True, text=True, timeout=60)
        for line in res.stderr.splitlines():
            m = re.search(r"pts_time:([0-9.]+)", line)
            if m:
                cut_times.append(float(m.group(1)))
    except Exception as exc:
        log.debug(f"Scene detection skipped: {exc}")

    num_cuts = max(len(cut_times), 1)
    avg_cut = round(max(1.2, min(analyze_dur / (num_cuts + 1), 10.0)), 2)
    recommended_scenes = max(4, min(int(round(45.0 / avg_cut)), 10))
    pacing = "fast" if avg_cut <= 2.8 else ("medium" if avg_cut <= 5.0 else "calm")

    return {
        "duration": round(duration, 2),
        "cuts_detected": len(cut_times),
        "avg_cut_seconds": avg_cut,
        "recommended_scenes": recommended_scenes,
        "pacing": pacing,
    }


def _extract_keyframes(video_path: Path, out_dir: Path, duration: float, count: int = 5) -> list[Path]:
    """Extract evenly spaced JPEG keyframes for Gemini multimodal style analysis."""
    frames: list[Path] = []
    span = min(duration, 55.0)
    for i in range(count):
        ts = max(0.5, (span / (count + 1)) * (i + 1))
        frame_path = out_dir / f"frame_{i+1}.jpg"
        cmd = [
            FFMPEG, "-y",
            "-ss", f"{ts:.2f}",
            "-i", str(video_path),
            "-frames:v", "1",
            "-vf", "scale=512:-2",
            "-q:v", "5",
            str(frame_path),
        ]
        try:
            subprocess.run(cmd, capture_output=True, timeout=20)
            if frame_path.exists() and frame_path.stat().st_size > 500:
                frames.append(frame_path)
        except Exception:
            continue
    return frames


def _extract_audio_for_whisper(video_path: Path, out_dir: Path) -> Path | None:
    audio_path = out_dir / "ref_audio.mp3"
    cmd = [
        FFMPEG, "-y",
        "-t", "60",
        "-i", str(video_path),
        "-vn", "-acodec", "libmp3lame", "-q:a", "4",
        str(audio_path),
    ]
    try:
        res = subprocess.run(cmd, capture_output=True, timeout=45)
        if res.returncode == 0 and audio_path.exists() and audio_path.stat().st_size > 1000:
            return audio_path
    except Exception:
        pass
    return None


async def _analyze_with_gemini_vision(
    frames: list[Path],
    pacing_info: dict,
    transcript_snippet: str,
    wpm: int,
    user_config: dict | None = None,
) -> dict | None:
    """Use Gemini 2.5 Flash (multimodal free tier) to inspect keyframes & extract StyleBlueprint."""
    api_key = get_user_conf("api_keys.gemini", user_config, "").strip() or os.getenv("GEMINI_API_KEY", "").strip()
    if not api_key or not frames:
        return None

    model_name = get_user_conf("pipeline.gemini_model", user_config, GEMINI_MODEL)

    def _call() -> dict:
        from google import genai
        from google.genai import types

        client = genai.Client(api_key=api_key)
        parts = []
        for fp in frames:
            parts.append(types.Part.from_bytes(data=fp.read_bytes(), mime_type="image/jpeg"))

        prompt = f"""Analyze these {len(frames)} keyframes and metrics from a reference video to clone its editing style.
Measured metrics:
- Average cut length: {pacing_info['avg_cut_seconds']}s ({pacing_info['pacing']} pacing)
- Speaking speed: {wpm} WPM
- Transcript sample: "{transcript_snippet[:400]}"

Choose color_grade strictly from: ["clean_natural", "cinematic_contrast", "warm_vintage", "cool_cyber", "vibrant_pop", "moody_dark"].
Choose caption position strictly from: ["bottom", "center", "top"].

Return ONLY valid JSON matching this schema:
{{
  "style_name": "<short 2-4 word label, e.g. Fast Viral Hormozi or Moody Documentary>",
  "hook_pattern": "<1-line description of how the video hooks attention>",
  "visual_mood": "<e.g. high-contrast cinematic, bright energetic lifestyle, dark moody>",
  "color_grade": "<one of the 6 allowed presets>",
  "caption_style": {{
    "primary_color": "<#RRGGBB active highlight color, e.g. #FFD700>",
    "secondary_color": "<#RRGGBB base text color, e.g. #FFFFFF>",
    "outline_width": 4,
    "font_size_scale": 1.0,
    "position": "bottom",
    "words_per_chunk": 3,
    "uppercase": true
  }},
  "editing_notes": "<1 concise sentence of editing guidance>"
}}"""
        parts.append(prompt)

        resp = client.models.generate_content(
            model=model_name,
            contents=parts,
            config=types.GenerateContentConfig(
                temperature=0.4,
                response_mime_type="application/json",
            ),
        )
        raw = re.sub(r"```(?:json)?", "", resp.text or "").replace("```", "").strip()
        start = raw.find("{")
        obj, _ = json.JSONDecoder().raw_decode(raw, start)
        return obj

    try:
        return await asyncio.to_thread(_call)
    except Exception as exc:
        log.warning(f"Gemini Vision style extraction fallback ({exc})")
        return None


async def analyze_reference_video(
    url: str | None = None,
    file_path: Path | None = None,
    user_config: dict | None = None,
) -> dict:
    """
    Analyze a reference video (by URL or local file path) and return a StyleBlueprint dict.
    100% free and CPU-only.
    """
    if not url and not file_path:
        raise ValueError("Provide either a reference video URL or an uploaded file.")

    tmp_root = Path(os.getenv("TEMP", "D:/npm-tmp"))
    tmp_root.mkdir(parents=True, exist_ok=True)
    work_dir = Path(tempfile.mkdtemp(prefix="ref_style_", dir=str(tmp_root)))

    try:
        if file_path:
            video_path = Path(file_path)
        else:
            log.info(f"Downloading reference video via yt-dlp: {url}")
            video_path = await asyncio.to_thread(_download_reference_url, url, work_dir)

        log.info("Measuring reference video cut pacing (FFmpeg CPU)...")
        pacing_info = await asyncio.to_thread(_measure_video_pacing, video_path)

        # Extract keyframes + audio for Whisper
        frames = await asyncio.to_thread(_extract_keyframes, video_path, work_dir, pacing_info["duration"], 5)
        audio_path = await asyncio.to_thread(_extract_audio_for_whisper, video_path, work_dir)

        wpm = 150
        transcript_snippet = ""
        if audio_path:
            words = await extract_word_timings_whisper(audio_path)
            if words:
                transcript_snippet = " ".join(w["word"] for w in words[:80])
                span_sec = max(words[-1]["end"] - words[0]["start"], 1.0)
                wpm = int(round((len(words) / span_sec) * 60))

        # Multimodal Gemini analysis
        vision_data = await _analyze_with_gemini_vision(
            frames=frames,
            pacing_info=pacing_info,
            transcript_snippet=transcript_snippet,
            wpm=wpm,
            user_config=user_config,
        )

        default_blueprint = {
            "style_name": f"{pacing_info['pacing'].capitalize()} Reference Style",
            "hook_pattern": "Punchy opening statement matching reference rhythm",
            "visual_mood": "cinematic high-contrast",
            "color_grade": "cinematic_contrast",
            "caption_style": {
                "primary_color": "#FFD700",
                "secondary_color": "#FFFFFF",
                "outline_width": 4,
                "font_size_scale": 1.05,
                "position": "center" if pacing_info["pacing"] == "fast" else "bottom",
                "words_per_chunk": 3 if pacing_info["pacing"] == "fast" else 4,
                "uppercase": pacing_info["pacing"] == "fast",
            },
            "editing_notes": f"Match {pacing_info['avg_cut_seconds']}s cut rhythm at ~{wpm} WPM.",
        }

        if vision_data:
            if vision_data.get("color_grade") not in COLOR_GRADE_FILTERS:
                vision_data["color_grade"] = "cinematic_contrast"
            default_blueprint.update({k: v for k, v in vision_data.items() if v is not None})

        blueprint = {
            **default_blueprint,
            "avg_cut_seconds": pacing_info["avg_cut_seconds"],
            "recommended_scenes": pacing_info["recommended_scenes"],
            "pacing": pacing_info["pacing"],
            "wpm": wpm,
            "source": url or (file_path.name if file_path else "upload"),
        }
        log.info(
            f"StyleBlueprint extracted: {blueprint['style_name']!r} "
            f"(cuts={blueprint['avg_cut_seconds']}s, WPM={wpm}, grade={blueprint['color_grade']})"
        )
        return blueprint
    finally:
        shutil.rmtree(work_dir, ignore_errors=True)
