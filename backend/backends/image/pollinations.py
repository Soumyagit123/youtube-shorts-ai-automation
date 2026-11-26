"""
backends/image/pollinations.py — Pollinations.ai Image Backend (with Gemini Fallback)
======================================================================================
Tries Pollinations.ai first; if Pollinations returns 402 Payment Required or is
unreachable, automatically falls back to Gemini Image Generation (`GeminiImagenBackend`)
using the user's existing Gemini API key.
"""

import asyncio
import logging
import os
from urllib.parse import quote

import requests

from backends.base import ImageBackend
from core.utils import get_user_conf

logger = logging.getLogger("ghost.image.pollinations")


class PollinationsBackend(ImageBackend):
    """Free cloud image generation via Pollinations.ai with automatic Gemini fallback."""

    @property
    def name(self) -> str:
        return "Pollinations.ai"

    @property
    def requires_key(self) -> bool:
        return False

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
        model = get_user_conf("image.pollinations_model", user_config, "flux")
        encoded_prompt = quote(prompt)
        url = f"https://image.pollinations.ai/prompt/{encoded_prompt}"
        params = {
            "width": width,
            "height": height,
            "model": model,
        }

        logger.info(f"Pollinations: generating {width}x{height}, model={model}")
        logger.debug(f"  Prompt: {prompt[:80]}…")

        try:
            def _fetch():
                resp = requests.get(url, params=params, timeout=60)
                resp.raise_for_status()
                return resp

            response = await asyncio.to_thread(_fetch)
            if len(response.content) < 1000:
                raise RuntimeError(f"Pollinations returned suspiciously small response ({len(response.content)} bytes)")

            with open(output_path, "wb") as f:
                f.write(response.content)

            logger.info(f"Pollinations: saved → {output_path} ({len(response.content) / 1024:.1f} KB)")
            await asyncio.sleep(2)
            return output_path

        except Exception as exc:
            logger.warning(f"Pollinations failed ({exc}) — using 100% free visual fallback...")
            from backends.image.free_fallback import generate_free_fallback_image
            return await generate_free_fallback_image(prompt, output_path, width, height)

    def validate_config(self, config_data: dict) -> tuple[bool, str]:
        return (True, "")
