"""
backend/main.py — Ghost Creator SaaS API v2.5
"""
import asyncio
import os
import sys
import uuid
from pathlib import Path
from typing import List, Optional

# Path Setup
BASE_DIR = Path(__file__).resolve().parent
SITE_PACKAGES = BASE_DIR / "site-packages"
sys.path.append(str(BASE_DIR))
sys.path.append(str(SITE_PACKAGES))

from contextlib import asynccontextmanager
from fastapi import FastAPI, WebSocket, WebSocketDisconnect, BackgroundTasks, HTTPException, Depends, Security, Header, Query, UploadFile, File
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import RedirectResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel
from supabase import create_client, Client

from config import ASPECT_RATIOS, TEMP_DIR, get_logger, OUTPUT_DIR
from core.config_manager import config
from core.scheduler import autopilot_scheduler
from modules.packager import generate_packaging
from modules.pipeline_runner import PipelineRunner
from modules.researcher import NICHE_PRESETS, generate_quick_ideas
from modules.style_analyzer import analyze_reference_video
from modules.youtube_api import (
    build_auth_url,
    exchange_code_for_tokens,
    fetch_video_analytics,
    fetch_video_comments,
    is_youtube_oauth_connected,
    reply_to_comment,
    upload_video_via_api,
)

async def _scheduled_trigger(user_id: str):
    state = get_user_state(user_id)
    if state["running"]:
        log.warning(f"Scheduled run skipped for {user_id}: pipeline already running.")
        return
    runner = get_user_runner(user_id)
    user_config = config.load_user_config(user_id)
    sched = autopilot_scheduler.get_schedule(user_id)
    user_config.setdefault("pipeline", {})["auto_publish"] = sched.get("auto_publish", False)
    job_id = str(uuid.uuid4())
    state["running"] = True
    state["progress"] = 0
    state["logs"] = ["[INFO] Autopilot scheduled run started..."]
    state["current_video_url"] = None
    state["abort"] = False
    state["job_id"] = job_id
    await runner.run(
        user_id=user_id,
        topic=None,
        lang=user_config.get("pipeline", {}).get("language", "hi"),
        mode="full",
        user_config=user_config,
        job_id=job_id,
    )

@asynccontextmanager
async def lifespan(app: FastAPI):
    # Startup logic
    asyncio.create_task(manager.broadcast_logs())
    autopilot_scheduler.start(_scheduled_trigger)
    yield
    # Shutdown logic
    autopilot_scheduler.stop()

app = FastAPI(title="Ghost Creator AI SaaS API", lifespan=lifespan)
log = get_logger("api")

# Supabase Auth Setup
SUPABASE_URL = os.getenv("SUPABASE_URL")
SUPABASE_KEY = os.getenv("SUPABASE_SERVICE_ROLE_KEY")
supabase: Client = create_client(SUPABASE_URL, SUPABASE_KEY) if SUPABASE_URL and SUPABASE_KEY else None

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_methods=["*"],
    allow_headers=["*"],
)

app.mount("/outputs", StaticFiles(directory=str(OUTPUT_DIR)), name="outputs")

# --- Auth Dependency ---
async def get_current_user(authorization: str = Header(None)):
    if not authorization or not authorization.startswith("Bearer "):
        raise HTTPException(status_code=401, detail="Unauthorized")
    
    token = authorization.split(" ")[1]
    if not supabase:
        # Fallback for local dev if Supabase is not configured
        return {"id": "local-dev-user", "email": "local@example.com"}

    try:
        user_resp = supabase.auth.get_user(token)
        if not user_resp or not user_resp.user:
            raise HTTPException(status_code=401, detail="Invalid token")
        return user_resp.user
    except Exception as e:
        log.error(f"Auth error: {e}")
        # Allow local dev even if key is provided but invalid (only if SUPABASE_URL is missing)
        if not SUPABASE_URL:
            return {"id": "local-dev-user", "email": "local@example.com"}
        raise HTTPException(status_code=401, detail="Authentication failed")

# --- WebSocket Manager (Per-User isolation needed) ---
class ConnectionManager:
    def __init__(self):
        self.active_connections: dict[str, List[WebSocket]] = {} # user_id -> list of websockets

    async def connect(self, websocket: WebSocket, user_id: str):
        await websocket.accept()
        if user_id not in self.active_connections:
            self.active_connections[user_id] = []
        self.active_connections[user_id].append(websocket)
        log.info(f"WebSocket connected for user: {user_id}")

    def disconnect(self, websocket: WebSocket, user_id: str):
        if user_id in self.active_connections:
            if websocket in self.active_connections[user_id]:
                self.active_connections[user_id].remove(websocket)
            if not self.active_connections[user_id]:
                self.active_connections.pop(user_id, None)
        log.info(f"WebSocket disconnected for user: {user_id}")

    async def broadcast_logs(self):
        """Continuously poll all user runners and push logs to their WebSockets."""
        log.info("Log Broadcaster started.")
        while True:
            try:
                # Iterate over a copy of user_runners to avoid concurrency issues
                for user_id, runner in list(user_runners.items()):
                    if not runner.queue:
                        continue
                    
                    # Pull all available logs from this user's queue
                    while not runner.queue.empty():
                        msg = await runner.queue.get()
                        
                        # Send to all active connections for this user
                        if user_id in self.active_connections:
                            dead_links = []
                            for ws in self.active_connections[user_id]:
                                try:
                                    await ws.send_text(msg)
                                except Exception:
                                    dead_links.append(ws)
                            
                            # Clean up broken connections
                            for ws in dead_links:
                                self.disconnect(ws, user_id)
                
                await asyncio.sleep(0.1)  # High frequency polling
            except Exception as e:
                log.error(f"Error in broadcast_logs: {e}")
                await asyncio.sleep(1)

manager = ConnectionManager()

# --- State (Per-User isolation needed) ---
# For a production SaaS, this state should be in Redis or Postgres
user_runners: dict[str, PipelineRunner] = {}
user_states: dict[str, dict] = {}

def get_user_state(user_id: str):
    if user_id not in user_states:
        user_states[user_id] = {
            "running": False,
            "progress": 0,
            "logs": [],
            "current_video_url": None,
            "abort": False,
            "job_id": None,
            "pending_review": False,
            "review_manifest": None,
        }
    return user_states[user_id]

def get_user_runner(user_id: str):
    if user_id not in user_runners:
        log_queue = asyncio.Queue()
        user_runners[user_id] = PipelineRunner(get_user_state(user_id), log_queue)
    return user_runners[user_id]

# --- Models ---
class RunRequest(BaseModel):
    topic: Optional[str] = None
    language: str = "hi"
    mode: str = "full"
    niche: Optional[str] = None
    aspect_ratio: Optional[str] = None
    require_approval: bool = True
    reference_url: Optional[str] = None
    style_blueprint: Optional[dict] = None

class ReferenceAnalyzeRequest(BaseModel):
    url: str

class SceneEditItem(BaseModel):
    scene_id: int
    video_query: Optional[str] = None
    image_prompt: Optional[str] = None
    narration_segment: Optional[str] = None
    regenerate_media: bool = True
    visual_mode: Optional[str] = None

class ReviewEditRequest(BaseModel):
    title: Optional[str] = None
    description: Optional[str] = None
    tags: Optional[List[str]] = None
    voiceover_text: Optional[str] = None
    english_subtitle_text: Optional[str] = None
    scene_edits: List[SceneEditItem] = []

class PublishReviewRequest(BaseModel):
    visibility: str = "unlisted"  # private | unlisted | public

class TopicIdeasRequest(BaseModel):
    niche: str = "Any"
    count: int = 4

# --- Endpoints ---

@app.get("/api/health")
async def health():
    return {"status": "online", "mode": "saas-multi-tenant"}

@app.get("/api/settings")
async def get_settings(user: dict = Depends(get_current_user)):
    user_id = user["id"] if isinstance(user, dict) else user.id
    user_config = config.load_user_config(user_id)
    return user_config

@app.post("/api/settings")
async def update_settings(data: dict, user: dict = Depends(get_current_user)):
    user_id = user["id"] if isinstance(user, dict) else user.id
    success = config.save_user_config(user_id, data)
    if not success:
        raise HTTPException(status_code=500, detail="Failed to save settings")
    return {"status": "saved"}

class SetupProfileRequest(BaseModel):
    name: str

@app.post("/api/settings/setup_profile")
async def setup_profile(req: SetupProfileRequest, user: dict = Depends(get_current_user)):
    user_id = user["id"] if isinstance(user, dict) else user.id
    
    # We run the setup script as a detached process because it opens a GUI window
    # on the user's desktop (since we are on Windows/Local).
    import subprocess
    try:
        root_dir = BASE_DIR.parent.parent
        script_path = str(root_dir / "setup_chrome_profile.py")
        
        # Priority: Root VENV (has all deps) -> Current VENV
        root_python = root_dir / "venv" / "Scripts" / "python.exe"
        python_exe = str(root_python) if root_python.exists() else sys.executable
        
        log.info(f"Launching setup script: {python_exe} {script_path} --name {req.name} --user-id {user_id} (CWD: {root_dir})")
        
        subprocess.Popen([python_exe, script_path, "--name", req.name, "--user-id", user_id], 
                        cwd=str(root_dir),
                        creationflags=subprocess.CREATE_NEW_CONSOLE if os.name == 'nt' else 0)
        return {"status": "setup_triggered", "msg": "A new window has opened on the server to guide you through login."}
    except Exception as e:
        log.error(f"Failed to launch setup script: {e}")
        raise HTTPException(status_code=500, detail=str(e))

@app.delete("/api/settings/profile/{index}")
async def remove_profile(index: int, user: dict = Depends(get_current_user)):
    user_id = user["id"] if isinstance(user, dict) else user.id
    user_config = config.load_user_config(user_id)
    
    profiles = user_config.get("pipeline", {}).get("chrome_profiles", [])
    if 0 <= index < len(profiles):
        profiles.pop(index)
        user_config["pipeline"]["chrome_profiles"] = profiles
        # Reset active index if needed
        if user_config["pipeline"]["active_profile_index"] >= len(profiles):
            user_config["pipeline"]["active_profile_index"] = max(0, len(profiles) - 1)
        
        config.save_user_config(user_id, user_config)
        return {"status": "removed"}
    
    raise HTTPException(status_code=404, detail="Profile not found")

@app.get("/api/settings/profiles/scan")
async def scan_profiles(user: dict = Depends(get_current_user)):
    r"""Scan D:\ChromeProfiles for existing GhostCreator profiles."""
    profiles_dir = Path(r"D:\ChromeProfiles")
    found = []
    if profiles_dir.exists():
        for item in profiles_dir.iterdir():
            if item.is_dir() and item.name.startswith("GhostCreator_"):
                display_name = item.name.replace("GhostCreator_", "").replace("_", " ")
                found.append({
                    "name": display_name,
                    "path": str(item).replace("\\", "/"),
                    "profile_name": "Default"
                })
    return found

@app.post("/api/pipeline/run")
async def run_pipeline(req: RunRequest, background_tasks: BackgroundTasks, user: dict = Depends(get_current_user)):
    user_id = user["id"] if isinstance(user, dict) else user.id
    state = get_user_state(user_id)
    runner = get_user_runner(user_id)

    if state["running"]:
        raise HTTPException(status_code=400, detail="Neural Processor Busy — wait for current run to finish.")

    job_id = str(uuid.uuid4())
    state["running"] = True
    state["progress"] = 0
    state["logs"] = []
    state["current_video_url"] = None
    state["abort"] = False
    state["job_id"] = job_id
    state["pending_review"] = False
    state["review_manifest"] = None

    # Load user-specific settings for the run
    user_config = config.load_user_config(user_id)

    background_tasks.add_task(
        runner.run,
        user_id=user_id,
        topic=req.topic,
        lang=req.language,
        mode=req.mode,
        user_config=user_config,
        job_id=job_id,
        niche=req.niche,
        aspect_ratio=req.aspect_ratio,
        require_approval=req.require_approval,
        reference_url=req.reference_url,
        style_blueprint=req.style_blueprint,
    )
    return {"status": "started", "job_id": job_id}

@app.post("/api/reference/analyze")
async def analyze_reference_url(req: ReferenceAnalyzeRequest, user: dict = Depends(get_current_user)):
    """Extract a free CPU StyleBlueprint from any reference video URL via yt-dlp + Whisper + Gemini."""
    user_id = user["id"] if isinstance(user, dict) else user.id
    user_config = config.load_user_config(user_id)
    try:
        blueprint = await analyze_reference_video(url=req.url.strip(), user_config=user_config)
        return {"status": "analyzed", "style_blueprint": blueprint}
    except Exception as e:
        log.error(f"Reference URL analysis failed: {e}")
        raise HTTPException(status_code=500, detail=str(e))

@app.post("/api/reference/upload")
async def analyze_reference_upload(file: UploadFile = File(...), user: dict = Depends(get_current_user)):
    """Extract a free CPU StyleBlueprint from an uploaded reference MP4/MOV/WebM."""
    user_id = user["id"] if isinstance(user, dict) else user.id
    user_config = config.load_user_config(user_id)
    suffix = Path(file.filename or "reference.mp4").suffix or ".mp4"
    tmp_path = TEMP_DIR / f"ref_{uuid.uuid4()}{suffix}"
    try:
        content = await file.read()
        tmp_path.write_bytes(content)
        blueprint = await analyze_reference_video(file_path=tmp_path, user_config=user_config)
        return {"status": "analyzed", "style_blueprint": blueprint}
    except Exception as e:
        log.error(f"Reference upload analysis failed: {e}")
        raise HTTPException(status_code=500, detail=str(e))
    finally:
        tmp_path.unlink(missing_ok=True)

@app.get("/api/pipeline/{job_id}/review")
async def get_review_manifest(job_id: str, user: dict = Depends(get_current_user)):
    """Return the pending_review project manifest and scene storyboard."""
    user_id = user["id"] if isinstance(user, dict) else user.id
    runner = get_user_runner(user_id)
    manifest = runner.load_manifest(user_id, job_id)
    if not manifest:
        raise HTTPException(status_code=404, detail="Review manifest not found.")
    return manifest

@app.post("/api/pipeline/{job_id}/edit")
async def edit_review_job(job_id: str, req: ReviewEditRequest, user: dict = Depends(get_current_user)):
    """Apply scene-level / narration / metadata edits and re-render only affected parts."""
    user_id = user["id"] if isinstance(user, dict) else user.id
    state = get_user_state(user_id)
    if state["running"]:
        raise HTTPException(status_code=400, detail="Pipeline is currently busy.")
    runner = get_user_runner(user_id)
    user_config = config.load_user_config(user_id)
    try:
        updated = await runner.edit_and_rerender(
            user_id=user_id,
            job_id=job_id,
            edits=req.model_dump(exclude_none=True),
            user_config=user_config,
        )
        return {"status": "rerendered", "manifest": updated}
    except FileNotFoundError as e:
        raise HTTPException(status_code=404, detail=str(e))
    except Exception as e:
        log.error(f"Edit & re-render failed: {e}")
        raise HTTPException(status_code=500, detail=str(e))

@app.post("/api/pipeline/{job_id}/publish")
async def publish_reviewed(job_id: str, req: PublishReviewRequest, user: dict = Depends(get_current_user)):
    """Approve and publish a reviewed video to YouTube with chosen visibility."""
    user_id = user["id"] if isinstance(user, dict) else user.id
    state = get_user_state(user_id)
    if state["running"]:
        raise HTTPException(status_code=400, detail="Pipeline is currently busy.")
    runner = get_user_runner(user_id)
    user_config = config.load_user_config(user_id)
    try:
        res = await runner.publish_reviewed_job(
            user_id=user_id,
            job_id=job_id,
            visibility=req.visibility,
            user_config=user_config,
        )
        return res
    except FileNotFoundError as e:
        raise HTTPException(status_code=404, detail=str(e))
    except Exception as e:
        log.error(f"Publish reviewed job failed: {e}")
        raise HTTPException(status_code=500, detail=str(e))

@app.delete("/api/pipeline/{job_id}/discard")
async def discard_reviewed(job_id: str, user: dict = Depends(get_current_user)):
    """Discard a pending_review draft and free its workspace."""
    user_id = user["id"] if isinstance(user, dict) else user.id
    runner = get_user_runner(user_id)
    return runner.discard_reviewed_job(user_id, job_id)

@app.get("/api/topics/presets")
async def get_topic_presets():
    """Return available cross-niche presets and supported video aspect ratios."""
    return {
        "niches": {k: {"ideas": v["ideas"]} for k, v in NICHE_PRESETS.items()},
        "aspect_ratios": ASPECT_RATIOS,
    }

@app.post("/api/topics/ideas")
async def get_topic_ideas(req: TopicIdeasRequest, user: dict = Depends(get_current_user)):
    """Generate fresh viral topic ideas for any niche (free Gemini + preset fallback)."""
    user_id = user["id"] if isinstance(user, dict) else user.id
    user_config = config.load_user_config(user_id)
    ideas = await generate_quick_ideas(niche=req.niche, user_config=user_config, count=req.count)
    return {"niche": req.niche, "ideas": ideas}

@app.get("/api/jobs")
async def list_jobs(user: dict = Depends(get_current_user)):
    """Return the authenticated user's recent video_jobs history."""
    user_id = user["id"] if isinstance(user, dict) else user.id
    if not supabase:
        return []
    try:
        res = (
            supabase.table("video_jobs")
            .select("*")
            .eq("user_id", user_id)
            .order("created_at", desc=True)
            .limit(30)
            .execute()
        )
        return res.data or []
    except Exception as e:
        log.error(f"Failed to list jobs: {e}")
        return []

class PackagingPreviewRequest(BaseModel):
    topic: str
    title: Optional[str] = None

@app.post("/api/packaging/preview")
async def preview_packaging(req: PackagingPreviewRequest, user: dict = Depends(get_current_user)):
    """Run Title & Thumbnail PAIR CHECK preview on demand."""
    user_id = user["id"] if isinstance(user, dict) else user.id
    user_config = config.load_user_config(user_id)
    return await generate_packaging(
        topic=req.topic,
        base_title=req.title or req.topic,
        voiceover_text=req.topic,
        user_config=user_config,
    )

@app.get("/api/schedule")
async def get_schedule(user: dict = Depends(get_current_user)):
    user_id = user["id"] if isinstance(user, dict) else user.id
    return autopilot_scheduler.get_schedule(user_id)

@app.post("/api/schedule")
async def update_schedule(data: dict, user: dict = Depends(get_current_user)):
    user_id = user["id"] if isinstance(user, dict) else user.id
    saved = autopilot_scheduler.save_schedule(user_id, data)
    return {"status": "saved", "schedule": saved}

# --- YouTube Data API v3 OAuth, Publish & Analytics ---
_oauth_states: dict[str, str] = {}  # state_token -> user_id

@app.get("/api/youtube/status")
async def youtube_status(user: dict = Depends(get_current_user)):
    user_id = user["id"] if isinstance(user, dict) else user.id
    user_config = config.load_user_config(user_id)
    oauth = user_config.get("youtube_oauth", {}) or {}
    return {
        "connected": is_youtube_oauth_connected(user_config),
        "channel_id": oauth.get("channel_id", ""),
        "channel_title": oauth.get("channel_title", ""),
    }

@app.get("/api/youtube/auth")
async def youtube_auth(user: dict = Depends(get_current_user)):
    user_id = user["id"] if isinstance(user, dict) else user.id
    user_config = config.load_user_config(user_id)
    state_token = str(uuid.uuid4())
    _oauth_states[state_token] = user_id
    redirect_uri = os.getenv("YOUTUBE_REDIRECT_URI", "http://localhost:8000/api/youtube/callback")
    try:
        auth_url = build_auth_url(state=state_token, redirect_uri=redirect_uri, user_config=user_config)
        return {"auth_url": auth_url}
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e))

@app.get("/api/youtube/callback")
async def youtube_callback(code: str = Query(...), state: str = Query(...)):
    user_id = _oauth_states.pop(state, None)
    if not user_id:
        raise HTTPException(status_code=400, detail="Invalid or expired OAuth state.")
    user_config = config.load_user_config(user_id)
    redirect_uri = os.getenv("YOUTUBE_REDIRECT_URI", "http://localhost:8000/api/youtube/callback")
    tokens = await exchange_code_for_tokens(code=code, redirect_uri=redirect_uri, user_config=user_config)
    user_config["youtube_oauth"] = tokens
    config.save_user_config(user_id, user_config)
    frontend_url = os.getenv("FRONTEND_URL", "http://localhost:3000")
    return RedirectResponse(url=f"{frontend_url}?youtube=connected")

@app.post("/api/youtube/disconnect")
async def youtube_disconnect(user: dict = Depends(get_current_user)):
    user_id = user["id"] if isinstance(user, dict) else user.id
    user_config = config.load_user_config(user_id)
    user_config["youtube_oauth"] = {}
    config.save_user_config(user_id, user_config)
    return {"status": "disconnected"}

@app.post("/api/jobs/{job_id}/publish")
async def publish_job_from_queue(job_id: str, user: dict = Depends(get_current_user)):
    """One-click publish a completed Review Queue video_job to YouTube via Data API v3."""
    user_id = user["id"] if isinstance(user, dict) else user.id
    if not supabase:
        raise HTTPException(status_code=400, detail="Supabase is required for Review Queue publishing.")
    user_config = config.load_user_config(user_id)
    if not is_youtube_oauth_connected(user_config):
        raise HTTPException(status_code=400, detail="Connect YouTube OAuth in Settings first.")

    res = supabase.table("video_jobs").select("*").eq("id", job_id).eq("user_id", user_id).single().execute()
    job = res.data
    if not job or not job.get("video_url"):
        raise HTTPException(status_code=404, detail="Job or rendered video not found.")

    import tempfile, requests as req_lib
    with tempfile.TemporaryDirectory() as tmp:
        tmp_mp4 = Path(tmp) / "short.mp4"
        dl = await asyncio.to_thread(lambda: req_lib.get(job["video_url"], timeout=120))
        dl.raise_for_status()
        tmp_mp4.write_bytes(dl.content)
        yt_res = await upload_video_via_api(tmp_mp4, job.get("metadata") or {"title": job["topic"]}, user_config=user_config)

    meta = dict(job.get("metadata") or {})
    meta["youtube_video_id"] = yt_res.get("video_id", "")
    meta["youtube_url"] = yt_res.get("url", "")
    supabase.table("video_jobs").update({"metadata": meta}).eq("id", job_id).execute()
    return {"status": "published", **yt_res}

@app.get("/api/analytics/sync")
async def sync_analytics(user: dict = Depends(get_current_user)):
    """Pull live views, likes, and comments for all uploaded YouTube Shorts."""
    user_id = user["id"] if isinstance(user, dict) else user.id
    if not supabase:
        return {"synced": 0, "analytics": {}}
    user_config = config.load_user_config(user_id)
    res = supabase.table("video_jobs").select("id, metadata").eq("user_id", user_id).order("created_at", desc=True).limit(30).execute()
    jobs = res.data or []
    vid_to_job = {
        j["metadata"]["youtube_video_id"]: j["id"]
        for j in jobs
        if isinstance(j.get("metadata"), dict) and j["metadata"].get("youtube_video_id")
    }
    if not vid_to_job:
        return {"synced": 0, "analytics": {}}

    stats_map = await fetch_video_analytics(list(vid_to_job.keys()), user_config=user_config)
    for vid_id, stats in stats_map.items():
        jid = vid_to_job.get(vid_id)
        if jid:
            try:
                supabase.table("video_jobs").update({"analytics": stats}).eq("id", jid).execute()
            except Exception:
                pass
    return {"synced": len(stats_map), "analytics": stats_map}

@app.get("/api/comments/{video_id}")
async def get_comments(video_id: str, user: dict = Depends(get_current_user)):
    user_id = user["id"] if isinstance(user, dict) else user.id
    user_config = config.load_user_config(user_id)
    return await fetch_video_comments(video_id, user_config=user_config)

class CommentReplyRequest(BaseModel):
    parent_id: str
    text: str

@app.post("/api/comments/reply")
async def post_comment_reply(req: CommentReplyRequest, user: dict = Depends(get_current_user)):
    user_id = user["id"] if isinstance(user, dict) else user.id
    user_config = config.load_user_config(user_id)
    return await reply_to_comment(req.parent_id, req.text, user_config=user_config)

@app.post("/api/pipeline/reset")
async def reset_pipeline(user: dict = Depends(get_current_user)):
    """Force-reset the pipeline state (use if a run got stuck)."""
    user_id = user["id"] if isinstance(user, dict) else user.id
    state = get_user_state(user_id)
    state["running"] = False
    state["progress"] = 0
    state["logs"] = ["[INFO] Pipeline state reset manually."]
    state["abort"] = False
    return {"status": "reset"}

@app.post("/api/pipeline/abort")
async def abort_pipeline(user: dict = Depends(get_current_user)):
    """Signal the background runner to abort gracefully."""
    user_id = user["id"] if isinstance(user, dict) else user.id
    state = get_user_state(user_id)
    if state["running"]:
        state["abort"] = True
        state["logs"].append("[INFO] Abort signal sent. Pipeline will halt safely...")
    return {"status": "aborting"}

@app.get("/api/pipeline/status")
async def get_status(user: dict = Depends(get_current_user)):
    user_id = user["id"] if isinstance(user, dict) else user.id
    state = get_user_state(user_id)
    return {
        "running": state["running"],
        "progress": state["progress"],
        "logs": state["logs"][-40:],
        "video_url": state["current_video_url"],
        "packaging": state.get("packaging"),
        "hook_analysis": state.get("hook_analysis"),
        "job_id": state.get("job_id"),
        "pending_review": bool(state.get("pending_review", False)),
        "review_manifest": state.get("review_manifest"),
    }


# ── Pro Creator Quality-Control Tools (youtube-agent-skill engines) ──────────

class HookScoreRequest(BaseModel):
    hooks: list[str]

class TitleLintRequest(BaseModel):
    title: str
    thumbnail_text: Optional[str] = ""

class TranscriptRequest(BaseModel):
    transcript: str
    floor: Optional[float] = 0.45
    target_chapters: Optional[int] = 7

class RetentionRequest(BaseModel):
    csv_text: str
    transcript: Optional[str] = None
    duration_seconds: Optional[float] = None


@app.post("/api/tools/score-hook")
async def api_score_hook(req: HookScoreRequest, user: dict = Depends(get_current_user)):
    from modules.hook_scorer import rank_hooks
    ranked = rank_hooks(req.hooks)
    return {"winner": ranked[0] if ranked else None, "ranked": ranked}


@app.post("/api/tools/lint-title")
async def api_lint_title(req: TitleLintRequest, user: dict = Depends(get_current_user)):
    from modules.packager import run_pair_check
    return run_pair_check(req.title, req.thumbnail_text or "")


@app.post("/api/tools/transcript-edl")
async def api_transcript_edl(req: TranscriptRequest, user: dict = Depends(get_current_user)):
    from modules.transcript_tools import analyze_deadair, find_short_candidates, generate_chapters, parse_transcript
    cues = parse_transcript(req.transcript)
    if not cues:
        raise HTTPException(status_code=400, detail="Could not parse any transcript cues (use SRT, VTT, or Whisper JSON).")
    return {
        "edl": analyze_deadair(cues, floor=req.floor or 0.45),
        "chapters": generate_chapters(cues, target=req.target_chapters or 7),
        "shorts_candidates": find_short_candidates(cues),
    }


@app.post("/api/tools/retention")
async def api_retention_analyze(req: RetentionRequest, user: dict = Depends(get_current_user)):
    from modules.retention_analyzer import analyze_retention
    try:
        return analyze_retention(
            csv_text=req.csv_text,
            transcript_text=req.transcript,
            duration_seconds=req.duration_seconds,
        )
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))

@app.websocket("/ws/logs")
async def websocket_endpoint(
    websocket: WebSocket,
    token: Optional[str] = Query(None),
    authorization: Optional[str] = Header(None),
):
    raw_token = token or (authorization.split(" ")[1] if authorization and authorization.startswith("Bearer ") else None)
    if not supabase:
        user_id = "local-dev-user"
    else:
        try:
            if not raw_token:
                await websocket.close(code=1008)
                return
            user_resp = supabase.auth.get_user(raw_token)
            user_id = user_resp.user.id
        except Exception:
            await websocket.close(code=1008)
            return

    await manager.connect(websocket, user_id)
    try:
        while True:
            await websocket.receive_text()
    except WebSocketDisconnect:
        manager.disconnect(websocket, user_id)

if __name__ == "__main__":
    import uvicorn
    # access_log=False prevents the terminal from being flooded with status pooling requests from the UI
    uvicorn.run(app, host="127.0.0.1", port=8000, access_log=False)
