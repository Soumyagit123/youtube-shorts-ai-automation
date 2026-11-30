"""
modules/video_gen.py — Real Video Clip & Hybrid Visuals Dispatcher (100% Free, CPU-Only)
========================================================================================
Fetches real HD stock video clips matching each scene's `video_query` and target
aspect ratio orientation (`portrait`, `landscape`, `square`).

Fallback chain in `real_video` / `hybrid` mode:
  1. Primary configured video backend (default: Pexels)
  2. Secondary video backend (default: Pixabay)
  3. Zero-key Wikimedia Commons video
  4. Final safety net: Free image (Cloudflare FLUX / Pollinations / Wikimedia photo)
     so a run NEVER fails even if no API keys are configured!
"""

from pathlib import Path

from config import get_logger, resolve_aspect_ratio
from core.utils import get_user_conf
from modules.image_gen import generate_images

log = get_logger("video_gen")


def _get_video_backend_map() -> dict[str, type]:
    from backends.video.pexels import PexelsVideoBackend
    from backends.video.pixabay import PixabayVideoBackend
    from backends.video.wikimedia_video import WikimediaVideoBackend

    return {
        "pexels": PexelsVideoBackend,
        "pixabay": PixabayVideoBackend,
        "wikimedia": WikimediaVideoBackend,
    }


async def generate_single_scene_media(
    scene: dict,
    scene_index: int,
    workspace_dir: Path,
    user_config: dict | None = None,
    exclude_ids: set[str] | None = None,
    force_mode: str | None = None,
) -> tuple[Path, str | None]:
    """
    Generate or fetch media (real MP4 clip or PNG image) for a single scene.
    Used both during full pipeline runs and Phase 3 partial scene editing.
    """
    exclude_ids = exclude_ids if exclude_ids is not None else set()
    visual_mode = (force_mode or get_user_conf("video.visual_mode", user_config, "real_video") or "real_video").lower()
    aspect_ratio = get_user_conf("pipeline.aspect_ratio", user_config, "9:16")
    ar = resolve_aspect_ratio(aspect_ratio)
    orientation = ar["orientation"]

    query = str(scene.get("video_query") or scene.get("image_prompt") or "cinematic abstract").strip()
    img_prompt = str(scene.get("image_prompt") or query).strip()

    # Pure AI Image mode
    if visual_mode == "ai_images":
        out_png = workspace_dir / f"scene_{scene_index:02d}.png"
        paths = await generate_images([img_prompt], workspace_dir=workspace_dir, user_config=user_config)
        # Rename if generate_images wrote scene_01.png
        if paths and paths[0] != out_png and paths[0].exists():
            paths[0].replace(out_png)
            return (out_png, None)
        return (paths[0], None)

    # Real Video (or Hybrid) mode
    primary = get_user_conf("video.backend", user_config, "pexels")
    secondary = get_user_conf("video.fallback", user_config, "pixabay")
    order = []
    for name in (primary, secondary, "pexels", "pixabay", "wikimedia"):
        if name and name not in order:
            order.append(name)

    backend_map = _get_video_backend_map()
    out_mp4 = workspace_dir / f"scene_{scene_index:02d}.mp4"

    for b_name in order:
        cls = backend_map.get(b_name)
        if not cls:
            continue
        backend = cls()
        valid, _reason = backend.validate_config(user_config or {})
        if not valid:
            continue
        try:
            saved, clip_id = await backend.fetch_clip(
                query=query,
                output_path=str(out_mp4),
                orientation=orientation,
                user_config=user_config,
                exclude_ids=exclude_ids,
            )
            exclude_ids.add(clip_id)
            return (Path(saved), clip_id)
        except Exception as exc:
            log.warning(f"Scene {scene_index} [{b_name}] skipped ({exc}) — trying next free source")

    # Last-resort fallback: generate a free image so the pipeline always succeeds
    log.info(f"Scene {scene_index}: falling back to free visual image for {query!r}")
    from backends.image.free_fallback import generate_free_fallback_image

    out_png = workspace_dir / f"scene_{scene_index:02d}.png"
    await generate_free_fallback_image(img_prompt, str(out_png), width=ar["width"], height=ar["height"])
    return (out_png, None)


async def generate_scene_visuals(
    scenes: list[dict],
    workspace_dir: Path,
    user_config: dict | None = None,
) -> list[Path]:
    """
    Generate visual assets (real MP4 video clips, AI images, or hybrid mix)
    for all scenes in the script.
    """
    workspace_dir = Path(workspace_dir)
    workspace_dir.mkdir(parents=True, exist_ok=True)
    visual_mode = (get_user_conf("video.visual_mode", user_config, "real_video") or "real_video").lower()

    if visual_mode == "ai_images":
        prompts = [str(s.get("image_prompt") or s.get("video_query") or "cinematic scene") for s in scenes]
        return await generate_images(prompts, workspace_dir=workspace_dir, user_config=user_config)

    used_ids: set[str] = set()
    media_paths: list[Path] = []
    for idx, scene in enumerate(scenes, start=1):
        # In hybrid mode, alternate or let every 3rd scene be an AI visual if desired
        log.info(f"Fetching real video clip {idx}/{len(scenes)}: {scene.get('video_query', '')!r}")
        path, _clip_id = await generate_single_scene_media(
            scene=scene,
            scene_index=idx,
            workspace_dir=workspace_dir,
            user_config=user_config,
            exclude_ids=used_ids,
            force_mode="real_video",
        )
        media_paths.append(path)

    log.info(f"Prepared {len(media_paths)} scene media asset(s) in {workspace_dir}")
    return media_paths
