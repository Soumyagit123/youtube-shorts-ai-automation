# 🎬 YT-SHORT CREATOR AI — Automated YouTube Video Production SaaS (100% Free · CPU-Only)

![YT-Short Creator AI Banner](assets/banner.png)

A multi-tenant, **100% free & CPU-only** SaaS platform built for **end-to-end automated YouTube video & Shorts production**. Create videos across **any niche** and **any aspect ratio (`9:16`, `16:9`, `1:1`, `4:5`)** using real HD stock video clips, CPU Whisper karaoke captions, optional reference video style cloning, and a **Human Verification & Scene-by-Scene Editing Checkpoint** before publishing to YouTube as **Private**, **Unlisted**, or **Public**.

---

## ✨ What's New (v3.5 — Phases 1–4)

- **🌍 Any Niche & Auto-Viral Outlier Discovery:** Choose from 10 built-in niches (*Any, Finance, Fitness, Psychology, History, Motivation, Travel, Cooking, Gaming, Tech*) or enter any **Custom** niche. Toggle **Auto-Viral Outlier** to discover high-performing viral topics automatically using free `yt-dlp` YouTube Shorts scanning, YouTube Data API v3, Google Trends, Reddit JSON, and dynamic Google News RSS.
- **📐 Multi-Format Video Sizes:** Render in **`9:16`** (`1080×1920` Shorts/Reels), **`16:9`** (`1920×1080` Standard YouTube), **`1:1`** (`1080×1080` Square), or **`4:5`** (`1080×1350` Portrait Feed) with adaptive studio preview and subtitle sizing.
- **🎞️ Real HD Stock Video Clips (CPU-Only, $0):** Replaces static slideshows with real, topic-matched HD video clips from **Pexels** (free API), **Pixabay** (free API), and **Wikimedia Commons** (zero-key fallback), with an option to switch to AI Images (Cloudflare FLUX / Pollinations) anytime.
- **🗣️ CPU `faster-whisper` Word-Synced Karaoke Captions:** Automatically extracts exact word-level timestamps on CPU (`int8`, cached on `D:\whisper_models`) for any TTS engine (Edge TTS, Chatterbox, Kokoro, ElevenLabs, Google TTS).
- **🎨 Optional Reference Video Style Cloning:** Paste any YouTube Short/Reel URL or upload an `.mp4` to extract its cut pacing, speaking speed (WPM), caption style, hook formula, and color grade (`StyleBlueprint`) and apply it automatically to your generated video.
- **✅ Human Verification & Scene-by-Scene Editing:** Pipeline pauses at `pending_review` so you can watch the rendered preview, edit the title/voiceover or regenerate **only specific scenes**, and then choose **Private**, **Unlisted**, or **Public** before publishing to YouTube via OAuth API or Chrome Studio automation.

---

## 🚀 System Architecture & Execution Flow

```mermaid
graph TD
    classDef nodeStyle fill:#eef2ff,stroke:#6366f1,stroke-width:1.5px,color:#1e1b4b;
    classDef dbStyle fill:#ecfdf5,stroke:#10b981,stroke-width:1.5px,color:#064e3b;
    classDef outStyle fill:#fef2f2,stroke:#ef4444,stroke-width:1.5px,color:#7f1d1d;
    classDef runnerStyle fill:#fffbeb,stroke:#f59e0b,stroke-width:1.5px,color:#78350f;

    UI[Next.js Broadcast Studio UI]:::nodeStyle
    API[FastAPI Backend Server]:::nodeStyle
    UI <-->|REST API + WebSockets| API

    DB[(Supabase PostgreSQL)]:::dbStyle
    ST[Supabase Storage]:::dbStyle
    API <-->|Auth & Multi-Tenant Sync| DB
    API -->|Upload Preview & Final MP4| ST

    Runner[PipelineRunner]:::runnerStyle
    API -->|Async Task| Runner

    subgraph Production_Pipeline ["CPU-Only Free Production Pipeline"]
        Style[Style Analyzer<br/>yt-dlp + Whisper + Gemini Vision]:::nodeStyle
        Res[Researcher<br/>yt-dlp Outlier / Trends / RSS]:::nodeStyle
        Scr[Scripter & Packager<br/>Gemini 2.5 Flash + PAIR CHECK]:::nodeStyle
        Voice[Voicer + CPU Whisper<br/>Edge-TTS + faster-whisper]:::nodeStyle
        Vis[Real Video / Visuals Gen<br/>Pexels / Pixabay / Wikimedia]:::nodeStyle
        VB[FFmpeg Video Builder<br/>9:16 · 16:9 · 1:1 · 4:5 + Color Grade]:::nodeStyle

        Runner --> Style --> Res --> Scr --> Voice --> Vis --> VB
    end

    Review{Human Verification<br/>Checkpoint}:::runnerStyle
    Edit[Partial Scene Edit<br/>& Fast Re-Render]:::nodeStyle
    Upload[YouTube Publisher<br/>OAuth API / Playwright]:::outStyle

    VB --> Review
    Review -->|Request Changes| Edit --> VB
    Review -->|Approve: Private / Unlisted / Public| Upload
```

---

## 📖 How to Use the Application

### Step 1: Configure Free API Keys (One-Time Setup)
1. Open the dashboard at `http://localhost:3000` and sign in.
2. Go to **Settings & Keys → Credentials**:
   - **Gemini API Key** *(Required, free tier)* — Powers scripting, PAIR CHECK packaging, Fresh Ideas, and reference style analysis.
   - **Pexels API Key** *(Recommended, free at `pexels.com/api`)* — Instant HD real stock video clips.
   - **Pixabay API Key** *(Optional, free at `pixabay.com/api/docs`)* — Secondary stock video fallback (Wikimedia zero-key works even with no keys).
   - **YouTube OAuth** or **Local Chrome Profile** *(Settings → YouTube & Autopilot)* — Enables one-click publishing to your YouTube channel.
3. Click **Save All Settings**.

### Step 2: Configure Your Video in Production Studio
1. **Choose a Niche:** Select any preset niche (Finance, Fitness, History, Psychology, etc.), *Any Niche (Viral)*, or *Custom*.
2. **Choose Video Size:** Pick **`9:16 Shorts`**, **`16:9 YouTube`**, **`1:1 Square`**, or **`4:5 Feed`**.
3. **Pick Topic Mode:**
   - **Custom Topic:** Type any topic or click a Quick Idea (or **Fresh Ideas** to generate new ones for your niche).
   - **Auto-Viral Outlier:** Automatically finds a high-performing viral video topic in your niche.
4. *(Optional)* **Clone a Reference Video Style:** Paste a YouTube Short/Reel URL and click **Analyze URL**, or click **Upload MP4**. Review the extracted style badges (cut speed, WPM, color grade, caption placement).
5. Keep **Human Review before Publish** checked and click **Generate & Render Video**.

### Step 3: Human Verification, Scene Editing & Publishing
1. Once rendering finishes (`95%`), the video pauses at the **Human Verification Checkpoint** and plays in the Studio Monitor on the right.
2. **Want changes?** Edit the **Title**, **Voiceover Script**, or any individual scene's **search query** (or switch a scene between `Real Video` and `AI Image`), check **Regen**, and click **Apply Edits & Re-Render Video**. Only the changed scene(s) regenerate!
3. **Happy with the preview?** Choose **Private**, **Unlisted**, or **Public**, and click **Approve & Publish**.

---

## 🧩 Core Modules & API Endpoints

| Module | File | Responsibility |
| :--- | :--- | :--- |
| **Researcher** | `backend/modules/researcher.py` | Any-niche viral outlier discovery (`yt-dlp`, YouTube API v3, `pytrends`, Reddit JSON, Google News RSS) + Gemini Quick Ideas. |
| **Style Analyzer** | `backend/modules/style_analyzer.py` | Optional reference video style cloning via `yt-dlp`, FFmpeg scene detection, CPU `faster-whisper`, and Gemini Vision. |
| **Scripter** | `backend/modules/scripter.py` | Generates narration, subtitles, metadata, and per-scene `video_query` + `image_prompt` tailored to niche, aspect ratio, and style blueprint. |
| **Voicer** | `backend/modules/voicer.py` | Multi-backend TTS (Edge TTS, Chatterbox, Kokoro, ElevenLabs, Google TTS) + CPU `faster-whisper` word-level timestamp alignment. |
| **Video Gen** | `backend/modules/video_gen.py` | Fetches real HD clips from `backends/video/` (`pexels.py`, `pixabay.py`, `wikimedia_video.py`) with deduplication and single-scene regeneration. |
| **Video Builder** | `backend/modules/video_builder.py` | Direct CPU FFmpeg rendering: trims/loops/crops real clips (or Ken Burns images) to `9:16`/`16:9`/`1:1`/`4:5`, applies color grading, mixes audio, and burns karaoke `.ass` subtitles. |
| **Publisher** | `backend/modules/youtube_api.py` & `uploader.py` | Uploads to YouTube via Data API v3 OAuth or persistent Playwright Chrome profile with exact `private` / `unlisted` / `public` visibility. |

### Key REST & WebSocket Endpoints
- `POST /api/pipeline/run` — Start a video job (`topic`, `niche`, `aspect_ratio`, `language`, `require_approval`, `reference_url`, `style_blueprint`)
- `GET /api/pipeline/status` & `WS /ws/logs` — Live progress, console logs, and `pending_review` manifest
- `GET /api/pipeline/{job_id}/review` — Fetch review manifest & scene storyboard
- `POST /api/pipeline/{job_id}/edit` — Partial scene/narration/title edit & fast re-render
- `POST /api/pipeline/{job_id}/publish` — Approve & publish (`{ "visibility": "private" | "unlisted" | "public" }`)
- `DELETE /api/pipeline/{job_id}/discard` — Discard draft & clean workspace
- `GET /api/topics/presets` & `POST /api/topics/ideas` — Niche presets & dynamic Quick Ideas
- `POST /api/reference/analyze` & `POST /api/reference/upload` — Reference video style extraction

---

## 📂 Project Structure

```text
SaaS_Project/
├── backend/
│   ├── main.py                      # FastAPI server, Review/Edit/Publish APIs & WebSocket broadcaster
│   ├── config.py                    # Aspect ratio presets (9:16, 16:9, 1:1, 4:5), paths & logging
│   ├── core/
│   │   ├── config_manager.py        # Multi-tenant Supabase settings sync
│   │   ├── scheduler.py             # Autopilot recurring scheduler
│   │   └── utils.py                 # Per-user config helpers
│   ├── modules/
│   │   ├── pipeline_runner.py       # Orchestrator + pending_review checkpoint + partial scene editor
│   │   ├── researcher.py            # Any-niche Auto-Viral Outlier finder & Quick Ideas
│   │   ├── style_analyzer.py        # Reference video StyleBlueprint extractor (CPU)
│   │   ├── scripter.py              # Gemini 2.5 Flash structured scene & brand-voice scripter
│   │   ├── packager.py              # Title/Thumbnail PAIR CHECK optimizer
│   │   ├── voicer.py                # TTS dispatcher + CPU faster-whisper word alignment
│   │   ├── video_gen.py             # Real video clip dispatcher + single-scene regenerator
│   │   ├── image_gen.py             # AI image dispatcher (fallback / AI Images mode)
│   │   ├── video_builder.py         # Multi-format CPU FFmpeg composer + color grade + karaoke ASS
│   │   ├── youtube_api.py           # YouTube Data API v3 OAuth publisher & analytics
│   │   └── uploader.py              # Playwright YouTube Studio fallback publisher
│   └── backends/
│       ├── base.py                  # TTSBackend, ImageBackend, VideoBackend ABCs
│       ├── video/                   # pexels.py, pixabay.py, wikimedia_video.py
│       ├── image/                   # cloudflare_ai.py, pollinations.py, comfyui.py, free_fallback.py, ...
│       └── tts/                     # edge_tts.py, chatterbox.py, elevenlabs.py, kokoro_tts.py, google_tts.py
├── frontend/                        # Next.js 16 + React 19 Broadcast Studio Dashboard
├── supabase/migrations/             # Multi-tenant PostgreSQL schema + RLS policies
├── run_saas.bat                     # One-click Windows launcher (redirects caches to D:\)
└── guide.md                         # Deep-dive technical & interview architecture guide
```

---

## ⚙️ Installation & Local Setup

### Prerequisites
- **Python 3.10+** (CPU-only — no GPU required)
- **Node.js 18+**
- **FFmpeg** (bundled in `backend/ffmpeg/` on Windows or available on PATH)
- **Supabase Project** (free tier for Auth, Postgres, and Storage)

### Quick Start (Windows)
1. Configure `backend/.env` (`SUPABASE_URL`, `SUPABASE_SERVICE_ROLE_KEY`) and `frontend/.env.local` (`NEXT_PUBLIC_SUPABASE_URL`, `NEXT_PUBLIC_SUPABASE_ANON_KEY`).
2. Install dependencies:
   ```bash
   cd backend && pip install -r requirements.txt && playwright install chromium
   cd ../frontend && npm install
   ```
3. Launch both servers with `.\run_saas.bat` (or run `python main.py` in `backend/` and `npm run dev` in `frontend/`).
4. Open **`http://localhost:3000`**.

---

## 📚 Core Libraries & Why We Chose Them

| Library / Tool | Role in Project | Why We Used It |
| :--- | :--- | :--- |
| **FastAPI** | REST API & WebSockets | Native async support, clean Pydantic validation, real-time log streaming. |
| **Next.js 16 / React 19** | Broadcast Studio UI | Fast, responsive studio dashboard with live preview monitor and scene storyboard editor. |
| **Supabase** | Auth, Postgres & Storage | Multi-tenant RLS isolation, user settings sync, job archive, and MP4 hosting. |
| **google-genai** | Gemini 2.5 Flash | Free-tier structured JSON scripting, PAIR CHECK packaging, Fresh Ideas, and multimodal reference video analysis. |
| **`yt-dlp`** | Viral Discovery & Reference Download | 100% free, zero-API-key YouTube Shorts outlier search and reference video ingestion. |
| **`faster-whisper`** | CPU Speech Alignment | Fast `int8` CPU transcription for exact word-level karaoke timestamps and reference video WPM analysis. |
| **Pexels / Pixabay / Wikimedia** | Real Stock Video Clips | 100% free HD real video clips matched to scene queries and target aspect ratios (zero GPU needed). |
| **Edge-TTS** | Free Voiceover | Natural multilingual voices (Hindi, English, Bengali, etc.) with zero API key required. |
| **FFmpeg** | Video Rendering Engine | Direct subprocess rendering for real clips, Ken Burns fallback, color grading, and ASS karaoke captions at 10x MoviePy speed. |
| **Playwright & YouTube API v3** | Dual YouTube Publishing | Supports official OAuth API uploads and persistent Chrome Studio fallback with Private/Unlisted/Public control. |
