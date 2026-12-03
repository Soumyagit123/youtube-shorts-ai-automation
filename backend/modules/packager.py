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
    "i", "me", "we", "they", "how", "what", "why", "with",
    "ne", "ka", "ki", "ke", "ko", "se", "hai", "ye",
}

VAGUE_WORDS = {
    "amazing", "incredible", "insane", "crazy", "huge", "massive", "ultimate",
    "best", "powerful", "secret", "revolutionary", "mindblowing", "epic",
    "perfect", "complete", "everything", "unbelievable",
}

DESKTOP_LIMIT = 60
MOBILE_LIMIT = 40
HARD_LIMIT = 100


def _words(text: str) -> list[str]:
    return re.findall(r"[a-z0-9']+", text.lower())


def _content_words(text: str) -> set[str]:
    return {w for w in _words(text) if len(w) > 2 and w not in STOP_WORDS}


def run_pair_check(title: str, thumbnail_text: str) -> dict:
    """
    Deterministic Title + Thumbnail PAIR CHECK linter (ported from `title.py`
    in `youtube-agent-skill`):
      - Desktop fit (<= 60 chars) + 40-char mobile feed truncation preview
      - Zero repeated content words between title and thumbnail text
      - Crisp thumbnail text (1-4 words; 3 is ideal at feed size)
      - Max 2 ALL-CAPS words (anti-spam)
      - Vague clickbait adjective penalty
      - Concrete number/date check & front-loaded subject check
    """
    title_clean = title.strip()
    thumb_clean = thumbnail_text.strip()

    title_len = len(title_clean)
    issues: list[tuple[str, str]] = []
    good: list[str] = []

    if title_len > HARD_LIMIT:
        issues.append(("length", f"{title_len} chars — exceeds YouTube's {HARD_LIMIT}-char hard limit"))
    elif title_len > DESKTOP_LIMIT:
        issues.append(("length", f"{title_len} chars — desktop search cuts near {DESKTOP_LIMIT}"))
    else:
        good.append(f"{title_len} chars, inside the {DESKTOP_LIMIT}-char desktop cut")

    mobile_head = title_clean[:MOBILE_LIMIT].rsplit(" ", 1)[0] if title_len > MOBILE_LIMIT else title_clean
    if title_len > MOBILE_LIMIT:
        issues.append(("mobile", f'mobile feed shows "{mobile_head}..." — ensure subject survives'))

    caps = [w for w in title_clean.split() if len(w) > 2 and w.isupper()]
    if len(caps) > 2:
        issues.append(("shouting", f"{len(caps)} ALL-CAPS words — max 2 before it reads as spam"))
    elif caps:
        good.append(f"{len(caps)} ALL-CAPS word(s) for emphasis")

    title_w = _words(title_clean)
    vague = sorted({w for w in title_w if w in VAGUE_WORDS})
    if vague:
        issues.append(("vague", f"{', '.join(vague)} — swap for a number, name, or date"))

    nums = re.findall(r"\d[\d,.]*%?", title_clean)
    if nums:
        good.append(f"concrete figure ({', '.join(nums[:3])})")
    else:
        issues.append(("no-number", "no number, date, or concrete figure"))

    if title_clean.endswith("?"):
        good.append("open question in title")

    front = [w for w in title_w[:3] if w not in STOP_WORDS]
    front_loaded = len(front) > 0
    if not front_loaded:
        issues.append(("front-load", "first 3 words are filler — move the subject forward"))

    title_words = _content_words(title_clean)
    thumb_words = _content_words(thumb_clean)
    repeated = sorted(title_words & thumb_words)
    no_repeated_words = len(repeated) == 0
    if not no_repeated_words:
        issues.append(("duplicate", f"thumbnail repeats title words: {', '.join(repeated)}"))
    else:
        good.append("thumbnail and title carry different words")

    thumb_word_count = len(_words(thumb_clean))
    thumb_punchy = 1 <= thumb_word_count <= 4
    if thumb_word_count > 4:
        issues.append(("thumb-length", f"{thumb_word_count} words on thumbnail — 3-4 max at feed size"))

    mobile_fit = 0 < title_len <= DESKTOP_LIMIT
    score = max(0, min(100, 100 - 14 * len(issues) + 4 * len(good)))
    passed = mobile_fit and no_repeated_words and thumb_punchy and len(caps) <= 2

    return {
        "passed": passed,
        "score": score,
        "title_length": title_len,
        "mobile_fit": mobile_fit,
        "mobile_head": mobile_head,
        "no_repeated_words": no_repeated_words,
        "repeated_words": repeated,
        "thumb_punchy": thumb_punchy,
        "all_caps_count": len(caps),
        "vague_words": vague,
        "has_concrete_figure": bool(nums),
        "front_loaded": front_loaded,
        "issues": [{"kind": k, "message": m} for k, m in issues],
        "good": good,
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
Create 5 high-CTR Title + Thumbnail pairs (Variants A, B, C, D, E) for this video.

Audience: {audience}
Language Style: {lang_style}
Topic: {topic}
Draft Title: {base_title}
Script Excerpt: {voiceover_text[:350]}

STRICT PAIR CHECK RULES (EVERY variant is graded by a deterministic linter):
1. "title" MUST be <= 58 characters (and put the main subject inside the first 40 chars so mobile feeds don't cut it off).
2. Use a concrete number, date, or specific name — NEVER vague fluff words (amazing, insane, crazy, ultimate, secret, best, huge).
3. Maximum 2 ALL-CAPS words per title (more reads as spam).
4. "thumbnail_text" MUST be 2 to 3 bold punchy words (4 max).
5. ZERO REPEATED WORDS: "thumbnail_text" MUST NOT repeat ANY content word used in "title". They must complement each other (e.g., Title: "3 Morning Habits Costing You 2 Hours", Thumbnail: "FIX BY 8AM").

Output ONLY valid JSON:
{{
  "variants": [
    {{
      "variant": "A",
      "title": "<max 58 chars, subject in first 40>",
      "thumbnail_text": "<2-3 punchy words, zero overlap with title>",
      "thumbnail_prompt": "<English visual prompt for bold high-contrast thumbnail>"
    }},
    {{
      "variant": "B",
      "title": "<max 58 chars>",
      "thumbnail_text": "<2-3 punchy words, zero overlap with title>",
      "thumbnail_prompt": "<English visual prompt>"
    }},
    {{
      "variant": "C",
      "title": "<max 58 chars>",
      "thumbnail_text": "<2-3 punchy words, zero overlap with title>",
      "thumbnail_prompt": "<English visual prompt>"
    }},
    {{
      "variant": "D",
      "title": "<max 58 chars>",
      "thumbnail_text": "<2-3 punchy words, zero overlap with title>",
      "thumbnail_prompt": "<English visual prompt>"
    }},
    {{
      "variant": "E",
      "title": "<max 58 chars>",
      "thumbnail_text": "<2-3 punchy words, zero overlap with title>",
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
