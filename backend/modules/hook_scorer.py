"""
modules/hook_scorer.py — Deterministic 21-Formula Hook Grader
==============================================================
Ports `hookscore.py` + `hooks.json` from `youtube-agent-skill` (MIT) into a
reusable backend module for `scripter.py` and `researcher.py`.

Scores any opening hook 0-100 across 5 properties:
  - SPECIFICITY (numbers, proper nouns vs vague adjectives/filler)
  - ADDRESS     (speaks directly to "you" in the first 6 words)
  - STAKES      (names cost, risk, loss, or urgency)
  - CURIOSITY   (opens a gap without resolving itself early)
  - BREVITY     (9-24 spoken words — ~4-10 seconds at 150 WPM)

Verdict uses weakest-link weighting: 60% mean + 40% min property score.
"""

from __future__ import annotations

import json
import os
import re
from pathlib import Path

_HOOKS_PATH = Path(__file__).resolve().parent / "hooks.json"

try:
    with open(_HOOKS_PATH, "r", encoding="utf-8") as _fh:
        _HOOKS_DATA = json.load(_fh)
    HOOK_FORMULAS: list[dict] = _HOOKS_DATA.get("hooks", [])
    HOOK_RULES: list[str] = _HOOKS_DATA.get("rules", [])
except Exception:
    HOOK_FORMULAS = []
    HOOK_RULES = []

FILLER = {
    "basically", "actually", "literally", "just", "really", "very", "so", "kind", "sort", "like",
    "guys", "hey", "welcome", "today", "video", "subscribe", "channel",
}
VAGUE = {
    "amazing", "incredible", "insane", "crazy", "huge", "massive", "game", "changer", "secret",
    "powerful", "ultimate", "best", "revolutionary", "mind", "blowing", "unbelievable",
}
CONCRETE = re.compile(
    r"\b(\d[\d,.]*\s?(%|k|m|x|s|m|h)?|\$\d|\d+\s?(second|minute|hour|day|week|month|year)s?)\b",
    re.I,
)
YOU = re.compile(r"\b(you|your|you're|youre|yourself|tum|aap|aapka|tumhara)\b", re.I)
STAKE = re.compile(
    r"\b(lose|lost|wasting|waste|quit|fail|broke|cost|risk|before|stop|never|die|dying|dead|mistake|ruin|destroy)\b",
    re.I,
)
CURIOSITY = re.compile(
    r"\b(why|how|what|which|until|before|but|nobody|almost|except|reason|actually|hidden|secretly)\b",
    re.I,
)

FIX_ADVICE = {
    "SPECIFICITY": "swap one adjective for a number, a name, or a date",
    "ADDRESS": "say 'you' (or 'your') in the first six words",
    "STAKES": "name what it costs them to keep doing it the current way",
    "CURIOSITY": "cut the half of the sentence that answers itself",
    "BREVITY": "keep it 9 to 24 words so it lands cleanly in under 10 seconds",
}


def _words(text: str) -> list[str]:
    return re.findall(r"[a-z0-9'%$.]+", text.lower())


def _specificity(text: str) -> int:
    w = _words(text)
    if not w:
        return 0
    nums = len(CONCRETE.findall(text))
    vague = sum(1 for x in w if x in VAGUE)
    filler = sum(1 for x in w if x in FILLER)
    s = 34 + nums * 22 - vague * 16 - filler * 5
    # Proper nouns that are not sentence-initial read as named things
    s += min(18, 6 * sum(1 for x in text.split()[1:] if x[:1].isupper()))
    return max(0, min(100, s))


def _address(text: str) -> int:
    n = len(YOU.findall(text))
    first = 30 if YOU.search(" ".join(text.split()[:6])) else 0
    return max(0, min(100, 26 + n * 20 + first))


def _stakes(text: str) -> int:
    n = len(STAKE.findall(text))
    return max(0, min(100, 22 + n * 26 + (14 if CONCRETE.search(text) else 0)))


def _curiosity(text: str) -> int:
    n = len(CURIOSITY.findall(text))
    q = 18 if text.strip().endswith("?") else 0
    closed = -18 if re.search(r"\b(because|so that|which means)\b", text, re.I) else 0
    return max(0, min(100, 24 + n * 17 + q + closed))


def _brevity(text: str) -> int:
    n = len(_words(text))
    if n == 0:
        return 0
    if 9 <= n <= 24:
        return 100
    if n < 9:
        return max(30, 100 - (9 - n) * 11)
    return max(10, 100 - (n - 24) * 7)


_PROPS = [
    ("SPECIFICITY", _specificity),
    ("ADDRESS", _address),
    ("STAKES", _stakes),
    ("CURIOSITY", _curiosity),
    ("BREVITY", _brevity),
]


def classify_formula(text: str) -> tuple[str, int]:
    """Match a hook or title against the 21 formulas in hooks.json."""
    best_name, best_hits = "Unclassified", 0
    for f in HOOK_FORMULAS:
        hits = sum(1 for p in f.get("match", []) if re.search(p, text, re.I))
        if hits > best_hits:
            best_name, best_hits = f["name"], hits
    return best_name, best_hits


def score_band(verdict: int) -> str:
    return "STRONG" if verdict >= 72 else "WORKABLE" if verdict >= 55 else "WEAK"


def score_hook(hook_text: str) -> dict:
    """Deterministically score a single opening hook."""
    clean = hook_text.strip()
    parts = {name: fn(clean) for name, fn in _PROPS}
    vals = list(parts.values())
    verdict = round(0.6 * (sum(vals) / len(vals)) + 0.4 * min(vals))
    formula, hits = classify_formula(clean)
    weakest = min(parts, key=parts.get)
    return {
        "hook": clean,
        "properties": parts,
        "verdict": verdict,
        "band": score_band(verdict),
        "formula": formula,
        "matched_patterns": hits,
        "weakest": weakest,
        "fix_tip": FIX_ADVICE[weakest],
    }


def rank_hooks(candidates: list[str]) -> list[dict]:
    """Score and rank a list of candidate hooks, best first."""
    scored = [score_hook(c) for c in candidates if c and c.strip()]
    scored.sort(key=lambda r: -r["verdict"])
    return scored


def format_formulas_for_prompt(limit: int = 12) -> str:
    """Compact summary of hook formulas to inject into Gemini scripting prompts."""
    lines = []
    for f in HOOK_FORMULAS[:limit]:
        lines.append(f"- {f['name']}: {f['shape']} (e.g. \"{f['example']}\")")
    return "\n".join(lines)
