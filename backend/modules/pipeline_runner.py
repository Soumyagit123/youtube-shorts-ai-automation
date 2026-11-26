"""
modules/pipeline_runner.py — Ghost Creator SaaS Orchestrator v3.0
==================================================================
Orchestrates the full closed-loop pipeline:
  1. Outlier Virality Research (deduplicated against past video_jobs)
  2. Brand-Voice Script Generation (Gemini 2.5 Flash + channel_voice)
  3. Title & Thumbnail Packaging + PAIR CHECK
  4. Multi-Tenant Voiceover Synthesis (+ WordBoundary capture)
  5. Multi-Tenant 9:16 Image Generation
  6. FFmpeg Studio Render (Ken Burns + EDL Silence Trim + Karaoke Captions)
  7. Supabase Storage Upload + Job History Persistence
  8. Optional Auto-Publish (YouTube Studio Playwright / Review Queue)
"""

import asyncio
import logging
import shutil
import uuid
from pathlib import Path

from config import get_logger
from core.config_manager import config
from core.utils import get_user_conf
from modules.image_gen import generate_images
from modules.packager import generate_packaging
from modules.researcher import find_viral_topic
from modules.scripter import generate_script
from modules.uploader import upload_to_youtube
from modules.video_builder import build_video
from modules.voicer import ensure_chatterbox_running, generate_voiceover
from modules.youtube_api import is_youtube_oauth_connected, upload_video_via_api


class StateLogHandler(logging.Handler):
    def __init__(self, state_logs_list, loop=None, queue=None):
        super().__init__()
        self.state_logs_list = state_logs_list
        self.loop = loop
        self.queue = queue

    def emit(self, record):
        try:
            msg = self.format(record)
            clean_msg = msg.replace("[INFO] ", "")
            full_msg = f"[INFO] {clean_msg}"
            self.state_logs_list.append(full_msg)
            if self.loop and self.queue:
                try:
                    self.loop.call_soon_threadsafe(self.queue.put_nowait, full_msg)
                except Exception:
                    pass
        except Exception:
            self.handleError(record)


log = get_logger("runner")


class PipelineRunner:
    def __init__(self, state: dict, log_queue=None):
        self.state = state
        self.log_queue = log_queue
        try:
            self.loop = asyncio.get_event_loop()
        except RuntimeError:
            self.loop = asyncio.new_event_loop()
            asyncio.set_event_loop(self.loop)

    @property
    def queue(self):
        return self.log_queue

    def _log(self, msg: str, progress: int | None = None):
        full_msg = f"[INFO] {msg}"
        log.info(full_msg)
        self.state["logs"].append(full_msg)
        if progress is not None:
            self.state["progress"] = progress
        if self.log_queue and self.loop:
            try:
                self.loop.call_soon_threadsafe(self.log_queue.put_nowait, full_msg)
            except Exception:
                pass

    def _check_abort(self):
        if self.state.get("abort"):
            self._log("Pipeline aborted by user. Halting execution.", 0)
            raise Exception("PipelineAborted")

    def _get_past_topics(self, user_id: str) -> list[str]:
        if not config.supabase:
            return []
        try:
            res = (
                config.supabase.table("video_jobs")
                .select("topic")
                .eq("user_id", user_id)
                .order("created_at", desc=True)
                .limit(25)
                .execute()
            )
            return [row["topic"] for row in (res.data or []) if row.get("topic")]
        except Exception:
            return []

    def _update_job(self, job_id: str, payload: dict) -> None:
        if not config.supabase:
            return
        try:
            config.supabase.table("video_jobs").update(payload).eq("id", job_id).execute()
        except Exception:
            # Fallback if optional columns (packaging) haven't been migrated yet
            safe_payload = {k: v for k, v in payload.items() if k in ("status", "topic", "video_url", "metadata", "error_message")}
            try:
                config.supabase.table("video_jobs").update(safe_payload).eq("id", job_id).execute()
            except Exception as e:
                log.warning(f"Failed to update job record: {e}")

    async def run(
        self,
        user_id: str,
        topic: str | None = None,
        lang: str = "hi",
        mode: str = "full",
        user_config: dict | None = None,
        job_id: str | None = None,
    ):
        job_id = job_id or str(uuid.uuid4())
        workspace_dir = Path("workspaces") / f"{user_id}_{job_id}"
        workspace_dir.mkdir(parents=True, exist_ok=True)
        handler = StateLogHandler(self.state["logs"], self.loop, self.log_queue)
        handler.setFormatter(logging.Formatter("%(message)s"))
        # Exclude "runner" because _log() already appends to state["logs"] & log_queue
        target_loggers = ["researcher", "scripter", "packager", "voicer", "image_gen", "video_builder", "uploader", "youtube_api"]

        try:
            for name in target_loggers:
                logging.getLogger(name).addHandler(handler)

            self._log(f"Initializing Neural Pipeline [Mode: {mode.upper()}] [Job: {job_id}]", 5)

            if config.supabase:
                try:
                    config.supabase.table("video_jobs").insert({
                        "id": job_id,
                        "user_id": user_id,
                        "status": "running",
                        "topic": topic or "Brainstorming...",
                    }).execute()
                except Exception as e:
                    log.warning(f"Failed to insert job record: {e}")

            if mode != "full":
                self._log(f"ERROR: Legacy mode '{mode}' is not supported in the SaaS environment.", 0)
                self._update_job(job_id, {"status": "failed", "error_message": f"Unsupported mode: {mode}"})
                return

            # ── 1. Outlier Virality Research ──────────────────────────────
            research_brief = None
            if not topic:
                self._log("Running Outlier Virality Research...", 10)
                past_topics = self._get_past_topics(user_id)
                research_brief = await find_viral_topic(user_config=user_config, past_topics=past_topics)
                topic = research_brief["topic"]
                self._log(
                    f"Selected Topic [{research_brief['source']} | {research_brief['outlier_score']}x]: {topic}",
                    18,
                )
            else:
                self._log(f"Using manual topic: {topic}", 18)

            self._update_job(job_id, {"topic": topic, "status": "scripting"})
            self._check_abort()

            # ── 2. Brand-Voice Script Generation ──────────────────────────
            self._log("Generating brand-voice script via Gemini...", 28)
            script = await generate_script(
                topic,
                lang=lang,
                user_config=user_config,
                research_brief=research_brief,
            )

            # ── 3. Title & Thumbnail Packaging + PAIR CHECK ───────────────
            self._check_abort()
            self._log("Running Title & Thumbnail PAIR CHECK...", 35)
            packaging = await generate_packaging(
                topic=topic,
                base_title=script["metadata"]["title"],
                voiceover_text=script["voiceover_text"],
                user_config=user_config,
            )
            selected_pkg = packaging.get("selected", {})
            if selected_pkg.get("title"):
                script["metadata"]["title"] = selected_pkg["title"]
            self.state["packaging"] = packaging

            # ── 4. Voiceover Synthesis ────────────────────────────────────
            tts_backend = get_user_conf("tts.backend", user_config, "edge_tts")
            if tts_backend == "chatterbox":
                if not (await ensure_chatterbox_running(user_config=user_config)):
                    self._log("ERROR: Chatterbox not responding. Check settings or switch TTS backend.", 0)
                    self._update_job(job_id, {"status": "failed", "error_message": "Chatterbox not responding"})
                    return

            self._check_abort()
            self._update_job(job_id, {"status": "voicing"})
            self._log("Synthesizing voiceover...", 45)
            audio_path = await generate_voiceover(
                script["voiceover_text"],
                workspace_dir=workspace_dir,
                user_config=user_config,
            )

            # ── 5. Visuals Generation ─────────────────────────────────────
            self._check_abort()
            self._update_job(job_id, {"status": "imaging"})
            self._log(f"Generating {len(script['image_prompts'])} vertical 9:16 scenes...", 65)
            image_paths = await generate_images(
                script["image_prompts"],
                workspace_dir=workspace_dir,
                user_config=user_config,
            )

            # ── 6. FFmpeg Video Build (EDL + Karaoke Captions) ────────────
            self._check_abort()
            self._update_job(job_id, {"status": "building"})
            self._log("Rendering video with synced karaoke captions...", 82)
            video_path = await build_video(
                image_paths=image_paths,
                audio_path=audio_path,
                voiceover_text=script["voiceover_text"],
                english_subtitle_text=script.get("english_subtitle_text", ""),
                title=script["metadata"]["title"],
                workspace_dir=workspace_dir,
                user_config=user_config,
            )

            # ── 7. Cloud Storage Upload ───────────────────────────────────
            self._check_abort()
            self._log("Uploading rendered Short to cloud storage...", 92)
            public_url = None

            if config.supabase:
                try:
                    storage_path = f"{user_id}/{job_id}/final_short.mp4"
                    with open(video_path, "rb") as f:
                        config.supabase.storage.from_("youtube-automation").upload(
                            storage_path,
                            f,
                            file_options={"content-type": "video/mp4"},
                        )
                    public_url = config.supabase.storage.from_("youtube-automation").get_public_url(storage_path)
                    self.state["current_video_url"] = public_url
                except Exception as e:
                    log.error(f"Storage upload failed: {e}")
                    self.state["current_video_url"] = None
            else:
                self._log("Supabase not configured, skipping cloud upload.", 94)

            job_meta = {
                **script.get("metadata", {}),
                "hook_blueprint": script.get("hook_blueprint", ""),
                "research_brief": research_brief or {"topic": topic, "source": "manual"},
                "packaging": packaging,
            }

            # ── 8. Auto-Publish (YouTube API v3 OAuth -> Playwright Fallback) ─
            auto_publish = bool(get_user_conf("pipeline.auto_publish", user_config, True))
            if auto_publish:
                self._update_job(job_id, {"status": "uploading", "video_url": public_url, "metadata": job_meta, "packaging": packaging})
                self._log("Initiating YouTube Auto-Upload...", 96)
                try:
                    if is_youtube_oauth_connected(user_config):
                        yt_res = await upload_video_via_api(video_path, script["metadata"], user_config=user_config)
                        job_meta["youtube_video_id"] = yt_res.get("video_id", "")
                        job_meta["youtube_url"] = yt_res.get("url", "")
                        self._log(f"YouTube API upload successful! {yt_res.get('url', '')}", 100)
                    else:
                        await upload_to_youtube(video_path, script["metadata"], user_config=user_config)
                        self._log("YouTube Studio upload successful!", 100)
                except Exception as ye:
                    self._log(f"YouTube Upload Skipped/Failed: {ye}", 100)
                    log.error(f"YouTube upload error: {ye}")
            else:
                self._log("Auto-Publish OFF — saved to History Review Queue.", 100)

            self._update_job(
                job_id,
                {"status": "completed", "video_url": public_url, "metadata": job_meta, "packaging": packaging},
            )
            self._log("Process complete! Video is ready.", 100)

        except Exception as e:
            if str(e) == "PipelineAborted":
                self._update_job(job_id, {"status": "failed", "error_message": "Aborted by user"})
                self.state["progress"] = 0
                return
            self._update_job(job_id, {"status": "failed", "error_message": str(e)[:500]})
            self._log(f"CRITICAL ERROR: {str(e)}")
            log.error(f"Pipeline failed: {e}", exc_info=True)
        finally:
            for name in target_loggers:
                try:
                    logging.getLogger(name).removeHandler(handler)
                except Exception:
                    pass
            self.state["running"] = False
            self.state["abort"] = False
            if workspace_dir.exists():
                try:
                    shutil.rmtree(workspace_dir)
                    log.info(f"Cleaned up workspace {workspace_dir}")
                except Exception as e:
                    log.error(f"Failed to cleanup workspace {workspace_dir}: {e}")
