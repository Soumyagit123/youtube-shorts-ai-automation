# 🎬 YT-Short Creator AI — Complete Run & Architecture Reference

Everything you need to run, maintain, and scale your automated YouTube Shorts SaaS — including **which account/service powers each stage** of the pipeline.

---

## 1. Accounts & Services Map (What Each Account Is Used For)

| Stage / Feature | Primary Service / Account | Where to Get It | Cost / Free Tier | Automatic Fallback |
| :--- | :--- | :--- | :--- | :--- |
| **Auth, DB & MP4 Storage** | **Supabase** (`SUPABASE_URL` + `SUPABASE_SERVICE_ROLE_KEY` in `backend/.env`, `NEXT_PUBLIC_SUPABASE_*` in `frontend/.env.local`) | [supabase.com](https://supabase.com) | Free tier | Local dev fallback |
| **Trend / Outlier Research** | **YouTube Data API v3 Key** *(optional)* | [console.cloud.google.com](https://console.cloud.google.com) | Free quota (10K units/day) | Google Trends (`pytrends`) → Tech RSS feeds (TechCrunch, Verge, Ars, VentureBeat, Wired) |
| **Script Generation** | **Google AI Studio (Gemini API Key)** — `gemini-2.5-flash` | [aistudio.google.com](https://aistudio.google.com) | Free tier | Retry with exponential backoff |
| **Title & Thumbnail `PAIR CHECK`** | **Google AI Studio (Gemini API Key)** — `gemini-2.5-flash` | Same Gemini key | Free tier | Base script title |
| **Voiceover (TTS)** | **Edge TTS** (no account) → **Gemini 2.5 Flash TTS** (`gemini-2.5-flash-preview-tts`) | Same Gemini key (no extra key needed) | **\$0 Free** | Auto-switches from Edge TTS (on `403`) → Gemini 2.5 Flash TTS → Google Translate HTTP TTS *(or use ElevenLabs / Chatterbox / Kokoro)* |
| **9:16 AI Image Generation** | **Cloudflare Workers AI** (`@cf/black-forest-labs/flux-1-schnell`) — Account ID + Workers AI Token | [dash.cloudflare.com](https://dash.cloudflare.com) → **AI → Workers AI → Use REST API** | **\$0 Free** (~250 FLUX images/day, 2–3s each, no credit card) | Wikimedia Commons public API → Local Pillow gradient backdrop *(or Fal.ai / Replicate / ComfyUI / Stable Horde)* |
| **Video Assembly & Subtitles** | **FFmpeg** (bundled locally in `backend/ffmpeg/ffmpeg.exe`) | Included in repo | **\$0 Local** | — |
| **YouTube Auto-Upload** | **Option A:** Local Chrome Profile (`D:\ChromeProfiles\...`) via Playwright<br>**Option B:** YouTube Data API v3 OAuth (Client ID + Secret) | Option A: Log in once via **Setup New Profile**<br>Option B: [console.cloud.google.com](https://console.cloud.google.com) | **\$0 Free** | Saved in Supabase Storage & **History** tab even if upload is skipped |

---

## 2. How the End-to-End Pipeline Works

1. **Outlier / Trend Research (`backend/modules/researcher.py`)**:
   - Finds high-performing AI/Tech topics in your `channel_voice.niche_keywords` (via YouTube Outlier Multiplier if a YT API key is set, otherwise Google Trends → RSS feeds), deduplicating against your past `video_jobs`.
2. **Brand-Voice Scripting (`backend/modules/scripter.py`)**:
   - Sends the topic + your **`VOICE.MD` Channel Persona** (audience, Hinglish/Hindi/English style, tone, hook style, CTA, forbidden words) to **Gemini 2.5 Flash** using strict JSON output.
3. **Packaging & `PAIR CHECK` (`backend/modules/packager.py`)**:
   - Generates 3 paired Title + Thumbnail concepts and validates `len(title) <= 60` (fits on mobile) and **zero repeated words** between thumbnail overlay text and title.
4. **Voiceover Synthesis (`backend/modules/voicer.py` & `backends/tts/edge_tts.py`)**:
   - Tries Edge TTS (with `WordBoundary` karaoke timings); if Microsoft returns `403`, seamlessly switches to **Gemini 2.5 Flash TTS** using your existing Gemini key.
5. **9:16 Scene Generation (`backend/modules/image_gen.py` & `backends/image/cloudflare_ai.py`)**:
   - Generates all vertical scenes via **Cloudflare FLUX.1 Schnell** (~2–3s per image) and smart-fits them cleanly to `1080×1920` PNG via Pillow.
6. **FFmpeg Studio Render (`backend/modules/video_builder.py`)**:
   - Applies EDL dead-silence trimming (`silenceremove`), Ken Burns `zoompan` motion per scene, optional ducked BGM, and burns word-synced karaoke `.ass` captions into `final_short.mp4`.
7. **Cloud Storage & YouTube Publishing (`backend/modules/pipeline_runner.py`, `uploader.py`, `youtube_api.py`)**:
   - Uploads the final MP4 to Supabase Storage (`youtube-automation` bucket), records the job in `video_jobs` (visible in **`📜 HISTORY`**), and publishes to YouTube via **YouTube Data API v3 OAuth** (if connected) or directly through **YouTube Studio** (`<channel_url>/videos/upload?d=ud`) using your logged-in Chrome profile.

---

## 3. Start the Servers (PowerShell)

Open two PowerShell terminals inside `d:\AI-projects\YT_Generator\Hunter-Ghost-Creator\SaaS_Project`:

### Terminal 1 — Backend (FastAPI on port `8000`)
```powershell
cd backend; ..\..\venv\Scripts\python.exe main.py
```

### Terminal 2 — Frontend (Next.js on port `3000`)
```powershell
cd frontend; npm run dev
```

Then open **`http://localhost:3000`** in your browser and log in.

> **One-time Supabase DB setup:** Run `supabase/migrations/0002_automation_upgrade.sql` in your Supabase SQL Editor so `channel_voice`, `youtube_oauth`, `packaging`, `analytics`, and `channel_schedules` persist in Postgres.

---

## 4. Recommended 100% Free Working Settings (`⚙ SETTINGS` tab)

1. **API Keys**:
   - **Gemini API Key**: From [aistudio.google.com](https://aistudio.google.com) (powers Scripts, `PAIR CHECK`, and automatic TTS fallback).
   - **Cloudflare Account ID** & **Cloudflare Workers AI Token**: From [dash.cloudflare.com](https://dash.cloudflare.com) → **AI → Workers AI → Use REST API** (powers fast free FLUX.1 images).
   - *(Optional)* **YouTube Data API v3 Key** (for Outlier Virality scoring) & **YouTube OAuth Client ID/Secret** (for cloud uploads, 1-click publish, comments, and analytics sync).
2. **Channel Voice Persona (`VOICE.MD`)**: Set your niche keywords, audience, language style (`Hinglish` / `Hindi` / `English`), hook style, and CTA.
3. **Audio (`TTS BACKEND`)**: Select **`EDGE TTS`** (auto-falls back to Gemini 2.5 Flash TTS seamlessly).
4. **Vision (`IMAGE BACKEND`)**: Select **`CLOUDFLARE FLUX (FREE)`**.
5. **Core Parameters (`PIPELINE`)**:
   - **Gemini Model**: `gemini-2.5-flash`
   - **Language**: `hi` / `en` / `bn`
   - **Image Count**: `4` or `6`
   - **Broadcast Mode**: `unlisted` (for review) or `public`
   - **Auto-Publish to YouTube**: Checked for automatic upload (or unchecked to stage in History first).
6. **YouTube Account**:
   - Either connect **Cloud OAuth** (`🔗 CONNECT YOUTUBE CHANNEL`), **or** select your active **Chrome Profile** under **`CHROME PROFILES`**.
7. Click **`💾 SAVE CONFIGURATION`** (saved permanently in Supabase — survives backend restarts).

---

## 5. Run Manually or on 100% Hands-Free Autopilot

- **Manual Run (`▶ PIPELINE`)**: Enter a topic or check **`AUTO-VIRAL OUTLIER`**, then click **`▶ INITIALIZE SEQUENCE`**.
- **Review & Analytics (`📜 HISTORY`)**: Watch/download any rendered MP4, click **`🚀 PUBLISH TO YT`** (if OAuth is connected), or click **`📊 SYNC YT ANALYTICS`** to pull live views/likes/comments.
- **Autopilot (`⚙ SETTINGS → AUTOPILOT SCHEDULER`)**:
  1. Check **`ENABLE AUTOPILOT`**.
  2. Pick **Cadence** (`Hourly`, `Daily`, or `Weekdays`), **Run Time** (`HH:MM`), and **Timezone** (e.g., `Asia/Kolkata`).
  3. Toggle **`AUTOPILOT AUTO-PUBLISH`** ON (hands-free upload) or OFF (stage in History Review Queue).
  4. Click **`🕒 SAVE AUTOPILOT SCHEDULE`**. Keep the backend running — the header shows **`● AUTOPILOT ON`**.

---

## 6. Verification Commands

```powershell
# Backend QA & unit tests (run from SaaS_Project)
..\venv\Scripts\python.exe backend\test_saas_api.py
..\venv\Scripts\python.exe backend\test_automation_suite.py

# Frontend lint & production build
cd frontend; npm run lint; npm run build
```
