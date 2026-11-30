# 🎓 YT-Short Creator AI — Technical Deep Dive & How It Works

This guide explains the full system architecture, end-to-end execution flow, CPU-only free tech stack, and key engineering design decisions behind **YT-Short Creator AI v3.5**.

---

## 🚀 1. High-Level Overview

> *"YT-Short Creator AI is a **multi-tenant, 100% free, CPU-only SaaS platform** for automated YouTube video & Shorts creation. It supports **any niche** and **multiple aspect ratios (`9:16`, `16:9`, `1:1`, `4:5`)**, discovers viral outliers via `yt-dlp`, clones editing styles from optional reference videos, stitches real HD stock video clips with CPU Whisper word-synced karaoke captions via FFmpeg, and pauses at a **Human Verification & Scene-by-Scene Editing Checkpoint** before publishing to YouTube as Private, Unlisted, or Public."*

---

## 🛠️ 2. End-to-End Execution Flow

1. **Auth & Multi-Tenant Config Load:** Users sign in via Supabase Auth. FastAPI loads isolated per-user credentials and settings from `user_settings` via `ConfigManager.load_user_config(user_id)`.
2. **Stage 0 — Optional Reference Video Style Cloning (`style_analyzer.py`):**
   - If a user pastes a YouTube/Reel URL (`yt-dlp`) or uploads an `.mp4`, the backend runs FFmpeg scene detection (`scdet`) to measure cut speed, `faster-whisper` (`int8` on CPU) to measure speaking speed (WPM), and Gemini 2.5 Flash Vision on 5 keyframes to produce a structured `StyleBlueprint` (caption colors/position, color grade, pacing, hook pattern).
3. **Stage 1 — Any-Niche Viral Outlier Research (`researcher.py`):**
   - Users can enter any custom topic or select **Auto-Viral Outlier** for any niche (*Finance, Fitness, History, Psychology, Motivation, Travel, Cooking, Gaming, Tech, Any, or Custom*).
   - Discovery priority: YouTube Data API v3 → zero-key `yt-dlp` YouTube Shorts outlier scanner → Google Trends (`pytrends`) → dynamic Google News RSS + Reddit JSON.
4. **Stage 2 — Brand-Voice Scripting & PAIR CHECK (`scripter.py` + `packager.py`):**
   - Gemini 2.5 Flash generates structured JSON containing `voiceover_text`, `english_subtitle_text`, YouTube SEO `metadata`, and a per-scene array (`scene_id`, `narration_segment`, `video_query`, `image_prompt`, `visual_mood`) adapted to the chosen niche, aspect ratio, and `StyleBlueprint`.
   - `packager.py` optimizes the Title + Thumbnail text pair for mobile readability.
5. **Stage 3 — Voiceover + CPU Whisper Alignment (`voicer.py`):**
   - Synthesizes audio via Edge-TTS (free default), Chatterbox, Kokoro, ElevenLabs, or Google Cloud TTS.
   - If the TTS engine doesn't emit word boundaries, `faster-whisper` (`tiny`, CPU `int8`, cached on `D:\whisper_models`) aligns exact word timestamps into `voiceover.words.json`.
6. **Stage 4 — Real Video Clips (`video_gen.py` + `backends/video/`):**
   - Fetches real HD stock clips matching each scene's `video_query` and orientation (`portrait` for `9:16`/`4:5`, `landscape` for `16:9`, `square` for `1:1`) via **Pexels** → **Pixabay** → **Wikimedia Commons** (with free image fallback if offline).
7. **Stage 5 — Multi-Format CPU FFmpeg Render (`video_builder.py`):**
   - Loops/trims and center-crops each real video clip (or applies Ken Burns `zoompan` for image scenes) to exact `(width, height)` with `-preset veryfast`.
   - Mixes voiceover (+ optional ducked BGM), applies optional reference color grading (`eq`/`colorbalance`), and burns word-synced karaoke `.ass` subtitles sized for the active aspect ratio.
8. **Stage 6 — Human Verification & Partial Scene Editing (`pipeline_runner.py`):**
   - When **Human Review before Publish** is enabled, the pipeline pauses at `pending_review`, saves `project_manifest.json` in `workspaces/{user_id}_{job_id}/`, and serves the preview in the Studio Monitor.
   - If the user requests edits (`POST /api/pipeline/{job_id}/edit`), **only modified scenes** (or updated narration) are regenerated and re-rendered into Revision `v2`, `v3`, etc.
9. **Stage 7 — Approved YouTube Publishing (`youtube_api.py` / `uploader.py`):**
   - On approval (`POST /api/pipeline/{job_id}/publish`), the user chooses **Private**, **Unlisted**, or **Public**. The backend publishes via YouTube Data API v3 OAuth (or persistent Playwright Chrome profile fallback), updates `video_jobs`, and cleans up the workspace.

---

## 💡 3. Key Engineering Highlights

- **100% Free & CPU-Only:** Zero paid APIs and zero GPU requirements — Pexels/Pixabay/Wikimedia stock video, `yt-dlp`, `faster-whisper` (`int8`), Edge-TTS, Gemini free tier, and FFmpeg `libx264` all run fast on standard CPU hardware.
- **Disk-Space-Safe Architecture:** Whisper models (`D:\whisper_models`), Chrome profiles (`D:\ChromeProfiles`), and temporary files stay off `C:\`.
- **Partial Regeneration via `project_manifest.json`:** Persisting per-scene metadata and media paths allows 5–10 second re-renders when editing a single scene instead of re-running the entire pipeline.
- **Non-Blocking Async Concurrency:** Blocking I/O (`yt-dlp`, FFmpeg, Whisper, Gemini SDK) runs inside `asyncio.to_thread()` while a custom `StateLogHandler` streams live logs over WebSockets (`/ws/logs`).
