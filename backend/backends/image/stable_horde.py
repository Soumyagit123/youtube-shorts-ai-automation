"""
backends/image/stable_horde.py — AI Horde / Stable Horde Image Backend (100% Free)
===================================================================================
Free community-powered image generation via AI Horde (aihorde.net).
Uses 0-kudos-safe 512x512 resolution (20 steps), smart-crops/upscales to exact
1080x1920 PNG via Pillow, and falls back to 100% free stock visuals (never paid
Gemini Image Gen) if the community queue is overloaded or times out.
"""

import asyncio
import base64
import io
import logging
import time

import requests
from PIL import Image, ImageOps

from backends.base import ImageBackend
from backends.image.free_fallback import generate_free_fallback_image
from core.utils import get_user_conf

logger = logging.getLogger("image_gen")

API_BASE = "https://aihorde.net/api/v2"
CLIENT_AGENT = "YT-Short-Creator-AI:3.0:github.com/yt-short-creator"
POLL_INTERVAL = 5
MAX_POLL_TIME = 120


class StableHordeBackend(ImageBackend):
    """AI Horde (Stable Horde) — 100% free community AI image generation."""

    @property
    def name(self) -> str:
        return "Stable Horde"

    @property
    def requires_key(self) -> bool:
        return True

    @property
    def is_local(self) -> bool:
        return False

    async def generate(
        self,
        prompt: str,
        output_path: str,
        width: int,
        height: int,
        user_config: dict | None = None,
    ) -> str:
        api_key = (get_user_conf("api_keys.stable_horde", user_config, "") or "").strip() or "0000000000"

        headers = {
            "apikey": api_key,
            "Client-Agent": CLIENT_AGENT,
            "Content-Type": "application/json",
        }

        # 512x512 @ 20 steps is 100% 0-kudos free on AI Horde
        payload = {
            "prompt": prompt[:950],
            "params": {
                "width": 512,
                "height": 512,
                "steps": 20,
                "n": 1,
                "sampler_name": "k_euler_a",
            },
            "nsfw": False,
            "censor_nsfw": True,
            "trusted_workers": False,
            "slow_workers": True,
            "r2": True,
        }

        logger.info("Stable Horde: submitting 512x512 (0-kudos free) AI generation job...")

        try:
            resp = await asyncio.to_thread(
                lambda: requests.post(f"{API_BASE}/generate/async", json=payload, headers=headers, timeout=30)
            )
            if not resp.ok:
                raise RuntimeError(f"HTTP {resp.status_code}: {resp.text[:250]}")

            job_id = resp.json().get("id")
            if not job_id:
                raise RuntimeError(f"No job ID returned: {resp.json()}")

            logger.info(f"Stable Horde: queued job {job_id}")

            start_time = time.time()
            while time.time() - start_time < MAX_POLL_TIME:
                await asyncio.sleep(POLL_INTERVAL)
                check_resp = await asyncio.to_thread(
                    lambda: requests.get(
                        f"{API_BASE}/generate/check/{job_id}",
                        headers={"Client-Agent": CLIENT_AGENT},
                        timeout=15,
                    )
                )
                check_resp.raise_for_status()
                check_data = check_resp.json()
                if check_data.get("done"):
                    break
                if check_data.get("faulted"):
                    raise RuntimeError("Worker faulted")
            else:
                raise TimeoutError(f"Timed out after {MAX_POLL_TIME}s")

            status_resp = await asyncio.to_thread(
                lambda: requests.get(
                    f"{API_BASE}/generate/status/{job_id}",
                    headers={"Client-Agent": CLIENT_AGENT},
                    timeout=30,
                )
            )
            status_resp.raise_for_status()
            generations = status_resp.json().get("generations", [])
            if not generations:
                raise RuntimeError("No generations returned")

            img_data = generations[0].get("img", "")
            if img_data.startswith("http"):
                img_resp = await asyncio.to_thread(lambda: requests.get(img_data, timeout=30))
                img_resp.raise_for_status()
                raw_bytes = img_resp.content
            else:
                raw_bytes = base64.b64decode(img_data)

            def _save_png():
                img = Image.open(io.BytesIO(raw_bytes)).convert("RGB")
                fitted = ImageOps.fit(img, (width, height), method=Image.Resampling.LANCZOS)
                fitted.save(output_path, format="PNG")

            await asyncio.to_thread(_save_png)
            logger.info(f"Stable Horde: saved {width}x{height} PNG → {output_path}")
            return output_path

        except Exception as exc:
            logger.warning(f"Stable Horde unavailable ({exc}) — using 100% free stock visual fallback...")
            return await generate_free_fallback_image(prompt, output_path, width, height)

    def validate_config(self, config_data: dict) -> tuple[bool, str]:
        return (True, "")
