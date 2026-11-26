"""
modules/packager.py — Title & Thumbnail CTR Packaging + PAIR CHECK
===================================================================
Ports the `/yt-package` concept from `youtube-agent-skill` to Gemini:
  1. Generates 3 paired (Title + Thumbnail Text + Thumbnail Visual Prompt) variants.
  2. Runs deterministic `PAIR CHECK` heuristics on every variant:
       - `mobile_fit`: len(title) <= 60 (never truncates on mobile feeds)
       - `no_word_overlap`: thumbnail text does NOT repeat content words from the title
       - `thumb_punchy`: thumbnail overlay is 2-4 bold words
  3. Selects the best passing variant (or falls back cleanly to the best candidate).
"""

import asyncio
import json
import os
import re

from google import genai
from google.genai import types

from config import GEMINI_MODEL, get_logger
from core.utils import get_user_conf

log = get_logger("packager")

STOP_WORDS = {
    "a", "an", "the", "is", "are", "was", "were", "in", "on", "at", "to",
    "for", "of", "and", "or", "it", "this", "that", "my", "your", "you",
    "i", "me", "we", "they", "ne", "ka", "ki", "ke", "ko", "se", "hai", "ye",
}


def _content_words(text: str) -> set[str]:
    words = re.findall(r"[a-zA-Z0-9]+", text.lower())
    return {w for w in words if len(w) > 2 and w not in STOP_WORDS}


def run_pair_check(title: str, thumbnail_text: str) -> dict:
    """
    Deterministic PAIR CHECK validator matching youtube-agent-skill:
      - Fits on mobile (<= 60 chars)
      - Zero repeated content words between title and thumbnail text
      - Concise thumbnail text (<= 5 words)
    """
    title_clean = title.strip()
    thumb_clean = thumbnail_text.strip()

    title_len = len(title_clean)
    mobile_fit = 0 < title_len <= 60

    title_words = _content_words(title_clean)
    thumb_words = _content_words(thumb_clean)
    repeated = sorted(title_words & thumb_words)
    no_repeated_words = len(repeated) == 0

    thumb_word_count = len(thumb_clean.split())
    thumb_punchy = 1 <= thumb_word_count <= 5

    passed = mobile_fit and no_repeated_words and thumb_punchy
    score = (40 if mobile_fit else 0) + (40 if no_repeated_words else 0) + (20 if thumb_punchy else 0)

    return {
        "passed": passed,
        "score": score,
        "title_length": title_len,
        "mobile_fit": mobile_fit,
        "no_repeated_words": no_repeated_words,
        "repeated_words": repeated,
        "thumb_punchy": thumb_punchy,
    }


async def generate_packaging(
    topic: str,
    base_title: str,
    voiceover_text: str,
    user_config: dict | None = None,
) -> dict:
    """
    Generate 3 Title + Thumbnail A/B/C variants via Gemini and validate
    each with `run_pair_check`. Returns the winning variant plus all candidates.
    """
    api_key = get_user_conf("api_keys.gemini", user_config, "").strip() or os.getenv("GEMINI_API_KEY", "")
    channel_voice = get_user_conf("channel_voice", user_config, {})
    lang_style = channel_voice.get("language_style", "Hinglish")
    audience = channel_voice.get("audience", "Tech & AI Creators")

    if not api_key:
        check = run_pair_check(base_title[:60], "WATCH NOW")
        return {
            "selected": {
                "variant": "A",
                "title": base_title[:60],
                "thumbnail_text": "WATCH NOW",
                "thumbnail_prompt": f"Dramatic high-contrast YouTube thumbnail for {topic}, cinematic 8K",
                "pair_check": check,
            },
            "variants": [],
        }

    client = genai.Client(api_key=api_key)
    model_name = get_user_conf("pipeline.gemini_model", user_config, GEMINI_MODEL)

    prompt = f"""You are a YouTube CTR & Packaging expert.
Create 3 high-CTR Title + Thumbnail pairs (Variants A, B, C) for this Short.

Audience: {audience}
Language Style: {lang_style}
Topic: {topic}
Draft Title: {base_title}
Script Excerpt: {voiceover_text[:350]}

STRICT PAIR CHECK RULES (EVERY variant MUST follow these):
1. "title" MUST be <= 58 characters (fits on mobile without truncation).
2. "thumbnail_text" MUST be 2 to 4 bold punchy words.
3. ZERO REPEATED WORDS: "thumbnail_text" MUST NOT repeat ANY content word used in "title". They must complement each other (e.g., Title: "This FREE AI Agent Runs My Channel", Thumbnail: "ZERO MANUAL WORK").

Output ONLY valid JSON:
{{
  "variants": [
    {{
      "variant": "A",
      "title": "<max 58 chars>",
      "thumbnail_text": "<2-4 punchy words, zero overlap with title>",
      "thumbnail_prompt": "<English visual prompt for bold high-contrast thumbnail>"
    }},
    {{
      "variant": "B",
      "title": "<max 58 chars>",
      "thumbnail_text": "<2-4 punchy words, zero overlap with title>",
      "thumbnail_prompt": "<English visual prompt>"
    }},
    {{
      "variant": "C",
      "title": "<max 58 chars>",
      "thumbnail_text": "<2-4 punchy words, zero overlap with title>",
      "thumbnail_prompt": "<English visual prompt>"
    }}
  ]
}}"""

    try:
        def _call():
            return client.models.generate_content(
                model=model_name,
                contents=prompt,
                config=types.GenerateContentConfig(
                    temperature=0.8,
                    response_mime_type="application/json",
                ),
            )

        resp = await asyncio.to_thread(_call)
        data = json.loads(resp.text)
        variants = data.get("variants", [])

        evaluated = []
        for v in variants:
            t = str(v.get("title", base_title)).strip()
            th = str(v.get("thumbnail_text", "")).strip()
            check = run_pair_check(t, th)
            evaluated.append({
                "variant": v.get("variant", "A"),
                "title": t,
                "thumbnail_text": th,
                "thumbnail_prompt": v.get("thumbnail_prompt", ""),
                "pair_check": check,
            })

        if not evaluated:
            raise ValueError("Empty packaging variants returned by Gemini")

        # Pick highest-scoring passing variant
        evaluated.sort(key=lambda x: (x["pair_check"]["passed"], x["pair_check"]["score"]), reverse=True)
        selected = evaluated[0]
        pc = selected["pair_check"]
        log.info(
            f"Packaging selected [Variant {selected['variant']}]: "
            f"title={selected['title']!r} ({pc['title_length']}/60) | "
            f"thumb={selected['thumbnail_text']!r} | pair_check={'PASS' if pc['passed'] else 'WARN'}"
        )
        return {"selected": selected, "variants": evaluated}

    except Exception as exc:
        log.warning(f"Packaging generation failed ({exc}) — using base title")
        safe_title = base_title[:60]
        return {
            "selected": {
                "variant": "A",
                "title": safe_title,
                "thumbnail_text": "MUST SEE",
                "thumbnail_prompt": f"High-contrast cinematic YouTube thumbnail about {topic}",
                "pair_check": run_pair_check(safe_title, "MUST SEE"),
            },
            "variants": [],
        }
