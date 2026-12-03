"""
modules/transcript_tools.py — EDL Dead-Air Detector & YouTube Chapter Generator
================================================================================
Ports `deadair.py` and `chapters.py` from `youtube-agent-skill` (MIT) into
reusable backend utilities for long-form VODs and Shorts:

  - `parse_transcript(raw_text, fmt)` -> list[(start, end, text)]
  - `analyze_deadair(cues, floor=0.45)` -> EDL cuts (DEAD, FILLER, REPEAT)
  - `generate_chapters(cues, target=7)` -> YouTube-validated chapters (>=3, 0:00 start, >=10s each)
  - `find_short_candidates(cues, min_s=20, max_s=55)` -> self-contained Shorts moments from a long VOD
"""

from __future__ import annotations

import json
import re
from modules.hook_scorer import score_hook

FILLER_ONLY = re.compile(
    r"^[\s,.-]*((um+|uh+|er+|ah+|so|okay|ok|right|yeah|like|anyway|basically|"
    r"actually|you know|i mean|let me see|hold on)[\s,.-]*)+$",
    re.I,
)

CHAPTER_STOP = set(
    "the a an of for to in on and or is are was were be been with this that it as at by from "
    "you your i my we our they them he she but so if then than there here what which who how "
    "when where why not no yes do does did just really very like about into over out up down "
    "can could will would should have has had get got make made go going went one two".split()
)


def parse_timestamp(ts: str) -> float:
    s = ts.strip().replace(",", ".")
    parts = s.split(":")
    if len(parts) == 3:
        return int(parts[0]) * 3600 + int(parts[1]) * 60 + float(parts[2])
    if len(parts) == 2:
        return int(parts[0]) * 60 + float(parts[1])
    return float(s)


def parse_transcript(raw: str, is_json: bool = False) -> list[tuple[float, float, str]]:
    """Parse SRT, VTT, or Whisper JSON transcript text into (start, end, text) cues."""
    text = raw.strip()
    if not text:
        return []

    if is_json or text.startswith("{") or text.startswith("["):
        try:
            d = json.loads(text)
            segs = d.get("segments", d if isinstance(d, list) else [])
            return [
                (float(s["start"]), float(s["end"]), (s.get("text") or "").strip())
                for s in segs
                if isinstance(s, dict) and "start" in s and "end" in s
            ]
        except Exception:
            pass

    cues: list[list] = []
    cur = None
    for line in text.splitlines():
        m = re.match(r"\s*(\d[\d:.,]+)\s*-->\s*(\d[\d:.,]+)", line)
        if m:
            cur = [parse_timestamp(m.group(1)), parse_timestamp(m.group(2)), []]
            cues.append(cur)
        elif cur is not None and line.strip() and not line.strip().isdigit():
            cur[2].append(line.strip())
    return [(a, b, " ".join(t)) for a, b, t in cues if t]


def _norm_words(text: str) -> list[str]:
    return re.sub(r"[^a-z ]", "", text.lower()).split()


def analyze_deadair(cues: list[tuple[float, float, str]], floor: float = 0.45) -> dict:
    """
    Build an Edit Decision List (EDL) flagging:
      - DEAD:   gaps between spoken cues longer than `floor` seconds
      - FILLER: cues that are purely filler ("um", "basically", "you know")
      - REPEAT: restarted sentences (even with filler in between)
    """
    if not cues:
        return {"duration": 0.0, "cuts": [], "removed": 0.0, "out": 0.0, "saved_pct": 0.0}

    dur = cues[-1][1]
    cuts: list[dict] = []
    for i, (s, e, t) in enumerate(cues):
        if FILLER_ONLY.match(t):
            cuts.append({"kind": "FILLER", "start": round(s, 3), "end": round(e, 3), "why": t.strip()[:48]})
        if i:
            gap = s - cues[i - 1][1]
            if gap > floor:
                keep = floor / 2.0
                cuts.append({
                    "kind": "DEAD",
                    "start": round(cues[i - 1][1] + keep, 3),
                    "end": round(s - keep, 3),
                    "why": f"{gap:.2f}s gap",
                })
        if t.strip() and not FILLER_ONLY.match(t):
            j = i - 1
            while j >= 0 and (FILLER_ONLY.match(cues[j][2]) or not cues[j][2].strip()):
                j -= 1
            if j >= 0:
                a1, b1 = _norm_words(cues[j][2])[:5], _norm_words(t)[:5]
                if len(a1) >= 3 and a1 == b1:
                    cuts.append({
                        "kind": "REPEAT",
                        "start": round(cues[j][0], 3),
                        "end": round(cues[j][1], 3),
                        "why": f'restart of "{" ".join(a1)}"',
                    })

    cuts = [c for c in cuts if c["end"] > c["start"]]
    cuts.sort(key=lambda c: c["start"])
    removed = round(sum(c["end"] - c["start"] for c in cuts), 3)
    out = round(max(0.0, dur - removed), 3)
    saved_pct = round((removed / dur * 100.0) if dur > 0 else 0.0, 1)
    return {
        "duration": round(dur, 3),
        "cue_count": len(cues),
        "floor": floor,
        "cuts": cuts,
        "removed": removed,
        "out": out,
        "saved_pct": saved_pct,
    }


def _keywords(text: str) -> set[str]:
    return {w for w in re.findall(r"[a-z']{4,}", text.lower()) if w not in CHAPTER_STOP}


def _mmss(seconds: float) -> str:
    t = int(seconds)
    h, m, s = t // 3600, (t % 3600) // 60, t % 60
    return f"{h}:{m:02d}:{s:02d}" if h else f"{m}:{s:02d}"


def generate_chapters(cues: list[tuple[float, float, str]], target: int = 7) -> dict:
    """
    Generate YouTube-validated chapters from timestamped cues.
    Enforces YouTube's rules: starts at 0:00, >=3 chapters, >=10s each.
    """
    if len(cues) < 3:
        return {"valid": False, "chapters": [], "block": "", "reason": "Too few cues to chapter"}

    dur = cues[-1][1]
    cand = []
    for i in range(1, len(cues)):
        gap = cues[i][0] - cues[i - 1][1]
        before = " ".join(c[2] for c in cues[max(0, i - 12):i])
        after = " ".join(c[2] for c in cues[i:i + 12])
        kb, ka = _keywords(before), _keywords(after)
        shift = 1.0 - (len(kb & ka) / len(kb | ka)) if (kb | ka) else 0.0
        cand.append((gap * 1.6 + shift * 3.2, cues[i][0], i))
    cand.sort(reverse=True)

    picked = [0.0]
    min_len = 10.0
    for _, t, _ in cand:
        if len(picked) >= target:
            break
        if all(abs(t - p) >= min_len for p in picked) and (dur - t) >= min_len:
            picked.append(t)
    picked.sort()

    chapters = []
    for n, t in enumerate(picked):
        end = picked[n + 1] if n + 1 < len(picked) else dur
        text = " ".join(c[2] for c in cues if c[0] >= t and c[1] <= end)
        kw = list(_keywords(text))
        kw.sort(key=lambda w: -text.lower().count(w))
        title = " ".join(w.capitalize() for w in kw[:3]) or ("Intro" if n == 0 else f"Part {n + 1}")
        chapters.append({
            "start": round(t, 2),
            "label": _mmss(t),
            "draft_title": title,
            "seconds": round(end - t, 2),
        })

    valid = (
        len(chapters) >= 3
        and chapters[0]["start"] == 0.0
        and all(c["seconds"] >= min_len for c in chapters)
    )
    block = "\n".join(f"{c['label']} {c['draft_title']}" for c in chapters)
    return {"valid": valid, "chapters": chapters, "block": block}


def find_short_candidates(
    cues: list[tuple[float, float, str]],
    min_seconds: float = 20.0,
    max_seconds: float = 55.0,
    top_k: int = 5,
) -> list[dict]:
    """
    Scan a long-form VOD transcript for self-contained 20-55s Shorts candidates
    and rank them by opening-line hook score (`hook_scorer.py`).
    """
    if not cues:
        return []

    candidates: list[dict] = []
    n = len(cues)
    i = 0
    while i < n:
        start_t = cues[i][0]
        j = i
        while j < n and (cues[j][1] - start_t) < min_seconds:
            j += 1
        while j + 1 < n and (cues[j + 1][1] - start_t) <= max_seconds:
            # Stop at a clean sentence ending once inside the window
            if cues[j][2].rstrip().endswith((".", "!", "?")):
                break
            j += 1
        if j < n:
            end_t = cues[j][1]
            span = end_t - start_t
            if min_seconds <= span <= max_seconds + 5.0:
                snippet = " ".join(c[2] for c in cues[i:j + 1]).strip()
                first_line = cues[i][2].strip()
                hs = score_hook(first_line)
                candidates.append({
                    "start": round(start_t, 2),
                    "end": round(end_t, 2),
                    "duration": round(span, 2),
                    "timecode": f"{_mmss(start_t)} - {_mmss(end_t)}",
                    "first_line": first_line,
                    "hook_score": hs["verdict"],
                    "hook_band": hs["band"],
                    "hook_formula": hs["formula"],
                    "transcript": snippet[:500],
                })
        i = max(i + 1, j + 1)

    candidates.sort(key=lambda c: -c["hook_score"])
    return candidates[:top_k]
