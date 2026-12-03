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
import json
import logging
import shutil
import uuid
from pathlib import Path

from config import OUTPUT_DIR, get_logger
from core.config_manager import config
from core.utils import get_user_conf
from modules.image_gen import generate_images
from modules.packager import generate_packaging
from modules.researcher import find_viral_topic
from modules.scripter import generate_script
from modules.style_analyzer import analyze_reference_video
from modules.uploader import upload_to_youtube
from modules.video_builder import build_video
from modules.video_gen import generate_scene_visuals, generate_single_scene_media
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
        niche: str | None = None,
        aspect_ratio: str | None = None,
        require_approval: bool = True,
        reference_url: str | None = None,
        style_blueprint: dict | None = None,
    ):
        job_id = job_id or str(uuid.uuid4())
        workspace_dir = Path("workspaces") / f"{user_id}_{job_id}"
        workspace_dir.mkdir(parents=True, exist_ok=True)
        keep_workspace = False
        # Apply per-run niche / aspect_ratio overrides safely on a shallow copy
        if user_config is not None:
            user_config = {**user_config, "pipeline": dict(user_config.get("pipeline", {}))}
            if niche:
                user_config["pipeline"]["niche"] = niche
            if aspect_ratio:
                user_config["pipeline"]["aspect_ratio"] = aspect_ratio
        active_niche = niche or get_user_conf("pipeline.niche", user_config, "Any")
        active_ar = aspect_ratio or get_user_conf("pipeline.aspect_ratio", user_config, "9:16")
        handler = StateLogHandler(self.state["logs"], self.loop, self.log_queue)
        handler.setFormatter(logging.Formatter("%(message)s"))
        # Exclude "runner" because _log() already appends to state["logs"] & log_queue
        target_loggers = ["researcher", "scripter", "packager", "voicer", "image_gen", "video_gen", "video_builder", "uploader", "youtube_api"]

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

            # ── 0. Optional Reference Video Style Cloning ─────────────────
            if not style_blueprint and reference_url and reference_url.strip():
                self._log(f"Analyzing reference video style: {reference_url.strip()[:60]}...", 8)
                try:
                    style_blueprint = await analyze_reference_video(url=reference_url.strip(), user_config=user_config)
                    self._log(
                        f"Cloned Style [{style_blueprint.get('style_name')}] "
                        f"({style_blueprint.get('avg_cut_seconds')}s cuts, {style_blueprint.get('color_grade')})",
                        10,
                    )
                except Exception as se:
                    self._log(f"Reference style analysis skipped ({se}) — continuing with default style.")
                    style_blueprint = None

            # ── 1. Outlier Virality Research ──────────────────────────────
            research_brief = None
            if not topic:
                self._log(f"Running Auto-Viral Outlier Research [Niche: {active_niche}]...", 10)
                past_topics = self._get_past_topics(user_id)
                research_brief = await find_viral_topic(
                    user_config=user_config,
                    past_topics=past_topics,
                    niche=active_niche,
                )
                topic = research_brief["topic"]
                self._log(
                    f"Selected Topic [{research_brief['source']} | {research_brief['outlier_score']}x]: {topic}",
                    18,
                )
            else:
                self._log(f"Using manual topic [{active_niche} | {active_ar}]: {topic}", 18)

            self._update_job(job_id, {"topic": topic, "status": "scripting"})
            self._check_abort()

            # ── 2. Brand-Voice Script Generation + Hook Tournament ────────
            self._log("Generating brand-voice script + 5-hook tournament via Gemini...", 28)
            script = await generate_script(
                topic,
                lang=lang,
                user_config=user_config,
                research_brief=research_brief,
                niche=active_niche,
                aspect_ratio=active_ar,
                style_blueprint=style_blueprint,
            )
            hook_analysis = script.get("hook_analysis")
            if hook_analysis:
                self.state["hook_analysis"] = hook_analysis
                self._log(
                    f"Hook Grader Winner: {hook_analysis['verdict']}/100 [{hook_analysis['band']}] "
                    f"via '{hook_analysis['formula']}' (weakest: {hook_analysis['weakest']})",
                    32,
                )

            # ── 3. Title & Thumbnail Packaging + PAIR CHECK ───────────────
            self._check_abort()
            self._log("Running 5-variant Title & Thumbnail PAIR CHECK linter...", 35)
            packaging = await generate_packaging(
                topic=topic,
                base_title=script["metadata"]["title"],
                voiceover_text=script["voiceover_text"],
                user_config=user_config,
            )
            selected_pkg = packaging.get("selected", {})
            if selected_pkg.get("title"):
                script["metadata"]["title"] = selected_pkg["title"]
            pc = selected_pkg.get("pair_check", {})
            if pc:
                self._log(
                    f"Packaging Winner [Variant {selected_pkg.get('variant', 'A')}]: "
                    f"score {pc.get('score', 0)}/100 ({'PASS' if pc.get('passed') else 'WARN'}) — "
                    f"\"{selected_pkg.get('title', '')}\" | Thumb: \"{selected_pkg.get('thumbnail_text', '')}\"",
                    38,
                )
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

            # ── 5. Visuals Generation (Real Video Clips or AI Images) ─────
            self._check_abort()
            self._update_job(job_id, {"status": "imaging"})
            visual_mode = get_user_conf("video.visual_mode", user_config, "real_video")
            scenes = script.get("scenes") or [
                {"scene_id": i, "video_query": p[:40], "image_prompt": p}
                for i, p in enumerate(script.get("image_prompts", []), start=1)
            ]
            self._log(f"Preparing {len(scenes)} {active_ar} scenes [{visual_mode}]...", 65)
            image_paths = await generate_scene_visuals(
                scenes,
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
                style_blueprint=style_blueprint,
            )

            # ── 7. Local Preview Copy + Cloud Storage Upload ──────────────
            self._check_abort()
            self._log("Saving preview & uploading to cloud storage...", 92)
            preview_filename = f"{job_id}_v1.mp4"
            local_preview_path = OUTPUT_DIR / preview_filename
            shutil.copy2(video_path, local_preview_path)
            local_preview_url = f"/outputs/{preview_filename}"
            public_url = local_preview_url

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
                except Exception as e:
                    log.error(f"Storage upload failed (using local preview): {e}")

            self.state["current_video_url"] = public_url

            # Attach resolved media path to each scene for Phase 3 Review & Scene Editing
            manifest_scenes = []
            for idx, sc in enumerate(scenes):
                m_path = str(image_paths[idx]) if idx < len(image_paths) else ""
                manifest_scenes.append({**sc, "scene_id": idx + 1, "media_path": m_path})

            job_meta = {
                **script.get("metadata", {}),
                "hook_blueprint": script.get("hook_blueprint", ""),
                "niche": active_niche,
                "aspect_ratio": active_ar,
                "scenes": manifest_scenes,
                "research_brief": research_brief or {"topic": topic, "source": "manual", "niche": active_niche},
                "packaging": packaging,
            }

            # ── 8. Human Verification Checkpoint vs Direct Auto-Publish ───
            auto_publish = bool(get_user_conf("pipeline.auto_publish", user_config, False))
            if require_approval or not auto_publish:
                manifest = {
                    "job_id": job_id,
                    "user_id": user_id,
                    "topic": topic,
                    "niche": active_niche,
                    "aspect_ratio": active_ar,
                    "language": lang,
                    "revision": 1,
                    "voiceover_text": script["voiceover_text"],
                    "english_subtitle_text": script.get("english_subtitle_text", ""),
                    "audio_path": str(audio_path),
                    "video_path": str(video_path),
                    "preview_url": public_url,
                    "local_preview_url": local_preview_url,
                    "metadata": script.get("metadata", {}),
                    "packaging": packaging,
                    "style_blueprint": style_blueprint,
                    "scenes": manifest_scenes,
                }
                manifest_path = workspace_dir / "project_manifest.json"
                with open(manifest_path, "w", encoding="utf-8") as mf:
                    json.dump(manifest, mf, indent=2, ensure_ascii=False)

                keep_workspace = True
                self.state["pending_review"] = True
                self.state["review_manifest"] = manifest
                self.state["job_id"] = job_id
                self._update_job(
                    job_id,
                    {"status": "pending_review", "video_url": public_url, "metadata": job_meta, "packaging": packaging},
                )
                self._log("Ready for Human Review! Preview, edit any scene, or approve to publish.", 95)
                return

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
            if not keep_workspace and workspace_dir.exists():
                try:
                    shutil.rmtree(workspace_dir)
                    log.info(f"Cleaned up workspace {workspace_dir}")
                except Exception as e:
                    log.error(f"Failed to cleanup workspace {workspace_dir}: {e}")

    def load_manifest(self, user_id: str, job_id: str) -> dict | None:
        manifest_path = Path("workspaces") / f"{user_id}_{job_id}" / "project_manifest.json"
        if not manifest_path.exists():
            return None
        with open(manifest_path, "r", encoding="utf-8") as f:
            return json.load(f)

    async def edit_and_rerender(
        self,
        user_id: str,
        job_id: str,
        edits: dict,
        user_config: dict | None = None,
    ) -> dict:
        """
        Apply human review edits to specific scene(s), voiceover, or metadata,
        regenerate ONLY the changed parts, and re-render the final MP4.
        """
        workspace_dir = Path("workspaces") / f"{user_id}_{job_id}"
        manifest = self.load_manifest(user_id, job_id)
        if not manifest:
            raise FileNotFoundError("Review workspace or manifest not found for this job.")

        self.state["running"] = True
        try:
            # Ensure aspect ratio from manifest is preserved in user_config
            effective_cfg = {**(user_config or {}), "pipeline": dict((user_config or {}).get("pipeline", {}))}
            effective_cfg["pipeline"]["aspect_ratio"] = manifest.get("aspect_ratio", "9:16")
            effective_cfg["pipeline"]["niche"] = manifest.get("niche", "Any")

            # 1. Metadata edits (title, description, tags)
            meta = dict(manifest.get("metadata") or {})
            if edits.get("title") is not None:
                meta["title"] = str(edits["title"]).strip()[:100]
            if edits.get("description") is not None:
                meta["description"] = str(edits["description"])
            if edits.get("tags") is not None:
                meta["tags"] = list(edits["tags"])
            manifest["metadata"] = meta

            # 2. Voiceover edit (re-synthesize only if narration changed)
            audio_path = Path(manifest["audio_path"])
            new_vo = edits.get("voiceover_text")
            if isinstance(new_vo, str) and new_vo.strip() and new_vo.strip() != manifest.get("voiceover_text", "").strip():
                self._log("Re-synthesizing updated voiceover...", 45)
                manifest["voiceover_text"] = new_vo.strip()
                if edits.get("english_subtitle_text"):
                    manifest["english_subtitle_text"] = str(edits["english_subtitle_text"]).strip()
                else:
                    manifest["english_subtitle_text"] = new_vo.strip()
                # Remove stale timings so Whisper/EdgeTTS regenerates fresh timestamps
                old_timings = audio_path.with_suffix(".words.json")
                if old_timings.exists():
                    old_timings.unlink(missing_ok=True)
                audio_path = await generate_voiceover(
                    manifest["voiceover_text"],
                    workspace_dir=workspace_dir,
                    user_config=effective_cfg,
                )
                manifest["audio_path"] = str(audio_path)

            # 3. Scene-level edits (regenerate ONLY modified scenes)
            scenes = list(manifest.get("scenes") or [])
            scene_edits = edits.get("scene_edits") or []
            used_ids: set[str] = set()
            for se in scene_edits:
                sid = int(se.get("scene_id", 0))
                target = next((s for s in scenes if int(s.get("scene_id", 0)) == sid), None)
                if not target:
                    continue
                if se.get("video_query") is not None:
                    target["video_query"] = str(se["video_query"]).strip()
                if se.get("image_prompt") is not None:
                    target["image_prompt"] = str(se["image_prompt"]).strip()
                if se.get("narration_segment") is not None:
                    target["narration_segment"] = str(se["narration_segment"]).strip()

                if se.get("regenerate_media", True):
                    self._log(f"Regenerating Scene {sid}: {target.get('video_query', '')!r}...", 68)
                    new_media, _cid = await generate_single_scene_media(
                        scene=target,
                        scene_index=sid,
                        workspace_dir=workspace_dir,
                        user_config=effective_cfg,
                        exclude_ids=used_ids,
                        force_mode=se.get("visual_mode"),
                    )
                    target["media_path"] = str(new_media)

            manifest["scenes"] = scenes

            # 4. Re-render video
            self._log("Re-rendering video with your requested edits...", 84)
            media_paths = [Path(s["media_path"]) for s in scenes if s.get("media_path") and Path(s["media_path"]).exists()]
            if not media_paths:
                raise RuntimeError("No valid scene media files found in workspace.")

            video_path = await build_video(
                image_paths=media_paths,
                audio_path=audio_path,
                voiceover_text=manifest["voiceover_text"],
                english_subtitle_text=manifest.get("english_subtitle_text", ""),
                title=meta.get("title", manifest["topic"]),
                workspace_dir=workspace_dir,
                user_config=effective_cfg,
                style_blueprint=manifest.get("style_blueprint"),
            )

            rev = int(manifest.get("revision", 1)) + 1
            manifest["revision"] = rev
            manifest["video_path"] = str(video_path)

            preview_filename = f"{job_id}_v{rev}.mp4"
            shutil.copy2(video_path, OUTPUT_DIR / preview_filename)
            local_preview_url = f"/outputs/{preview_filename}"
            public_url = local_preview_url

            if config.supabase:
                try:
                    storage_path = f"{user_id}/{job_id}/final_short_v{rev}.mp4"
                    with open(video_path, "rb") as f:
                        config.supabase.storage.from_("youtube-automation").upload(
                            storage_path,
                            f,
                            file_options={"content-type": "video/mp4"},
                        )
                    public_url = config.supabase.storage.from_("youtube-automation").get_public_url(storage_path)
                except Exception as e:
                    log.warning(f"Cloud re-upload skipped (using local preview): {e}")

            manifest["preview_url"] = public_url
            manifest["local_preview_url"] = local_preview_url

            with open(workspace_dir / "project_manifest.json", "w", encoding="utf-8") as mf:
                json.dump(manifest, mf, indent=2, ensure_ascii=False)

            self.state["current_video_url"] = public_url
            self.state["review_manifest"] = manifest
            self.state["pending_review"] = True
            self._update_job(job_id, {"status": "pending_review", "video_url": public_url, "metadata": {**meta, "scenes": scenes}})
            self._log(f"Revision v{rev} rendered! Ready for your review.", 95)
            return manifest
        finally:
            self.state["running"] = False

    async def publish_reviewed_job(
        self,
        user_id: str,
        job_id: str,
        visibility: str = "unlisted",
        user_config: dict | None = None,
    ) -> dict:
        """Approve and publish a pending_review job to YouTube with chosen visibility."""
        workspace_dir = Path("workspaces") / f"{user_id}_{job_id}"
        manifest = self.load_manifest(user_id, job_id)
        if not manifest:
            raise FileNotFoundError("Review manifest not found.")

        vis = visibility.strip().lower()
        if vis not in ("private", "unlisted", "public"):
            vis = "unlisted"

        video_path = Path(manifest["video_path"])
        metadata = manifest.get("metadata") or {"title": manifest.get("topic", "AI Video")}
        self.state["running"] = True
        try:
            self._update_job(job_id, {"status": "uploading"})
            self._log(f"Approved! Publishing to YouTube ({vis.upper()})...", 97)

            yt_result: dict = {"visibility": vis, "url": "", "video_id": ""}
            if is_youtube_oauth_connected(user_config):
                yt_res = await upload_video_via_api(video_path, metadata, user_config=user_config, visibility=vis)
                yt_result.update(yt_res)
                self._log(f"Published to YouTube ({vis.upper()}): {yt_res.get('url', '')}", 100)
            else:
                await upload_to_youtube(video_path, metadata, user_config=user_config, visibility=vis)
                self._log(f"Published via YouTube Studio ({vis.upper()})!", 100)

            job_meta = {
                **metadata,
                "niche": manifest.get("niche", "Any"),
                "aspect_ratio": manifest.get("aspect_ratio", "9:16"),
                "visibility": vis,
                "youtube_video_id": yt_result.get("video_id", ""),
                "youtube_url": yt_result.get("url", ""),
                "packaging": manifest.get("packaging"),
            }
            self._update_job(
                job_id,
                {"status": "completed", "video_url": manifest.get("preview_url"), "metadata": job_meta},
            )
            self.state["pending_review"] = False
            self.state["review_manifest"] = None
            self.state["progress"] = 100

            if workspace_dir.exists():
                shutil.rmtree(workspace_dir, ignore_errors=True)
            return {"status": "published", **yt_result}
        finally:
            self.state["running"] = False

    def discard_reviewed_job(self, user_id: str, job_id: str) -> dict:
        """Discard a pending_review job and clean up its workspace."""
        workspace_dir = Path("workspaces") / f"{user_id}_{job_id}"
        if workspace_dir.exists():
            shutil.rmtree(workspace_dir, ignore_errors=True)
        self._update_job(job_id, {"status": "discarded"})
        self.state["pending_review"] = False
        self.state["review_manifest"] = None
        self.state["progress"] = 0
        self._log("Draft discarded and workspace cleaned up.", 0)
        return {"status": "discarded"}
