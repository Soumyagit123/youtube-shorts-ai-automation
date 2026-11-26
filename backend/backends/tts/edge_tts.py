"""
backends/tts/edge_tts.py — Microsoft Edge TTS Backend (with Automatic Fallback)
================================================================================
Free, no API key required. Uses Microsoft Azure voices via edge-tts and captures
WordBoundary timestamps for karaoke captions.

If Microsoft rejects the WebSocket handshake (HTTP 403 / Sec-MS-GEC block),
automatically falls back to:
  1. Gemini 2.5 Flash TTS (`gemini-2.5-flash-preview-tts`) using the user's
     existing Gemini API key (high-quality Hindi/English/Hinglish)
  2. Lightweight Google Translate TTS HTTP fallback (zero extra dependencies)
"""

import asyncio
import json
import logging
import os
import re
import subprocess
import wave
from pathlib import Path
from urllib.parse import urlencode

import requests

from backends.base import TTSBackend
from core.utils import get_user_conf

logger = logging.getLogger("ghost.tts.edge")

BACKEND_DIR = Path(__file__).resolve().parent.parent.parent
LOCAL_FFMPEG = BACKEND_DIR / "ffmpeg" / "ffmpeg.exe"
FFMPEG = str(LOCAL_FFMPEG) if LOCAL_FFMPEG.exists() else "ffmpeg"


def _split_chunks(text: str, max_len: int = 180) -> list[str]:
    sentences = re.split(r"(?<=[।.!?])\s+", text.strip())
    chunks: list[str] = []
    cur = ""
    for s in sentences:
        if cur and len(cur) + len(s) + 1 > max_len:
            chunks.append(cur.strip())
            cur = s
        else:
            cur = f"{cur} {s}" if cur else s
    if cur.strip():
        chunks.append(cur.strip())
    return chunks or [text[:max_len]]


async def _fallback_gemini_tts(text: str, output_path: str, api_key: str) -> str:
    """Synthesize speech via Gemini 2.5 Flash TTS using the user's existing Gemini API key."""
    from google import genai
    from google.genai import types

    def _run_gemini() -> str:
        client = genai.Client(api_key=api_key)
        response = client.models.generate_content(
            model="gemini-2.5-flash-preview-tts",
            contents=f"Read this narration naturally with high energy and clear pacing:\n\n{text}",
            config=types.GenerateContentConfig(
                response_modalities=["AUDIO"],
                speech_config=types.SpeechConfig(
                    voice_config=types.VoiceConfig(
                        prebuilt_voice_config=types.PrebuiltVoiceConfig(voice_name="Kore")
                    )
                ),
            ),
        )
        pcm_bytes = None
        for part in response.candidates[0].content.parts:
            if getattr(part, "inline_data", None) and part.inline_data.data:
                pcm_bytes = part.inline_data.data
                break
        if not pcm_bytes:
            raise RuntimeError("Gemini TTS returned no audio data")

        wav_path = str(Path(output_path).with_suffix(".wav"))
        with wave.open(wav_path, "wb") as wf:
            wf.setnchannels(1)
            wf.setsampwidth(2)
            wf.setframerate(24000)
            wf.writeframes(pcm_bytes)

        if output_path.endswith(".mp3"):
            subprocess.run(
                [FFMPEG, "-y", "-i", wav_path, "-codec:a", "libmp3lame", "-q:a", "2", output_path],
                check=True,
                capture_output=True,
            )
            try:
                os.remove(wav_path)
            except OSError:
                pass
        else:
            os.replace(wav_path, output_path)
        return output_path

    return await asyncio.to_thread(_run_gemini)


async def _fallback_gtts_http(text: str, language: str, output_path: str) -> str:
    """Zero-dependency HTTP fallback via Google Translate TTS (works for hi/en/bn)."""
    lang_code = "hi" if language.lower() in ("hi", "hindi", "hinglish") else ("bn" if language.lower() in ("bn", "bengali") else "en")
    chunks = _split_chunks(text, max_len=175)

    def _fetch_all() -> str:
        headers = {"User-Agent": "Mozilla/5.0"}
        with open(output_path, "wb") as out_f:
            for chunk in chunks:
                qs = urlencode({"ie": "UTF-8", "tl": lang_code, "client": "tw-ob", "q": chunk})
                resp = requests.get(f"https://translate.google.com/translate_tts?{qs}", headers=headers, timeout=20)
                resp.raise_for_status()
                out_f.write(resp.content)
        return output_path

    return await asyncio.to_thread(_fetch_all)


class EdgeTTS(TTSBackend):
    """Free cloud TTS using Microsoft Edge voices with automatic Gemini/Google fallback."""

    @property
    def name(self) -> str:
        return "Edge TTS"

    @property
    def requires_key(self) -> bool:
        return False

    @property
    def is_local(self) -> bool:
        return False

    async def synthesize(
        self,
        text: str,
        language: str,
        output_path: str,
        user_config: dict | None = None,
    ) -> str:
        import edge_tts

        configured_voice = get_user_conf("tts.edge_tts_voice", user_config, "hi-IN-MadhurNeural")
        if language.lower() in ("hi", "hindi", "hinglish"):
            voice = configured_voice or "hi-IN-MadhurNeural"
        elif configured_voice and not configured_voice.startswith("hi-"):
            voice = configured_voice
        else:
            voice = "en-US-GuyNeural"

        logger.info(f"Edge TTS: voice={voice}, text={len(text)} chars → {output_path}")

        try:
            communicate = edge_tts.Communicate(text, voice)
            word_timings: list[dict] = []

            with open(output_path, "wb") as audio_file:
                async for chunk in communicate.stream():
                    if chunk["type"] == "audio":
                        audio_file.write(chunk["data"])
                    elif chunk["type"] == "WordBoundary":
                        start_s = chunk["offset"] / 10_000_000.0
                        dur_s = chunk["duration"] / 10_000_000.0
                        word_timings.append({
                            "word": chunk["text"],
                            "start": round(start_s, 3),
                            "end": round(start_s + dur_s, 3),
                        })

            if word_timings:
                timings_path = Path(output_path).with_suffix(".words.json")
                with open(timings_path, "w", encoding="utf-8") as tf:
                    json.dump(word_timings, tf, ensure_ascii=False)
                logger.info(f"Edge TTS: captured {len(word_timings)} word timestamps → {timings_path.name}")

            logger.info(f"Edge TTS: saved → {output_path}")
            return output_path

        except Exception as exc:
            logger.warning(f"Edge TTS blocked/failed ({exc}) — switching to automatic fallback TTS...")

            # Fallback 1: Gemini 2.5 Flash TTS (reuses existing Gemini API key)
            gemini_key = get_user_conf("api_keys.gemini", user_config, "").strip() or os.getenv("GEMINI_API_KEY", "").strip()
            if gemini_key:
                try:
                    result = await _fallback_gemini_tts(text, output_path, gemini_key)
                    logger.info(f"Fallback Gemini TTS succeeded → {result}")
                    return result
                except Exception as g_exc:
                    logger.warning(f"Gemini TTS fallback failed ({g_exc}) — trying HTTP TTS fallback...")

            # Fallback 2: Zero-dependency Google Translate TTS
            try:
                result = await _fallback_gtts_http(text, language, output_path)
                logger.info(f"Fallback HTTP TTS succeeded → {result}")
                return result
            except Exception as h_exc:
                raise RuntimeError(
                    f"All TTS engines failed. Edge TTS: {exc} | Fallback: {h_exc}"
                ) from h_exc

    def validate_config(self, config_data: dict) -> tuple[bool, str]:
        try:
            import edge_tts  # noqa: F401
            return (True, "")
        except ImportError:
            return (False, "edge-tts package not installed. Run: pip install edge-tts")
