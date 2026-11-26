"""
modules/scripter.py — Brand-Voice Gemini Script Generator
=========================================================
Combines Gemini 2.5 Flash Structured JSON output with the user's
`channel_voice` persona (equivalent to `voice.md`) and optional
`research_brief` outlier blueprint.
"""

import asyncio
import json
import os
import re

from google import genai
from google.genai import errors, types

from config import GEMINI_MODEL, VOICEOVER_LANG, get_logger
from core.utils import get_user_conf

log = get_logger("scripter")


def _build_prompt(
    topic: str,
    lang: str,
    image_count: int = 6,
    channel_voice: dict | None = None,
    research_brief: dict | None = None,
) -> str:
    """Build the Gemini prompt injecting channel_voice persona and outlier blueprint."""
    voice = channel_voice or {}
    lang_style = voice.get("language_style") or lang.capitalize()
    audience = voice.get("audience") or "General Tech & AI Enthusiasts"
    tone = voice.get("tone") or "High-energy, punchy, curiosity-driven"
    hook_style = voice.get("hook_style") or "Shocking hook question or personal test"
    cta = voice.get("cta") or ("Follow karo aur notification on karo" if lang.lower() in ("hi", "hindi") else "Subscribe for daily AI secrets")
    forbidden = voice.get("forbidden_words") or []
    if isinstance(forbidden, list):
        forbidden_str = ", ".join(forbidden) if forbidden else "None"
    else:
        forbidden_str = str(forbidden)

    hindi_note = (
        "Write voiceover_text in natural Hindi/Hinglish (Devanagari script for Hindi TTS)."
        if lang.lower() in ("hi", "hindi")
        else ""
    )

    blueprint_block = ""
    if research_brief and research_brief.get("source") == "youtube_outlier":
        blueprint_block = (
            f"\nVIRAL OUTLIER BLUEPRINT:\n"
            f"- Winning Reference: \"{research_brief.get('reference_title', topic)}\"\n"
            f"- Outlier Multiplier: {research_brief.get('outlier_score', 1.0)}x channel median\n"
            f"- Deconstruct WHY this title/concept went viral, then adapt the angle uniquely for THIS channel.\n"
        )

    scenes = ['"<English Stable Diffusion/FLUX prompt, scene 1 — cinematic vertical 9:16, photorealistic, 8K>"']
    for i in range(2, image_count + 1):
        scenes.append(f'"<scene {i}>"')
    scenes_json = ",\n    ".join(scenes)

    return f"""You are an elite viral YouTube Shorts scriptwriter and retention strategist.

CHANNEL VOICE PROFILE (voice.md):
- Target Audience: {audience}
- Language Style: {lang_style}
- Tone & Pacing: {tone}
- Preferred Hook Style: {hook_style}
- Closing CTA: {cta}
- Forbidden Words/Clichés: {forbidden_str}
{blueprint_block}
IMPORTANT LANGUAGE RULES:
- "voiceover_text" MUST be written in {lang_style}. {hindi_note}
- "english_subtitle_text" MUST be clean, punchy English (or Hinglish Latin script if Hinglish) with NO emojis and NO special symbols — used directly for video subtitles.
- "image_prompts" MUST always be in English (for high-quality vertical 9:16 generation).
- "title" MUST be max 58 characters (so it never truncates on mobile).
- "description" and "tags" MUST be in English for YouTube SEO.

Output ONLY a valid JSON object matching this exact schema:
{{
  "voiceover_text": "<45-60 second energetic narration — 112 to 150 words, shocking hook opening, short punchy sentences, closing CTA>",
  "english_subtitle_text": "<exact clean English/Latin translation of voiceover_text, no emojis>",
  "hook_blueprint": "<1-line summary of the psychological hook pattern used>",
  "image_prompts": [
    {scenes_json}
  ],
  "metadata": {{
    "title": "<viral YouTube Short title, MAX 58 chars>",
    "description": "<compelling SEO description ~180 words with hashtags>",
    "tags": ["tag1","tag2","tag3","tag4","tag5","tag6","tag7","tag8","tag9","tag10"]
  }}
}}

Topic: "{topic}"

Generate the JSON now:"""


def _extract_json(raw: str) -> dict:
    cleaned = re.sub(r"```(?:json)?", "", raw).strip().replace("```", "")
    start = cleaned.find("{")
    if start == -1:
        raise ValueError("No JSON object found in Gemini response.")
    decoder = json.JSONDecoder()
    obj, _ = decoder.raw_decode(cleaned, start)
    return obj


async def generate_script(
    topic: str,
    lang: str | None = None,
    user_config: dict | None = None,
    research_brief: dict | None = None,
) -> dict:
    language = (lang or get_user_conf("pipeline.language", user_config, VOICEOVER_LANG)).lower()
    image_count = int(get_user_conf("image.image_count", user_config, 6))
    channel_voice = get_user_conf("channel_voice", user_config, {})

    log.info(f"Generating script: topic={topic!r}  lang={language!r}  images={image_count}")

    api_key = get_user_conf("api_keys.gemini", user_config, "").strip() or os.getenv("GEMINI_API_KEY", "")
    if not api_key:
        raise ValueError("No Gemini API key was provided. Please add it in Settings.")

    client = genai.Client(api_key=api_key)
    prompt = _build_prompt(
        topic=topic,
        lang=language,
        image_count=image_count,
        channel_voice=channel_voice,
        research_brief=research_brief,
    )
    model_name = get_user_conf("pipeline.gemini_model", user_config, GEMINI_MODEL)

    for attempt in range(1, 11):
        log.debug(f"Gemini API call ({model_name}, attempt {attempt}) …")
        try:
            def _gen():
                return client.models.generate_content(
                    model=model_name,
                    contents=prompt,
                    config=types.GenerateContentConfig(
                        temperature=0.85,
                        response_mime_type="application/json",
                    ),
                )

            response = await asyncio.to_thread(_gen)
            raw_text = response.text
            script = _extract_json(raw_text)

            required = {"voiceover_text", "image_prompts", "metadata"}
            if not required.issubset(script.keys()):
                raise KeyError(f"Missing keys: {required - script.keys()}")

            if "english_subtitle_text" not in script or not script["english_subtitle_text"].strip():
                script["english_subtitle_text"] = script["voiceover_text"]

            log.info(f"Script generated: {script['metadata']['title']}")
            return script

        except errors.ClientError as e:
            if "429" in str(e) or "RESOURCE_EXHAUSTED" in str(e):
                backoff = min(2 ** attempt, 60)
                log.warning(f"Quota Exhausted (429). Retrying in {backoff}s... (Attempt {attempt}/10)")
                await asyncio.sleep(backoff)
                continue
            raise e
        except Exception as e:
            log.warning(f"Attempt {attempt} failed: {e}")
            if attempt >= 10:
                raise e
            await asyncio.sleep(2)

    raise RuntimeError("Script generation failed after 10 attempts.")
