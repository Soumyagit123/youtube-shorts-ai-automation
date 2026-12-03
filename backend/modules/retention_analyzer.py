"""
modules/retention_analyzer.py — YouTube Audience Retention Leak Detector
=========================================================================
Ports `retention.py` from `youtube-agent-skill` (MIT) into a backend module.

Accepts a YouTube Studio Audience Retention CSV string (plus optional transcript
SRT/VTT/JSON) and pinpoints three distinct problems:
  - HOOK LEAK: % lost in the first 30 seconds (or first 10% if duration unknown)
  - CLIFFS:    steepest single drops + what was being said at each drop
  - SLIDE:     steady bleed rate across the middle of the video
"""

from __future__ import annotations

import csv
import io
from modules.transcript_tools import parse_transcript


def _load_csv_text(csv_text: str) -> list[tuple[float, float]]:
    rows: list[tuple[float, float]] = []
    reader = csv.reader(io.StringIO(csv_text))
    for r in reader:
        nums = []
        for c in r:
            cleaned = c.strip().replace("%", "").replace(",", "")
            try:
                nums.append(float(cleaned))
            except ValueError:
                nums.append(None)
        vals = [n for n in nums if n is not None]
        if len(vals) >= 2:
            rows.append((vals[0], vals[1]))
    return rows


def analyze_retention(
    csv_text: str,
    transcript_text: str | None = None,
    duration_seconds: float | None = None,
) -> dict:
    """Analyze YouTube Studio audience-retention CSV data and locate leaks."""
    rows = _load_csv_text(csv_text)
    if len(rows) < 8:
        raise ValueError("Need at least 8 numeric data points in the retention CSV.")

    xs = [r[0] for r in rows]
    ys = [r[1] for r in rows]
    pct_axis = max(xs) <= 100.5

    def _at_seconds(x: float) -> float | None:
        if not pct_axis:
            return round(x, 1)
        if duration_seconds:
            return round((x / 100.0) * duration_seconds, 1)
        return None

    start = ys[0] or 100.0
    cutoff = 30.0 if not pct_axis else ((30.0 / duration_seconds * 100.0) if duration_seconds else 10.0)
    hook_end = min((y for x, y in rows if x <= cutoff), default=start)
    hook_leak = round(start - hook_end, 2)
    hook_verdict = "healthy" if hook_leak < 25 else "leaking" if hook_leak < 40 else "severe"

    drops = []
    for i in range(1, len(rows)):
        d = ys[i - 1] - ys[i]
        span = (xs[i] - xs[i - 1]) or 1.0
        drops.append((d / span, xs[i - 1], xs[i], d))
    drops.sort(reverse=True)

    cliffs = [
        {
            "from": round(a1, 2),
            "to": round(b1, 2),
            "lost": round(d, 2),
            "at_seconds": _at_seconds(a1),
        }
        for _, a1, b1, d in drops[:5]
        if d > 0.8
    ]

    mid = [rate for rate, x0, _, _ in drops if x0 > cutoff]
    slide = round(sum(mid) / len(mid), 3) if mid else 0.0

    said: dict[str, str] = {}
    if transcript_text and transcript_text.strip():
        cues = parse_transcript(transcript_text)
        for c in cliffs:
            t = c["at_seconds"]
            if t is None:
                continue
            near = [q[2] for q in cues if q[0] <= t + 4.0 and q[1] >= t - 4.0]
            if near:
                said[str(c["from"])] = " ".join(near)[:160]
                c["said"] = said[str(c["from"])]

    return {
        "points": len(rows),
        "start_pct": round(start, 2),
        "end_pct": round(ys[-1], 2),
        "hook_leak": hook_leak,
        "hook_verdict": hook_verdict,
        "cliffs": cliffs,
        "slide_per_unit": slide,
        "said": said,
        "recommendation": (
            "Fix the first 15 seconds first — viewers are leaving before the hook finishes."
            if hook_leak >= 25
            else (
                "Tighten the specific cliff moments where viewers dropped."
                if cliffs
                else "Retention drop is a steady middle slide — tighten pacing and cut filler."
            )
        ),
    }
