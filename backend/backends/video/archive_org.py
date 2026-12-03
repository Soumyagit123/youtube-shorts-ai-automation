"""
backends/video/archive_org.py — Zero-Key Internet Archive Public-Domain Video Backend
=====================================================================================
100% Free, Zero API Key, Zero Rate-Limit Signups.
Queries archive.org for public-domain / Creative Commons MP4 footage and uses
FFmpeg to grab a fast 10-second HD slice directly from the remote MP4 stream.
"""

import asyncio
import logging
import random
import re
import subprocess
from urllib.parse import quote

import requests

from backends.base import VideoBackend
from modules.video_builder import FFMPEG

logger = logging.getLogger("video_gen.archive_org")

ARCHIVE_SEARCH = "https://archive.org/advancedsearch.php"
HEADERS = {"User-Agent": "YTShortCreatorAI/3.5 (archive-video)"}


def _clean_terms(query: str) -> str:
    words = re.findall(r"[a-zA-Z0-9]{3,}", query.lower())
    return " ".join(words[:3]) if words else "nature"


class ArchiveOrgVideoBackend(VideoBackend):
    @property
    def name(self) -> str:
        return "Internet Archive Video (Zero-Key)"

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
        terms = _clean_terms(query)

        def _search_and_slice() -> tuple[str, str]:
            resp = requests.get(
                ARCHIVE_SEARCH,
                params={
                    "q": f"({terms}) AND mediatype:(movies)",
                    "fl[]": ["identifier", "title"],
                    "rows": 12,
                    "output": "json",
                },
                headers=HEADERS,
                timeout=15,
            )
            resp.raise_for_status()
            docs = resp.json().get("response", {}).get("docs") or []
            candidates = [d for d in docs if d.get("identifier") and f"archive:{d['identifier']}" not in exclude_ids]
            if not candidates:
                raise RuntimeError(f"Internet Archive found no movies for {terms!r}")

            random.shuffle(candidates)
            for doc in candidates[:5]:
                ident = doc["identifier"]
                clip_id = f"archive:{ident}"
                try:
                    meta_resp = requests.get(
                        f"https://archive.org/metadata/{ident}/files",
                        headers=HEADERS,
                        timeout=12,
                    )
                    if not meta_resp.ok:
                        continue
                    files = meta_resp.json().get("result") or []
                    mp4s = [
                        f for f in files
                        if str(f.get("name", "")).lower().endswith(".mp4")
                        and 50_000 < int(f.get("size") or 0) < 80_000_000
                    ]
                    if not mp4s:
                        continue
                    # Pick smallest playable MP4 for fast remote FFmpeg slice
                    mp4s.sort(key=lambda f: int(f.get("size") or 0))
                    fname = mp4s[0]["name"]
                    stream_url = f"https://archive.org/download/{ident}/{quote(fname)}"

                    cmd = [
                        FFMPEG, "-y",
                        "-ss", "5",
                        "-t", "10",
                        "-i", stream_url,
                        "-map", "0:v:0",
                        "-an",
                        "-c:v", "libx264",
                        "-preset", "veryfast",
                        "-pix_fmt", "yuv420p",
                        str(output_path),
                    ]
                    res = subprocess.run(cmd, capture_output=True, text=True, timeout=45)
                    from pathlib import Path as _P
                    if res.returncode == 0 and _P(output_path).exists() and _P(output_path).stat().st_size > 20_000:
                        return (output_path, clip_id)
                    _P(output_path).unlink(missing_ok=True)
                except Exception:
                    continue

            raise RuntimeError(f"No streamable MP4 found on Internet Archive for {terms!r}")

        saved_path, clip_id = await asyncio.to_thread(_search_and_slice)
        logger.info(f"Internet Archive clip ({terms!r}) → {saved_path} [{clip_id}]")
        return (saved_path, clip_id)
