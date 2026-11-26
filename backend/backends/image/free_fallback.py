"""
backends/image/free_fallback.py — 100% Free ($0) Visual Fallback
=================================================================
Used when a free AI image provider is unavailable. Never calls paid APIs.
  1. Queries Wikimedia Commons public API (zero key, rock-solid uptime) for a
     high-res photo matching scene keywords and fits it to 1080x1920 PNG.
  2. If offline, renders a clean dark cyberpunk gradient card with Pillow.
"""

import asyncio
import io
import logging
import random
import re

import requests
from PIL import Image, ImageDraw, ImageOps

logger = logging.getLogger("image_gen")

STOP_WORDS = {
    "a", "an", "the", "with", "and", "or", "in", "on", "of", "to", "for",
    "cinematic", "vertical", "photorealistic", "dramatic", "lighting", "8k",
    "scene", "ultra", "realistic", "high", "quality", "detailed", "shot",
    "looking", "showing", "background", "foreground", "style", "portrait",
}


def _extract_query(prompt: str) -> str:
    words = re.findall(r"[a-zA-Z]{3,}", prompt.lower())
    chosen = [w for w in words if w not in STOP_WORDS][:3]
    return " ".join(chosen) if chosen else "technology computer"


async def generate_free_fallback_image(prompt: str, output_path: str, width: int = 1080, height: int = 1920) -> str:
    query = _extract_query(prompt)
    headers = {"User-Agent": "YTShortCreatorAI/3.0 (https://github.com/yt-short-creator)"}

    try:
        def _fetch_wikimedia() -> str:
            resp = requests.get(
                "https://commons.wikimedia.org/w/api.php",
                params={
                    "action": "query",
                    "generator": "search",
                    "gsrsearch": f"{query} filetype:bitmap",
                    "gsrnamespace": 6,
                    "gsrlimit": 5,
                    "prop": "imageinfo",
                    "iiprop": "url",
                    "iiurlwidth": 1200,
                    "format": "json",
                },
                headers=headers,
                timeout=15,
            )
            resp.raise_for_status()
            pages = list((resp.json().get("query", {}).get("pages", {}) or {}).values())
            urls = []
            for p in pages:
                info = (p.get("imageinfo") or [{}])[0]
                u = info.get("thumburl") or info.get("url")
                if u and not u.lower().endswith((".svg", ".tif", ".tiff", ".pdf")):
                    urls.append(u)
            if not urls:
                raise RuntimeError("No matching Wikimedia images found")

            img_resp = requests.get(random.choice(urls), headers=headers, timeout=20)
            img_resp.raise_for_status()
            img = Image.open(io.BytesIO(img_resp.content)).convert("RGB")
            fitted = ImageOps.fit(img, (width, height), method=Image.Resampling.LANCZOS)
            fitted.save(output_path, format="PNG")
            return output_path

        result = await asyncio.to_thread(_fetch_wikimedia)
        logger.info(f"Free Wikimedia visual ({query}) saved → {output_path}")
        return result
    except Exception as exc:
        logger.warning(f"Wikimedia fallback skipped ({exc}) — rendering local Pillow backdrop")

        def _render_backdrop() -> str:
            img = Image.new("RGB", (width, height), (8, 12, 28))
            draw = ImageDraw.Draw(img)
            r1, g1, b1 = random.choice([(10, 25, 60), (25, 10, 55), (8, 40, 48)])
            r2, g2, b2 = (4, 6, 14)
            for y in range(height):
                t = y / max(height - 1, 1)
                draw.line(
                    [(0, y), (width, y)],
                    fill=(int(r1 * (1 - t) + r2 * t), int(g1 * (1 - t) + g2 * t), int(b1 * (1 - t) + b2 * t)),
                )
            img.save(output_path, format="PNG")
            return output_path

        return await asyncio.to_thread(_render_backdrop)
