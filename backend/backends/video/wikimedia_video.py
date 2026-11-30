"""
backends/video/wikimedia_video.py — Zero-Key Free Wikimedia Commons Video Backend
=================================================================================
100% free public-domain video clip fallback requiring ZERO API keys.
Searches Wikimedia Commons for WebM/MP4 clips matching scene keywords.
"""

import asyncio
import logging
import random
import re

import requests

from backends.base import VideoBackend

logger = logging.getLogger("video_gen.wikimedia")

WIKIMEDIA_API = "https://commons.wikimedia.org/w/api.php"
HEADERS = {"User-Agent": "YTShortCreatorAI/3.2 (https://github.com/yt-short-creator)"}


def _clean_query(query: str) -> str:
    words = re.findall(r"[a-zA-Z]{3,}", query.lower())
    return " ".join(words[:3]) if words else "nature"


class WikimediaVideoBackend(VideoBackend):
    @property
    def name(self) -> str:
        return "Wikimedia Commons Video (Zero-Key)"

    @property
    def requires_key(self) -> bool:
        return False

    async def fetch_clip(
        self,
        query: str,
        output_path: str,
        orientation: str = "portrait",
        user_config: dict | None = None,
        exclude_ids: set[str] | None = None,
    ) -> tuple[str, str]:
        exclude_ids = exclude_ids or set()
        search_q = _clean_query(query)

        def _search_and_download() -> tuple[str, str]:
            resp = requests.get(
                WIKIMEDIA_API,
                params={
                    "action": "query",
                    "generator": "search",
                    "gsrsearch": f"{search_q} filetype:video",
                    "gsrnamespace": 6,
                    "gsrlimit": 10,
                    "prop": "imageinfo",
                    "iiprop": "url|size|mime",
                    "format": "json",
                },
                headers=HEADERS,
                timeout=20,
            )
            resp.raise_for_status()
            pages = list((resp.json().get("query", {}).get("pages", {}) or {}).values())
            candidates = []
            for p in pages:
                info = (p.get("imageinfo") or [{}])[0]
                url = info.get("url") or ""
                size = int(info.get("size") or 0)
                mime = (info.get("mime") or "").lower()
                page_id = f"wikimedia:{p.get('pageid')}"
                # Keep reasonable file sizes (< 35 MB) and playable formats
                if url and size < 35_000_000 and ("webm" in mime or "mp4" in mime or url.lower().endswith((".webm", ".mp4"))):
                    if page_id not in exclude_ids:
                        candidates.append((url, page_id))

            if not candidates:
                raise RuntimeError(f"No Wikimedia video clips found for {search_q!r}")

            url, clip_id = random.choice(candidates[:5])
            dl = requests.get(url, headers=HEADERS, stream=True, timeout=60)
            dl.raise_for_status()
            with open(output_path, "wb") as f:
                for chunk in dl.iter_content(chunk_size=131072):
                    if chunk:
                        f.write(chunk)

            return (output_path, clip_id)

        saved_path, clip_id = await asyncio.to_thread(_search_and_download)
        logger.info(f"Wikimedia clip ({search_q!r}) → {saved_path} [{clip_id}]")
        return (saved_path, clip_id)
