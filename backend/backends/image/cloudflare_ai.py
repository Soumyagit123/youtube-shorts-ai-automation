"""
backends/image/cloudflare_ai.py — Cloudflare Workers AI (FLUX.1 Schnell)
=========================================================================
Blazing-fast (~2-3s/image), 100% free tier (10,000 Neurons/day ≈ 250+ images/day)
using `@cf/black-forest-labs/flux-1-schnell` via Cloudflare's REST API.
"""

import asyncio
import base64
import io
import logging
import os

import requests
from PIL import Image, ImageOps

from backends.base import ImageBackend
from core.utils import get_user_conf

logger = logging.getLogger("image_gen")

DEFAULT_MODEL = "@cf/black-forest-labs/flux-1-schnell"


class CloudflareAIBackend(ImageBackend):
    """Cloudflare Workers AI — FLUX.1 Schnell (~250 free images/day, ~2-3s each)."""

    @property
    def name(self) -> str:
        return "Cloudflare FLUX.1 Schnell"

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
        account_id = (
            get_user_conf("api_keys.cloudflare_account_id", user_config, "") or ""
        ).strip() or os.getenv("CLOUDFLARE_ACCOUNT_ID", "").strip()
        api_token = (
            get_user_conf("api_keys.cloudflare_api_token", user_config, "") or ""
        ).strip() or os.getenv("CLOUDFLARE_API_TOKEN", "").strip()

        if not account_id or not api_token:
            raise RuntimeError(
                "Cloudflare Account ID and API Token are required. "
                "Get both free at dash.cloudflare.com → AI → Workers AI → Use REST API."
            )

        url = f"https://api.cloudflare.com/client/v4/accounts/{account_id}/ai/run/{DEFAULT_MODEL}"
        headers = {
            "Authorization": f"Bearer {api_token}",
            "Content-Type": "application/json",
        }
        orient_hint = (
            "wide 16:9 landscape composition" if width > height
            else ("square 1:1 composition" if width == height else "vertical 9:16 portrait composition")
        )
        payload = {
            "prompt": f"{prompt}, {orient_hint}, cinematic lighting",
            "steps": 4,
        }

        logger.info("Cloudflare AI: generating with FLUX.1 Schnell (4 steps)...")

        def _call_and_save() -> str:
            resp = requests.post(url, headers=headers, json=payload, timeout=45)
            if not resp.ok:
                raise RuntimeError(f"Cloudflare HTTP {resp.status_code}: {resp.text[:250]}")

            data = resp.json()
            if not data.get("success"):
                raise RuntimeError(f"Cloudflare API error: {data.get('errors')}")

            b64_img = data.get("result", {}).get("image")
            if not b64_img:
                raise RuntimeError("Cloudflare returned no image data")

            raw_bytes = base64.b64decode(b64_img)
            img = Image.open(io.BytesIO(raw_bytes)).convert("RGB")
            fitted = ImageOps.fit(img, (width, height), method=Image.Resampling.LANCZOS)
            fitted.save(output_path, format="PNG")
            return output_path

        result = await asyncio.to_thread(_call_and_save)
        logger.info(f"Cloudflare AI: saved {width}x{height} PNG → {output_path}")
        return result

    def validate_config(self, config_data: dict) -> tuple[bool, str]:
        account_id = (
            get_user_conf("api_keys.cloudflare_account_id", config_data, "") or ""
        ).strip() or os.getenv("CLOUDFLARE_ACCOUNT_ID", "").strip()
        api_token = (
            get_user_conf("api_keys.cloudflare_api_token", config_data, "") or ""
        ).strip() or os.getenv("CLOUDFLARE_API_TOKEN", "").strip()
        if not account_id or not api_token:
            return (
                False,
                "Cloudflare Account ID and Workers AI API Token required (free at dash.cloudflare.com).",
            )
        return (True, "")
