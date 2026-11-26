"""
backends/image/fal_ai.py — Fal.ai Image Backend
=================================================
Fast paid image generation via Fal.ai SDK.
~$0.003/image, ~3s generation time.
"""

import logging
import os

import requests
import asyncio

from backends.base import ImageBackend
from core.utils import get_user_conf

logger = logging.getLogger("ghost.image.fal")


class FalAIBackend(ImageBackend):
    """Fal.ai — paid, fast cloud image generation (~$0.003/image)."""

    @property
    def name(self) -> str:
        return "Fal.ai"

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
        """
        Generate an image using Fal.ai API with per-user API key isolation.
        """
        import fal_client

        api_key = get_user_conf("api_keys.fal_ai", user_config, "")
        if not api_key:
            raise RuntimeError("Fal.ai API key not configured")

        model = get_user_conf("image.fal_model", user_config, "fal-ai/fast-sdxl")

        logger.info(f"Fal.ai: model={model}, size={width}x{height}")
        logger.debug(f"  Prompt: {prompt[:80]}…")

        try:
            def _generate():
                # Use per-request SyncClient if available to avoid mutating global os.environ
                if hasattr(fal_client, "SyncClient"):
                    client = fal_client.SyncClient(key=api_key)
                    return client.run(
                        model,
                        arguments={
                            "prompt": prompt,
                            "image_size": {"width": width, "height": height},
                        },
                    )
                os.environ["FAL_KEY"] = api_key
                return fal_client.run(
                    model,
                    arguments={
                        "prompt": prompt,
                        "image_size": {"width": width, "height": height},
                    },
                )

            result = await asyncio.to_thread(_generate)

            # Download the generated image
            image_url = result["images"][0]["url"]
            
            def _download():
                resp = requests.get(image_url, timeout=30)
                resp.raise_for_status()
                return resp
                
            response = await asyncio.to_thread(_download)

            with open(output_path, "wb") as f:
                f.write(response.content)

            logger.info(f"Fal.ai: saved → {output_path} ({len(response.content) / 1024:.1f} KB)")
            return output_path

        except Exception as exc:
            logger.error(f"Fal.ai failed: {exc}")
            raise RuntimeError(f"Fal.ai failed: {exc}") from exc

    def validate_config(self, config_data: dict) -> tuple[bool, str]:
        """Check that Fal.ai API key is configured."""
        api_key = get_user_conf("api_keys.fal_ai", config_data, "")
        if not api_key:
            return (False, "Fal.ai API key required. Get one at fal.ai")
        return (True, "")
