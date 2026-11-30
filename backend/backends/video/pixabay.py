"""
backends/video/pixabay.py — 100% Free Pixabay Stock Video Backend
=================================================================
Fetches royalty-free HD stock video clips via Pixabay's free API.
Free API key: https://pixabay.com/api/docs/ (100 requests/min free).
"""

import asyncio
import logging
import os
import random

import requests

from backends.base import VideoBackend
from core.utils import get_user_conf

logger = logging.getLogger("video_gen.pixabay")

PIXABAY_VIDEO_URL = "https://pixabay.com/api/videos/"


class PixabayVideoBackend(VideoBackend):
    @property
    def name(self) -> str:
        return "Pixabay Stock Video"

    @property
    def requires_key(self) -> bool:
        return True

    def _get_api_key(self, user_config: dict | None = None) -> str:
        return (
            get_user_conf("api_keys.pixabay", user_config, "").strip()
            or os.getenv("PIXABAY_API_KEY", "").strip()
        )

    def validate_config(self, config: dict) -> tuple[bool, str]:
        if not self._get_api_key(config):
            return (False, "Pixabay API key not configured (free at pixabay.com/api/docs)")
        return (True, "")

    @staticmethod
    def _pick_stream(videos_dict: dict) -> str | None:
        for tier in ("medium", "large", "small", "tiny"):
            info = videos_dict.get(tier) or {}
            url = info.get("url")
            if url:
                return url
        return None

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
            raise ValueError("Pixabay API key is missing")

        exclude_ids = exclude_ids or set()

        def _search_and_download() -> tuple[str, str]:
            resp = requests.get(
                PIXABAY_VIDEO_URL,
                params={
                    "key": api_key,
                    "q": query,
                    "per_page": 12,
                    "safesearch": "true",
                },
                timeout=20,
            )
            resp.raise_for_status()
            hits = resp.json().get("hits") or []
            if not hits:
                raise RuntimeError(f"Pixabay returned no videos for {query!r}")

            candidates = [h for h in hits if f"pixabay:{h.get('id')}" not in exclude_ids] or hits
            chosen = random.choice(candidates[:6])
            clip_id = f"pixabay:{chosen.get('id')}"
            url = self._pick_stream(chosen.get("videos") or {})
            if not url:
                raise RuntimeError(f"No stream URL in Pixabay hit {clip_id}")

            dl = requests.get(url, stream=True, timeout=60)
            dl.raise_for_status()
            with open(output_path, "wb") as f:
                for chunk in dl.iter_content(chunk_size=131072):
                    if chunk:
                        f.write(chunk)

            return (output_path, clip_id)

        saved_path, clip_id = await asyncio.to_thread(_search_and_download)
        logger.info(f"Pixabay clip ({query!r}) → {saved_path} [{clip_id}]")
        return (saved_path, clip_id)
