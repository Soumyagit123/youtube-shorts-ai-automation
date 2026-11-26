"""
backends/image/gemini_imagen.py — Gemini Image Generation Backend
==================================================================
Supports both Gemini native image generation (Nano Banana models)
and Imagen models via the Gemini API.

Nano Banana models use generate_content with IMAGE response modality.
Imagen models use generate_images API.

Reuses the same GEMINI_API_KEY — zero extra setup.
"""

import asyncio
import logging
import os

from backends.base import ImageBackend
from core.utils import get_user_conf

logger = logging.getLogger("ghost.image.gemini")

# Available Gemini image models (from ListModels API)
GEMINI_IMAGE_MODELS = {
    "nano_banana":     "gemini-2.5-flash-image",
    "nano_banana_pro": "nano-banana-pro-preview",
    "gemini_3_pro":    "gemini-3-pro-image-preview",
    "gemini_3_flash":  "gemini-3.1-flash-image-preview",
    "imagen_4":        "imagen-4.0-generate-001",
    "imagen_4_fast":   "imagen-4.0-fast-generate-001",
    "imagen_4_ultra":  "imagen-4.0-ultra-generate-001",
}


class GeminiImagenBackend(ImageBackend):
    """Gemini image generation — Nano Banana + Imagen models, uses your Gemini key."""

    @property
    def name(self) -> str:
        return "Gemini Image Gen"

    @property
    def requires_key(self) -> bool:
        return True

    @property
    def is_local(self) -> bool:
        return False

    def _get_model(self, user_config: dict | None = None) -> str:
        """Get the configured model name, resolving aliases."""
        model_key = get_user_conf("image.gemini_image_model", user_config, "nano_banana")
        if model_key in GEMINI_IMAGE_MODELS:
            return GEMINI_IMAGE_MODELS[model_key]
        return model_key

    async def generate(
        self,
        prompt: str,
        output_path: str,
        width: int,
        height: int,
        user_config: dict | None = None,
    ) -> str:
        """
        Generate an image using Gemini API.
        """
        from google import genai
        from google.genai import types

        api_key = get_user_conf("api_keys.gemini", user_config, "").strip() or os.getenv("GEMINI_API_KEY", "").strip()
        if not api_key:
            raise RuntimeError("Gemini API key not configured")

        model = self._get_model(user_config)
        logger.info(f"Gemini Image: model={model}")
        logger.debug(f"  Prompt: {prompt[:80]}…")

        try:
            client = genai.Client(api_key=api_key)

            # Imagen models use generate_images API
            if "imagen" in model.lower():
                return await self._generate_imagen(client, types, model, prompt, output_path, width, height)
            else:
                # Nano Banana / Gemini models use generate_content with IMAGE modality
                return await self._generate_native(client, types, model, prompt, output_path)

        except Exception as exc:
            error_msg = str(exc)
            if "ResourceExhausted" in error_msg or "quota" in error_msg.lower():
                logger.warning("Gemini image quota exceeded!")
            logger.error(f"Gemini image gen failed: {exc}")
            raise RuntimeError(f"Gemini image gen failed: {exc}") from exc

    async def _generate_native(self, client, types, model: str, prompt: str, output_path: str) -> str:
        """Generate using Gemini native image generation (Nano Banana models)."""
        def _call():
            return client.models.generate_content(
                model=model,
                contents=f"{prompt}. Vertical 9:16 portrait composition.",
                config=types.GenerateContentConfig(
                    response_modalities=["IMAGE", "TEXT"],
                ),
            )

        response = await asyncio.to_thread(_call)

        if not response.candidates or not response.candidates[0].content.parts:
            raise RuntimeError("Gemini returned no image in response")

        for part in response.candidates[0].content.parts:
            if hasattr(part, "inline_data") and part.inline_data:
                image_bytes = part.inline_data.data
                with open(output_path, "wb") as f:
                    f.write(image_bytes)
                logger.info(f"Gemini native: saved → {output_path} ({len(image_bytes) / 1024:.1f} KB)")
                return output_path

        raise RuntimeError("Gemini response did not contain an image")

    async def _generate_imagen(self, client, types, model: str, prompt: str,
                                output_path: str, width: int, height: int) -> str:
        """Generate using Imagen models (generate_images API)."""
        if width < height:
            aspect_ratio = "9:16"
        elif width > height:
            aspect_ratio = "16:9"
        else:
            aspect_ratio = "1:1"

        def _call():
            return client.models.generate_images(
                model=model,
                prompt=prompt,
                config=types.GenerateImagesConfig(
                    number_of_images=1,
                    aspect_ratio=aspect_ratio,
                ),
            )

        response = await asyncio.to_thread(_call)

        if not response.generated_images:
            raise RuntimeError("Imagen returned no images")

        image = response.generated_images[0].image
        with open(output_path, "wb") as f:
            f.write(image.image_bytes)

        logger.info(f"Imagen: saved → {output_path}")
        return output_path

    def validate_config(self, config_data: dict) -> tuple[bool, str]:
        """Check that Gemini API key is configured."""
        api_key = get_user_conf("api_keys.gemini", config_data, "")
        if not api_key:
            return (False, "Gemini API key required. Get one at aistudio.google.com")
        return (True, "")
