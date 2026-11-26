---
name: yt-creator-automation
description: Antigravity-native YouTube Shorts automation skill pack (Gemini 2.5 Flash). Covers outlier virality research, brand-voice scripting, title/thumbnail PAIR CHECK packaging, and triggering the local YT-Short Creator AI SaaS pipeline.
---

# YT-Short Creator AI — Antigravity Automation Skill

Use this skill when the user wants to run, schedule, or optimize automated YouTube Shorts production using **Gemini + YT-Short Creator AI** (`SaaS_Project`).

## Capabilities (Gemini-Native Port of `youtube-agent-skill`)

1. **Outlier Virality Research (`backend/modules/researcher.py`)**
   - Uses `find_viral_topic(user_config, past_topics)` to score recent niche videos by outlier multiplier (`views ÷ channel median`) via YouTube Data API v3, deduplicating against past `video_jobs`, with automatic fallback to Google Trends and AI/Tech RSS feeds.

2. **Brand-Voice Scripting (`backend/modules/scripter.py`)**
   - Injects the user's `channel_voice` persona (`audience`, `language_style`, `tone`, `hook_style`, `cta`, `forbidden_words`) into Gemini 2.5 Flash structured JSON output.

3. **Title & Thumbnail Packaging + PAIR CHECK (`backend/modules/packager.py`)**
   - Generates 3 paired Title + Thumbnail A/B/C variants and runs deterministic `run_pair_check(title, thumbnail_text)`:
     - Mobile fit: `len(title) <= 60`
     - Zero repeated content words between thumbnail overlay text and title
     - Concise thumbnail text (`<= 5` words)

4. **Studio Video Render (`backend/modules/video_builder.py`)**
   - Applies Ken Burns `zoompan`, FFmpeg EDL silence trimming (`silenceremove`), optional ducked BGM, and word-level karaoke ASS captions (using Edge-TTS `WordBoundary` timestamps).

5. **Autopilot Scheduling**
   - Multi-tenant SaaS users configure schedules via `/api/schedule` (`backend/core/scheduler.py`).
   - For local personal channel autopilot, pair this skill with Antigravity's `/schedule` command to trigger a daily run via `POST http://127.0.0.1:8000/api/pipeline/run`.
