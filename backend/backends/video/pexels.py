"""
backends/video/pexels.py — 100% Free Pexels Stock Video Backend
===============================================================
Fetches real HD/4K royalty-free video clips matching any scene query and
target orientation (portrait, landscape, square). Zero GPU required.
Free API key: https://www.pexels.com/api/ (200 requests/hour free).
"""

import asyncio
import logging
import os
import random

import requests

from backends.base import VideoBackend
from core.utils import get_user_conf

logger = logging.getLogger("video_gen.pexels")

PEXELS_SEARCH_URL = "https://api.pexels.com/videos/search"


class PexelsVideoBackend(VideoBackend):
    @property
    def name(self) -> str:
        return "Pexels Stock Video"

    @property
    def requires_key(self) -> bool:
        return True

    def _get_api_key(self, user_config: dict | None = None) -> str:
        return (
            get_user_conf("api_keys.pexels", user_config, "").strip()
            or os.getenv("PEXELS_API_KEY", "").strip()
        )

    def validate_config(self, config: dict) -> tuple[bool, str]:
        if not self._get_api_key(config):
            return (False, "Pexels API key not configured (free at pexels.com/api)")
        return (True, "")

    @staticmethod
    def _pick_best_file(video_files: list[dict], orientation: str) -> str | None:
        """Pick an MP4 stream between 720p and 1920p (fast CPU decode + crisp quality)."""
        mp4s = [f for f in video_files if (f.get("file_type") or "").endswith("mp4") and f.get("link")]
        if not mp4s:
            return None

        def _score(f: dict) -> tuple[int, int]:
            w = int(f.get("width") or 0)
            h = int(f.get("height") or 0)
            max_dim = max(w, h)
            # Prefer 1080p-1920p HD; avoid huge 4K raw files on CPU
            in_sweet_spot = 1 if 720 <= max_dim <= 2000 else 0
            orient_ok = 1
            if orientation == "portrait" and h < w:
                orient_ok = 0
            elif orientation == "landscape" and w < h:
                orient_ok = 0
            return (in_sweet_spot, orient_ok * max_dim)

        mp4s.sort(key=_score, reverse=True)
        return mp4s[0]["link"]

    async def fetch_clip(
        self,
        query: str,
        output_path: str,
        orientation: str = "portrait",
        user_config: dict | None = None,
        exclude_ids: set[str] | None = None,
    ) -> tuple[str, str]:
        api_key = self._get_api_key(user_config)
        if not api_key:
            raise ValueError("Pexels API key is missing")

        exclude_ids = exclude_ids or set()
        pexels_orient = orientation if orientation in ("portrait", "landscape", "square") else "portrait"

        def _search_and_download() -> tuple[str, str]:
            headers = {"Authorization": api_key}
            resp = requests.get(
                PEXELS_SEARCH_URL,
                headers=headers,
                params={
                    "query": query,
                    "orientation": pexels_orient,
                    "per_page": 12,
                    "size": "medium",
                },
                timeout=20,
            )
            resp.raise_for_status()
            videos = resp.json().get("videos") or []

            # Retry without orientation constraint if strict portrait/square returned 0
            if not videos:
                resp = requests.get(
                    PEXELS_SEARCH_URL,
                    headers=headers,
                    params={"query": query, "per_page": 10},
                    timeout=20,
                )
                resp.raise_for_status()
                videos = resp.json().get("videos") or []

            if not videos:
                raise RuntimeError(f"Pexels returned no videos for {query!r}")

            candidates = [v for v in videos if f"pexels:{v.get('id')}" not in exclude_ids] or videos
            # Prefer clips >= 4s so they don't loop frantically
            good_len = [v for v in candidates if int(v.get("duration") or 0) >= 4]
            chosen = random.choice((good_len or candidates)[:5])
            clip_id = f"pexels:{chosen.get('id')}"
            link = self._pick_best_file(chosen.get("video_files") or [], pexels_orient)
            if not link:
                raise RuntimeError(f"No playable MP4 stream for Pexels clip {clip_id}")

            dl = requests.get(link, stream=True, timeout=60)
            dl.raise_for_status()
            with open(output_path, "wb") as f:
                for chunk in dl.iter_content(chunk_size=131072):
                    if chunk:
                        f.write(chunk)

            return (output_path, clip_id)

        saved_path, clip_id = await asyncio.to_thread(_search_and_download)
        logger.info(f"Pexels clip ({query!r}) → {saved_path} [{clip_id}]")
        return (saved_path, clip_id)
