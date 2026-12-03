---
name: yt-creator-automation
description: Antigravity-native YouTube Shorts & VOD automation skill pack (Gemini 2.5 Flash + youtube-agent-skill quality engines). Covers outlier virality research + formula tagging, 21-formula hook tournament grading, brand-voice scripting, deep Title/Thumbnail PAIR CHECK linting, EDL/Chapters/Shorts repurposing, retention leak diagnosis, and triggering the local YT-Short Creator AI SaaS pipeline.
---

# YT-Short Creator AI — Antigravity Pro Automation Skill

Use this skill when the user wants to run, schedule, or optimize automated YouTube Shorts & VOD production using **Gemini + YT-Short Creator AI** (`SaaS_Project`).

## Capabilities (Gemini-Native + Full `youtube-agent-skill` Quality Engines)

1. **Outlier Virality Research + Formula Classification (`backend/modules/researcher.py`)**
   - Uses `find_viral_topic(user_config, past_topics)` to score recent niche videos by outlier multiplier (`views ÷ channel median`) via YouTube Data API v3 or zero-key `yt-dlp`, deduplicating against past `video_jobs`, and classifying the winning outlier's hook formula against the 21 formulas in `backend/modules/hooks.json`.

2. **21-Formula Hook Tournament & Brand-Voice Scripting (`backend/modules/hook_scorer.py`, `backend/modules/scripter.py`)**
   - Injects `channel_voice` (`voice.md`) + 21 proven hook formulas into Gemini 2.5 Flash.
   - Generates **5 candidate hooks** and grades every candidate deterministically (`score_hook()` across Specificity, Address, Stakes, Curiosity, Brevity with weakest-link weighting: `60% mean + 40% min`), logging the winning hook score and formula.
   - Standalone endpoint: `POST /api/tools/score-hook`.

3. **Deep Title & Thumbnail Packaging + PAIR CHECK Linter (`backend/modules/packager.py`)**
   - Generates **5 paired Title + Thumbnail A–E variants** and lints each deterministically with `run_pair_check(title, thumbnail_text)`:
     - Desktop fit (`<= 60` chars) + 40-char mobile truncation preview
     - Zero repeated content words between thumbnail overlay text and title
     - Crisp thumbnail text (`1–4` words)
     - Max 2 ALL-CAPS words, vague clickbait word penalty, concrete figure check, front-loaded subject check
   - Standalone endpoint: `POST /api/tools/lint-title`.

4. **VOD Transcript EDL, Validated Chapters & Shorts Finder (`backend/modules/transcript_tools.py`)**
   - `analyze_deadair()`: detects `DEAD` air gaps, `FILLER` cues, and `REPEAT` retakes from SRT/VTT/Whisper JSON.
   - `generate_chapters()`: outputs YouTube-valid chapters (`0:00` start, ≥3 chapters, ≥10s each).
   - `find_short_candidates()`: finds self-contained 20–55s Shorts clips inside long VODs and scores their opening lines.
   - Standalone endpoint: `POST /api/tools/transcript-edl`.

5. **Audience Retention Leak Analyzer (`backend/modules/retention_analyzer.py`)**
   - Parses YouTube Studio retention CSV + optional transcript to isolate `hook_leak`, steepest `cliffs` (and what was said at each drop), and middle `slide`.
   - Standalone endpoint: `POST /api/tools/retention`.

6. **Studio Video Render & Autopilot (`backend/modules/video_builder.py`, `backend/core/scheduler.py`)**
   - Applies Ken Burns `zoompan` / real stock B-roll, FFmpeg silence trimming, optional ducked BGM, and word-level karaoke ASS captions.
   - Multi-tenant SaaS scheduling via `/api/schedule`, or local personal channel autopilot with Antigravity `/schedule` calling `POST http://127.0.0.1:8000/api/pipeline/run`.
