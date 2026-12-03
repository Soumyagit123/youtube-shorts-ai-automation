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

from config import GEMINI_MODEL, VOICEOVER_LANG, get_logger, resolve_aspect_ratio
from core.utils import get_user_conf
from modules.hook_scorer import format_formulas_for_prompt, rank_hooks, score_hook

log = get_logger("scripter")


def _build_prompt(
    topic: str,
    lang: str,
    image_count: int = 6,
    channel_voice: dict | None = None,
    research_brief: dict | None = None,
    niche: str = "Any",
    aspect_ratio: str = "9:16",
    style_blueprint: dict | None = None,
) -> str:
    """Build the Gemini prompt injecting channel_voice persona, niche, aspect ratio, and outlier blueprint."""
    voice = channel_voice or {}
    lang_style = voice.get("language_style") or lang.capitalize()
    niche_label = niche if niche and niche.lower() != "any" else "general viral storytelling"
    audience = voice.get("audience") or f"Curious viewers interested in {niche_label}"
    tone = voice.get("tone") or "High-energy, punchy, curiosity-driven"
    hook_style = voice.get("hook_style") or "Shocking hook question, mystery, or bold statement"
    cta = voice.get("cta") or ("Follow karo aur notification on karo" if lang.lower() in ("hi", "hindi") else "Subscribe for more stories like this")
    forbidden = voice.get("forbidden_words") or []
    if isinstance(forbidden, list):
        forbidden_str = ", ".join(forbidden) if forbidden else "None"
    else:
        forbidden_str = str(forbidden)

    ar_info = resolve_aspect_ratio(aspect_ratio)
    framing_desc = f"{aspect_ratio} {ar_info['orientation']} ({ar_info['width']}x{ar_info['height']})"

    hindi_note = (
        "Write voiceover_text in natural Hindi/Hinglish (Devanagari script for Hindi TTS)."
        if lang.lower() in ("hi", "hindi")
        else ""
    )

    blueprint_block = ""
    if research_brief and research_brief.get("source") in ("youtube_outlier", "ytdlp_outlier"):
        formula_note = research_brief.get("hook_formula", "Unclassified")
        blueprint_block = (
            f"\nVIRAL OUTLIER BLUEPRINT:\n"
            f"- Winning Reference: \"{research_brief.get('reference_title', topic)}\"\n"
            f"- Outlier Multiplier: {research_brief.get('outlier_score', 1.0)}x channel median\n"
            f"- Detected Hook Formula: {formula_note}\n"
            f"- Deconstruct WHY this title/concept went viral, then adapt the angle uniquely for THIS channel.\n"
        )

    style_block = ""
    if style_blueprint:
        style_block = (
            f"\nREFERENCE VIDEO STYLE TO CLONE:\n"
            f"- Style Name: {style_blueprint.get('style_name', 'Reference Style')}\n"
            f"- Pacing: {style_blueprint.get('pacing', 'fast')} (~{style_blueprint.get('avg_cut_seconds', 2.5)}s per cut, ~{style_blueprint.get('wpm', 155)} WPM)\n"
            f"- Hook Formula: {style_blueprint.get('hook_pattern', '')}\n"
            f"- Visual Mood: {style_blueprint.get('visual_mood', '')}\n"
            f"- Editing Notes: {style_blueprint.get('editing_notes', '')}\n"
            f"- Mirror this exact pacing, hook energy, and visual aesthetic across all scenes.\n"
        )

    formulas_block = format_formulas_for_prompt(12)

    return f"""You are an elite viral YouTube video scriptwriter and retention strategist specializing in {niche_label}.

CHANNEL VOICE PROFILE (voice.md):
- Content Niche: {niche_label}
- Video Format / Aspect Ratio: {framing_desc}
- Target Audience: {audience}
- Language Style: {lang_style}
- Tone & Pacing: {tone}
- Preferred Hook Style: {hook_style}
- Closing CTA: {cta}
- Forbidden Words/Clichés: {forbidden_str}
{blueprint_block}{style_block}
PROVEN HOOK FORMULAS (pick 5 distinct formulas for "hook_candidates", then open "voiceover_text" with the strongest one):
{formulas_block}

RETENTION & SCRIPTING RULES:
- NO channel intro, NO "hey guys", NO "welcome back", NO early subscribe pitch (kills 0:30 retention).
- Confirm the title's promise in the very first sentence (9-24 words, concrete number/name, speak directly to "you", name the stakes, open a curiosity gap).
- "voiceover_text" MUST be written in {lang_style}. {hindi_note}
- "english_subtitle_text" MUST be clean, punchy English (or Hinglish Latin script if Hinglish) with NO emojis and NO special symbols — used directly for video subtitles.
- "scenes" MUST contain EXACTLY {image_count} objects covering the entire narration from hook to CTA.
- Each scene's "video_query" MUST be a 2-4 word English stock-footage search query (e.g. "ocean waves drone", "person running sunrise", "ancient library books").
- Each scene's "image_prompt" MUST be a detailed English visual prompt framed for {framing_desc}.
- "title" MUST be max 58 characters (so it never truncates on mobile).
- "description" and "tags" MUST be in English for YouTube SEO (first 2 lines of description = search snippet, max 15 focused tags).

Output ONLY a valid JSON object matching this exact schema:
{{
  "hook_candidates": [
    "<Candidate hook 1 in English/Hinglish, 9-24 words, concrete & high stakes>",
    "<Candidate hook 2 using a different formula>",
    "<Candidate hook 3 using a different formula>",
    "<Candidate hook 4 using a different formula>",
    "<Candidate hook 5 using a different formula>"
  ],
  "voiceover_text": "<45-60 second energetic narration — 112 to 150 words, starting with the strongest hook, short punchy sentences, one closing CTA>",
  "english_subtitle_text": "<exact clean English/Latin translation of voiceover_text, no emojis>",
  "hook_blueprint": "<1-line summary of the psychological hook formula used>",
  "scenes": [
    {{
      "scene_id": 1,
      "narration_segment": "<portion of voiceover spoken during this scene>",
      "video_query": "<2-4 word English stock video search query>",
      "image_prompt": "<cinematic {framing_desc} visual prompt, photorealistic, 8K>",
      "visual_mood": "<e.g. dramatic, energetic, mysterious, inspiring>"
    }}
  ],
  "metadata": {{
    "title": "<viral YouTube title, MAX 58 chars>",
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
    niche: str | None = None,
    aspect_ratio: str | None = None,
    style_blueprint: dict | None = None,
) -> dict:
    language = (lang or get_user_conf("pipeline.language", user_config, VOICEOVER_LANG)).lower()
    default_scenes = int(get_user_conf("image.image_count", user_config, 6))
    image_count = int((style_blueprint or {}).get("recommended_scenes") or default_scenes)
    channel_voice = get_user_conf("channel_voice", user_config, {})
    active_niche = (niche or get_user_conf("pipeline.niche", user_config, "Any") or "Any").strip()
    active_ar = (aspect_ratio or get_user_conf("pipeline.aspect_ratio", user_config, "9:16") or "9:16").strip()

    log.info(f"Generating script: topic={topic!r}  niche={active_niche!r}  ar={active_ar}  lang={language!r}  scenes={image_count}")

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
        niche=active_niche,
        aspect_ratio=active_ar,
        style_blueprint=style_blueprint,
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
            raw_text = response.text or ""
            if not raw_text.strip():
                raise ValueError("Empty response returned by Gemini.")
            script = _extract_json(raw_text)

            required = {"voiceover_text", "metadata"}
            if not required.issubset(script.keys()):
                raise KeyError(f"Missing keys: {required - script.keys()}")

            # Normalize structured scenes <-> legacy image_prompts
            scenes = script.get("scenes")
            if isinstance(scenes, list) and scenes:
                normalized_scenes = []
                for idx, sc in enumerate(scenes, start=1):
                    if isinstance(sc, dict):
                        img_p = str(sc.get("image_prompt") or sc.get("video_query") or topic).strip()
                        vid_q = str(sc.get("video_query") or img_p[:40]).strip()
                        normalized_scenes.append({
                            "scene_id": idx,
                            "narration_segment": str(sc.get("narration_segment") or "").strip(),
                            "video_query": vid_q,
                            "image_prompt": img_p,
                            "visual_mood": str(sc.get("visual_mood") or "cinematic").strip(),
                        })
                script["scenes"] = normalized_scenes
                script["image_prompts"] = [s["image_prompt"] for s in normalized_scenes]
            elif isinstance(script.get("image_prompts"), list) and script["image_prompts"]:
                script["scenes"] = [
                    {
                        "scene_id": idx,
                        "narration_segment": "",
                        "video_query": " ".join(str(p).split()[:4]),
                        "image_prompt": str(p),
                        "visual_mood": "cinematic",
                    }
                    for idx, p in enumerate(script["image_prompts"], start=1)
                ]
            else:
                raise KeyError("Missing scenes / image_prompts in Gemini response")

            if "english_subtitle_text" not in script or not script["english_subtitle_text"].strip():
                script["english_subtitle_text"] = script["voiceover_text"]

            # Run deterministic 21-formula Hook Tournament grader
            raw_candidates = [
                str(c).strip()
                for c in (script.get("hook_candidates") or [])
                if str(c).strip()
            ]
            first_line = re.split(r"(?<=[.!?])\s+", script["english_subtitle_text"].strip())[0].strip()
            if first_line and first_line not in raw_candidates:
                raw_candidates.append(first_line)
            ranked_hooks = rank_hooks(raw_candidates) if raw_candidates else [score_hook(first_line)]
            winner = ranked_hooks[0]
            script["hook_analysis"] = {
                "winning_hook": winner["hook"],
                "verdict": winner["verdict"],
                "band": winner["band"],
                "formula": winner["formula"],
                "properties": winner["properties"],
                "weakest": winner["weakest"],
                "fix_tip": winner["fix_tip"],
                "candidates": ranked_hooks[:5],
            }
            if not script.get("hook_blueprint"):
                script["hook_blueprint"] = f"{winner['formula']} ({winner['verdict']}/100 {winner['band']})"

            log.info(
                f"Script generated: {script['metadata']['title']} ({len(script['scenes'])} scenes) | "
                f"Hook Grader: {winner['verdict']}/100 [{winner['band']}] ({winner['formula']})"
            )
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
