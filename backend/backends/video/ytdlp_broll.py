"""
backends/video/ytdlp_broll.py — Zero-Key Free Stock B-Roll via yt-dlp
=====================================================================
100% Free, Zero API Key, CPU-friendly real HD video clip backend.
Searches YouTube for copyright-free / royalty-free stock footage matching
the scene query, filters out long compilations, and downloads ONLY an
8-10 second HD slice (~1-3 MB) using yt-dlp + bundled FFmpeg.
"""

import asyncio
import logging
import os
import random
from pathlib import Path

from backends.base import VideoBackend
from modules.video_builder import FFMPEG

logger = logging.getLogger("video_gen.ytdlp_broll")


class YtDlpBRollBackend(VideoBackend):
    @property
    def name(self) -> str:
        return "YouTube Free Stock B-Roll (Zero-Key)"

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
        orient_hint = "vertical" if orientation == "portrait" else ""
        search_terms = [
            f"{query} {orient_hint} free stock footage no copyright".strip(),
            f"{query} stock video no copyright".strip(),
        ]
        # Broader single-keyword fallback if multi-word search misses
        words = [w for w in query.split() if len(w) >= 3]
        if len(words) > 1:
            search_terms.append(f"{words[0]} free stock footage no copyright")

        ffmpeg_exe = Path(FFMPEG).resolve() if os.path.exists(FFMPEG) else None
        ffmpeg_dir = str(ffmpeg_exe.parent) if ffmpeg_exe else None
        if ffmpeg_dir and ffmpeg_dir not in os.environ.get("PATH", ""):
            os.environ["PATH"] = f"{ffmpeg_dir}{os.pathsep}{os.environ.get('PATH', '')}"

        def _search_and_download() -> tuple[str, str]:
            import yt_dlp
            from yt_dlp.utils import download_range_func

            chosen = None
            for term in search_terms:
                search_opts = {
                    "extract_flat": True,
                    "quiet": True,
                    "no_warnings": True,
                    "skip_download": True,
                    "socket_timeout": 12,
                }
                with yt_dlp.YoutubeDL(search_opts) as ydl:
                    info = ydl.extract_info(f"ytsearch8:{term}", download=False)
                entries = (info or {}).get("entries") or []

                candidates = []
                for e in entries:
                    if not e or not e.get("id"):
                        continue
                    vid_id = f"ytbroll:{e['id']}"
                    if vid_id in exclude_ids:
                        continue
                    dur = e.get("duration") or 0
                    # Keep short/medium clips (5s to 5 min) so we never touch hour-long compilations
                    if dur and not (5 <= dur <= 300):
                        continue
                    candidates.append(e)

                if candidates:
                    chosen = random.choice(candidates[:4])
                    break

            if not chosen:
                raise RuntimeError(f"No free stock B-roll found via yt-dlp for {query!r}")

            vid_id = chosen["id"]
            clip_id = f"ytbroll:{vid_id}"
            video_url = chosen.get("url") or f"https://www.youtube.com/watch?v={vid_id}"
            dur = float(chosen.get("duration") or 15)
            start_s = 3.0 if dur > 14 else 0.0
            end_s = min(dur, start_s + 10.0)

            out_path_obj = Path(output_path)
            if out_path_obj.exists():
                out_path_obj.unlink(missing_ok=True)

            dl_opts = {
                "format": "bestvideo[height<=720][ext=mp4]/best[height<=720][ext=mp4]/best[height<=720]/best",
                "outtmpl": str(out_path_obj),
                "quiet": True,
                "no_warnings": True,
                "noplaylist": True,
                "socket_timeout": 20,
                "download_ranges": download_range_func(None, [(start_s, end_s)]),
                "force_keyframes_at_cuts": True,
                "merge_output_format": "mp4",
            }
            if ffmpeg_dir:
                dl_opts["ffmpeg_location"] = ffmpeg_dir

            with yt_dlp.YoutubeDL(dl_opts) as ydl:
                ydl.download([video_url])

            if not out_path_obj.exists() or out_path_obj.stat().st_size < 1000:
                # yt-dlp occasionally appends extension; locate and rename
                for alt in out_path_obj.parent.glob(f"{out_path_obj.stem}.*"):
                    if alt.is_file() and alt.stat().st_size >= 1000:
                        alt.replace(out_path_obj)
                        break

            if not out_path_obj.exists() or out_path_obj.stat().st_size < 1000:
                raise RuntimeError(f"yt-dlp slice download produced empty file for {clip_id}")

            return (str(out_path_obj), clip_id)

        saved_path, clip_id = await asyncio.to_thread(_search_and_download)
        logger.info(f"YouTube Free B-Roll ({query!r}) → {saved_path} [{clip_id}]")
        return (saved_path, clip_id)
