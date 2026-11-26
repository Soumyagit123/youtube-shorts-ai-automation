"""
modules/researcher.py — Outlier Virality & Trending Topic Finder
================================================================
Priority order:
  1. YouTube Data API v3 Outlier Multiplier (views ÷ channel median >= 3x)
     in the user's channel_voice.niche_keywords, deduplicated against past video_jobs
  2. Google Trends via pytrends (real-time top queries)
  3. RSS feeds fallback (TechCrunch, The Verge, Ars Technica, VentureBeat, Wired)
  4. Safe DEFAULT_TOPICS fallback

Exposes:
  - find_viral_topic(user_config, past_topics) -> dict (ResearchBrief)
  - find_trending_topic(user_config) -> str (backwards-compatible)
"""

import asyncio
import os
import random
import statistics
from datetime import datetime, timedelta, timezone

import feedparser
import requests
from pytrends.request import TrendReq

from config import get_logger, DEFAULT_TOPICS
from core.utils import get_user_conf

log = get_logger("researcher")

# ── RSS Feed URLs (AI/Tech) ────────────────────────────────────────────────────
RSS_FEEDS = [
    "https://techcrunch.com/feed/",
    "https://www.theverge.com/rss/index.xml",
    "https://feeds.arstechnica.com/arstechnica/technology-lab",
    "https://venturebeat.com/feed/",
    "https://www.wired.com/feed/rss",
]

AI_KEYWORDS = [
    "ai", "artificial intelligence", "machine learning", "deep learning",
    "gpt", "llm", "robot", "automation", "neural", "tech", "openai",
    "google", "microsoft", "nvidia", "chip", "quantum", "model", "agent",
    "gemini", "claude", "youtube", "creator",
]

YT_API_BASE = "https://www.googleapis.com/youtube/v3"


def _is_ai_tech(text: str, extra_keywords: list[str] | None = None) -> bool:
    """Return True if text contains at least one niche/AI keyword."""
    lower = text.lower()
    keywords = list(AI_KEYWORDS)
    if extra_keywords:
        keywords.extend([k.lower().strip() for k in extra_keywords if k.strip()])
    return any(kw in lower for kw in keywords)


def compute_outlier_score(video_views: int, channel_median_views: float) -> float:
    """Calculate outlier multiplier (video views divided by channel median)."""
    if channel_median_views <= 0:
        return 1.0
    return round(video_views / channel_median_views, 2)


def _is_duplicate_topic(candidate: str, past_topics: list[str] | None) -> bool:
    """Fuzzy check to avoid repeating topics already covered in video_jobs."""
    if not past_topics:
        return False
    cand_words = {w for w in candidate.lower().split() if len(w) > 3}
    if not cand_words:
        return False
    for old in past_topics:
        old_words = {w for w in old.lower().split() if len(w) > 3}
        if not old_words:
            continue
        overlap = len(cand_words & old_words) / max(len(cand_words), 1)
        if overlap >= 0.6:
            return True
    return False


async def _fetch_youtube_outliers(
    api_key: str,
    niche_keywords: list[str],
    past_topics: list[str] | None = None,
) -> dict | None:
    """
    Search YouTube Data API v3 for recent videos in the user's niche,
    score each by outlier multiplier (views / channel median), and return
    the highest-scoring non-duplicate outlier.
    """
    if not api_key:
        return None

    query = random.choice(niche_keywords) if niche_keywords else "AI tools for creators"
    published_after = (datetime.now(timezone.utc) - timedelta(days=30)).isoformat()

    def _run_yt_search() -> dict | None:
        search_resp = requests.get(
            f"{YT_API_BASE}/search",
            params={
                "part": "snippet",
                "q": query,
                "type": "video",
                "order": "viewCount",
                "publishedAfter": published_after,
                "maxResults": 12,
                "key": api_key,
            },
            timeout=15,
        )
        search_resp.raise_for_status()
        items = search_resp.json().get("items", [])
        if not items:
            return None

        video_ids = [it["id"]["videoId"] for it in items if it.get("id", {}).get("videoId")]
        if not video_ids:
            return None

        vid_resp = requests.get(
            f"{YT_API_BASE}/videos",
            params={
                "part": "snippet,statistics",
                "id": ",".join(video_ids),
                "key": api_key,
            },
            timeout=15,
        )
        vid_resp.raise_for_status()
        videos = vid_resp.json().get("items", [])

        # Fetch channel statistics to approximate per-channel baseline (avg views per video)
        channel_ids = list({v["snippet"]["channelId"] for v in videos if v.get("snippet", {}).get("channelId")})
        ch_resp = requests.get(
            f"{YT_API_BASE}/channels",
            params={
                "part": "statistics",
                "id": ",".join(channel_ids),
                "key": api_key,
            },
            timeout=15,
        )
        ch_resp.raise_for_status()
        channel_baselines: dict[str, float] = {}
        for ch in ch_resp.json().get("items", []):
            stats = ch.get("statistics", {})
            total_views = int(stats.get("viewCount", 0) or 0)
            video_count = max(int(stats.get("videoCount", 1) or 1), 1)
            channel_baselines[ch["id"]] = max(total_views / video_count, 1000.0)

        scored: list[dict] = []
        for v in videos:
            title = v.get("snippet", {}).get("title", "").strip()
            if not title or _is_duplicate_topic(title, past_topics):
                continue
            views = int(v.get("statistics", {}).get("viewCount", 0) or 0)
            ch_id = v.get("snippet", {}).get("channelId", "")
            baseline = channel_baselines.get(ch_id, 10000.0)
            multiplier = compute_outlier_score(views, baseline)
            scored.append({
                "topic": title,
                "reference_title": title,
                "views": views,
                "outlier_score": multiplier,
                "source": "youtube_outlier",
                "blueprint_pattern": f"High-performing {multiplier}x outlier in '{query}' niche",
            })

        if not scored:
            return None

        scored.sort(key=lambda x: x["outlier_score"], reverse=True)
        # Prefer >= 3.0x outliers, otherwise take the top performer
        strong = [s for s in scored if s["outlier_score"] >= 3.0]
        return strong[0] if strong else scored[0]

    try:
        result = await asyncio.to_thread(_run_yt_search)
        if result:
            log.info(
                f"YouTube Outlier → {result['topic']!r} "
                f"({result['views']:,} views, {result['outlier_score']}x outlier)"
            )
        return result
    except Exception as exc:
        log.warning(f"YouTube Outlier API unavailable ({exc}) — falling back to trends/RSS")
        return None


async def _fetch_from_pytrends(niche_keywords: list[str] | None = None) -> str | None:
    """Fetch the top trending AI/Tech search query from Google Trends."""
    try:
        def _query():
            log.debug("Querying Google Trends …")
            pytrends = TrendReq(hl="en-US", tz=330)
            trending_df = pytrends.trending_searches(pn="united_states")
            candidates = trending_df[0].tolist()
            ai_topics = [t for t in candidates if _is_ai_tech(t, niche_keywords)]
            if ai_topics:
                return ai_topics[0]

            seed = niche_keywords[0] if niche_keywords else "artificial intelligence"
            pytrends.build_payload([seed], cat=0, timeframe="now 1-d")
            related = pytrends.related_queries()
            top_queries = related.get(seed, {}).get("top")
            if top_queries is not None and not top_queries.empty:
                return top_queries.iloc[0]["query"]
            return None

        chosen = await asyncio.to_thread(_query)
        if chosen:
            log.info(f"pytrends → chosen topic: {chosen!r}")
            return chosen
    except Exception as exc:
        log.debug(f"pytrends unavailable ({exc}) — falling back to RSS silently")
    return None


async def _fetch_from_rss(
    niche_keywords: list[str] | None = None,
    past_topics: list[str] | None = None,
) -> str | None:
    """Scrape RSS feeds and return the most relevant non-duplicate AI/Tech headline."""
    log.debug("Fetching from RSS feeds …")

    def _parse_all():
        headlines: list[str] = []
        for url in RSS_FEEDS:
            try:
                feed = feedparser.parse(url)
                for entry in feed.entries[:10]:
                    title = entry.get("title", "").strip()
                    if title and _is_ai_tech(title, niche_keywords) and not _is_duplicate_topic(title, past_topics):
                        headlines.append(title)
            except Exception as exc:
                log.warning(f"RSS parse error ({url}): {exc}")
        return headlines

    headlines = await asyncio.to_thread(_parse_all)
    if headlines:
        chosen = random.choice(headlines)
        log.info(f"RSS → chosen topic: {chosen!r}")
        return chosen
    return None


async def find_viral_topic(
    user_config: dict | None = None,
    past_topics: list[str] | None = None,
) -> dict:
    """
    Returns a rich ResearchBrief dict:
      {
        "topic": str,
        "reference_title": str,
        "outlier_score": float,
        "source": "youtube_outlier" | "pytrends" | "rss" | "default",
        "blueprint_pattern": str,
      }
    """
    yt_key = (
        get_user_conf("api_keys.youtube_data", user_config, "").strip()
        or os.getenv("YOUTUBE_API_KEY", "").strip()
    )
    niche_keywords = get_user_conf("channel_voice.niche_keywords", user_config, [])
    if isinstance(niche_keywords, str):
        niche_keywords = [k.strip() for k in niche_keywords.split(",") if k.strip()]

    # 1. Try YouTube Outlier Detection
    outlier = await _fetch_youtube_outliers(yt_key, niche_keywords, past_topics=past_topics)
    if outlier:
        return outlier

    # 2. Try Google Trends
    trend = await _fetch_from_pytrends(niche_keywords)
    if trend and not _is_duplicate_topic(trend, past_topics):
        return {
            "topic": trend,
            "reference_title": trend,
            "outlier_score": 2.0,
            "source": "pytrends",
            "blueprint_pattern": "Real-time rising search trend",
        }

    # 3. Try RSS Feeds
    rss_topic = await _fetch_from_rss(niche_keywords, past_topics=past_topics)
    if rss_topic:
        return {
            "topic": rss_topic,
            "reference_title": rss_topic,
            "outlier_score": 1.5,
            "source": "rss",
            "blueprint_pattern": "Breaking AI/Tech news headline",
        }

    # 4. Safe fallback
    fallback = random.choice(DEFAULT_TOPICS)
    log.warning(f"All sources failed — using random default topic: {fallback!r}")
    return {
        "topic": fallback,
        "reference_title": fallback,
        "outlier_score": 1.0,
        "source": "default",
        "blueprint_pattern": "Evergreen viral tech hook",
    }


async def find_trending_topic(user_config: dict | None = None) -> str:
    """Backwards-compatible entry point returning just the topic string."""
    brief = await find_viral_topic(user_config=user_config)
    return brief["topic"]


if __name__ == "__main__":
    print(f"\n🔥 Viral brief: {asyncio.run(find_viral_topic())}")
