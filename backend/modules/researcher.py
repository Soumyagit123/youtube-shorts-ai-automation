"""
modules/researcher.py — Any-Niche Viral Outlier & Trending Topic Finder
=======================================================================
100% Free, CPU-only discovery across ANY niche or general viral trends.

Priority order:
  1. YouTube Data API v3 Outlier Multiplier (if user configured a free key)
  2. yt-dlp Zero-Key YouTube Shorts Outlier Scanner (100% free, no API key)
  3. Google Trends via pytrends (unfiltered for "Any", niche-aware otherwise)
  4. Dynamic Google News RSS + Reddit JSON (works for any niche keyword)
  5. Safe niche-specific preset / DEFAULT_TOPICS fallback

Exposes:
  - NICHE_PRESETS
  - find_viral_topic(user_config, past_topics, niche=None) -> dict (ResearchBrief)
  - find_trending_topic(user_config, niche=None) -> str
  - generate_quick_ideas(niche, user_config=None, count=4) -> list[str]
"""

import asyncio
import json
import os
import random
import re
from datetime import datetime, timedelta, timezone
from urllib.parse import quote_plus

import feedparser
import requests
from pytrends.request import TrendReq

from config import DEFAULT_TOPICS, GEMINI_MODEL, get_logger
from core.utils import get_user_conf
from modules.hook_scorer import classify_formula

log = get_logger("researcher")

YT_API_BASE = "https://www.googleapis.com/youtube/v3"

# ── Cross-Niche Presets (Search Queries, Subreddits & Quick Ideas) ────────────
NICHE_PRESETS: dict[str, dict] = {
    "Any": {
        "queries": ["viral facts", "mind blowing stories", "trending news today", "unbelievable true story"],
        "subreddits": ["todayilearned", "interestingasfuck", "Damnthatsinteresting"],
        "ideas": [
            "Why 90% of People Waste Their Morning Without Realizing It",
            "The Hidden Psychology Trick Stores Use to Make You Spend More",
            "3 Ancient Inventions Scientists Still Cannot Explain",
            "What Happens to Your Brain When You Quit Sugar for 14 Days",
        ],
    },
    "Finance": {
        "queries": ["personal finance tips", "money habits", "investing mistakes", "wealth psychology"],
        "subreddits": ["personalfinance", "investing", "FinancialPlanning"],
        "ideas": [
            "The 50/30/20 Money Rule Explained in 45 Seconds",
            "3 Silent Expenses Keeping Middle-Class Earners Broke",
            "How Compound Interest Turns Small Daily Savings Into Wealth",
            "Why Rich People Never Keep Too Much Cash in Savings",
        ],
    },
    "Fitness": {
        "queries": ["fitness myths", "fat loss science", "workout tips", "daily health habits"],
        "subreddits": ["Fitness", "bodyweightfitness", "nutrition"],
        "ideas": [
            "What Happens If You Walk 10,000 Steps Every Day for 30 Days",
            "3 Gym Mistakes That Kill Your Muscle Growth",
            "The 2-Minute Morning Stretch That Fixes Desk Posture",
            "Why Sleeping 6 Hours Destroys Your Fat Loss Progress",
        ],
    },
    "Psychology": {
        "queries": ["dark psychology facts", "human behavior tricks", "body language secrets", "cognitive biases"],
        "subreddits": ["psychology", "todayilearned", "socialskills"],
        "ideas": [
            "3 Psychological Tricks to Instantly Command Respect in Any Room",
            "The Spotlight Effect: Why Nobody Notices Your Mistakes",
            "How to Tell Someone Is Lying in Under 5 Seconds",
            "Why Your Brain Remembers Embarrassing Moments at 2 AM",
        ],
    },
    "History": {
        "queries": ["untold history facts", "ancient mysteries", "bizarre historical events", "lost civilizations"],
        "subreddits": ["history", "AskHistorians", "todayilearned"],
        "ideas": [
            "The Shortest War in History Lasted Only 38 Minutes",
            "How One Mistake Accidentally Started World War I",
            "The Lost Roman Concrete Recipe Scientists Just Rediscovered",
            "3 Bizarre Survival Tricks Used by Ancient Warriors",
        ],
    },
    "Motivation": {
        "queries": ["discipline habits", "self improvement mindset", "success routines", "overcoming procrastination"],
        "subreddits": ["GetDisciplined", "selfimprovement", "productivity"],
        "ideas": [
            "The 5-Second Rule That Kills Procrastination Instantly",
            "Why Motivation Always Fails (And What Builds Real Discipline)",
            "One Mindset Shift That Separates Top 1% Performers",
            "Stop Waiting for the Perfect Moment — Do This Instead",
        ],
    },
    "Travel": {
        "queries": ["hidden travel destinations", "budget travel hacks", "amazing places on earth", "travel secrets"],
        "subreddits": ["travel", "solotravel", "EarthPorn"],
        "ideas": [
            "3 Secret Places on Earth That Don't Feel Real",
            "The Airport Hack That Saves Hours Every Flight",
            "Why Japan's Streets Are Spotless Without Trash Cans",
            "Cheapest Countries You Can Visit on a Budget This Year",
        ],
    },
    "Cooking": {
        "queries": ["quick recipe hacks", "chef cooking secrets", "street food recipes", "kitchen tips"],
        "subreddits": ["Cooking", "foodhacks", "EatCheapAndHealthy"],
        "ideas": [
            "The 1-Ingredient Trick Chefs Use for Crispy Potatoes",
            "3 Cooking Mistakes Ruining Your Homemade Pasta",
            "How to Make Cafe-Style Iced Coffee in 60 Seconds",
            "Why You Should Never Wash Mushrooms Before Cooking",
        ],
    },
    "Gaming": {
        "queries": ["gaming secrets", "hidden game details", "esports moments", "upcoming games"],
        "subreddits": ["gaming", "pcgaming", "Games"],
        "ideas": [
            "5 Insane Hidden Details in GTA You Probably Missed",
            "The Impossible Speedrun Trick That Broke Gaming History",
            "Why Modern Games Feel Harder to Finish Than Classics",
            "3 Underrated Free Games Better Than AAA Titles",
        ],
    },
    "Tech": {
        "queries": ["AI tools", "tech gadgets", "future technology", "coding automation"],
        "subreddits": ["technology", "artificial", "gadgets"],
        "ideas": [
            "3 Free AI Tools Replacing Expensive Paid Software",
            "Why Developers Are Switching to Local AI on Laptops",
            "The Hidden Smartphone Feature Almost Nobody Uses",
            "How Quantum Chips Could Break Modern Encryption",
        ],
    },
}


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


def _resolve_niche_queries(niche: str | None, user_config: dict | None = None) -> tuple[str, list[str]]:
    """Resolve active niche label and search queries from request + user config."""
    active_niche = (niche or get_user_conf("pipeline.niche", user_config, "Any") or "Any").strip()
    if not active_niche:
        active_niche = "Any"

    # Match preset case-insensitively
    matched_preset = None
    for key, val in NICHE_PRESETS.items():
        if key.lower() == active_niche.lower():
            active_niche = key
            matched_preset = val
            break

    custom_keywords = get_user_conf("channel_voice.niche_keywords", user_config, [])
    if isinstance(custom_keywords, str):
        custom_keywords = [k.strip() for k in custom_keywords.split(",") if k.strip()]

    if matched_preset:
        queries = list(matched_preset["queries"])
        if active_niche == "Any" and custom_keywords:
            queries = custom_keywords + queries
    else:
        # Custom user-entered niche (e.g. "Stoicism", "Real Estate", "Cricket")
        queries = [
            f"{active_niche} viral facts",
            f"{active_niche} tips",
            f"{active_niche} secrets",
            active_niche,
        ]
        if custom_keywords:
            queries.extend(custom_keywords)

    return active_niche, queries


async def _fetch_youtube_outliers_api(
    api_key: str,
    queries: list[str],
    past_topics: list[str] | None = None,
) -> dict | None:
    """Search YouTube Data API v3 for recent high-multiplier outliers."""
    if not api_key:
        return None

    query = random.choice(queries)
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
        video_ids = [it["id"]["videoId"] for it in items if it.get("id", {}).get("videoId")]
        if not video_ids:
            return None

        vid_resp = requests.get(
            f"{YT_API_BASE}/videos",
            params={"part": "snippet,statistics", "id": ",".join(video_ids), "key": api_key},
            timeout=15,
        )
        vid_resp.raise_for_status()
        videos = vid_resp.json().get("items", [])

        channel_ids = list({v["snippet"]["channelId"] for v in videos if v.get("snippet", {}).get("channelId")})
        ch_resp = requests.get(
            f"{YT_API_BASE}/channels",
            params={"part": "statistics", "id": ",".join(channel_ids), "key": api_key},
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
        strong = [s for s in scored if s["outlier_score"] >= 3.0]
        return strong[0] if strong else scored[0]

    try:
        result = await asyncio.to_thread(_run_yt_search)
        if result:
            log.info(
                f"YouTube API Outlier → {result['topic']!r} "
                f"({result['views']:,} views, {result['outlier_score']}x)"
            )
        return result
    except Exception as exc:
        log.warning(f"YouTube API Outlier unavailable ({exc}) — falling back to yt-dlp")
        return None


async def _fetch_ytdlp_outliers(
    queries: list[str],
    past_topics: list[str] | None = None,
) -> dict | None:
    """
    100% Free, Zero-API-Key YouTube Shorts Outlier Discovery via yt-dlp.
    Searches recent Shorts/videos for the niche, computes the median view count
    of the result batch, and picks the strongest non-duplicate viral outlier.
    """
    try:
        import yt_dlp
    except ImportError:
        log.debug("yt-dlp not installed — skipping zero-key YouTube outlier scan")
        return None

    query = random.choice(queries)
    search_expr = f"ytsearch12:{query} shorts"

    def _run_ytdlp() -> dict | None:
        ydl_opts = {
            "extract_flat": True,
            "quiet": True,
            "no_warnings": True,
            "skip_download": True,
            "socket_timeout": 12,
        }
        with yt_dlp.YoutubeDL(ydl_opts) as ydl:
            info = ydl.extract_info(search_expr, download=False)
        entries = (info or {}).get("entries") or []
        if not entries:
            return None

        views_list = [int(e.get("view_count") or 0) for e in entries if e and e.get("view_count")]
        views_list.sort()
        median_views = float(views_list[len(views_list) // 2]) if views_list else 10000.0
        median_views = max(median_views, 1000.0)

        scored: list[dict] = []
        for e in entries:
            if not e:
                continue
            title = (e.get("title") or "").strip()
            if not title or len(title) < 8 or _is_duplicate_topic(title, past_topics):
                continue
            views = int(e.get("view_count") or 0)
            multiplier = compute_outlier_score(views, median_views)
            scored.append({
                "topic": title,
                "reference_title": title,
                "views": views,
                "outlier_score": multiplier,
                "source": "ytdlp_outlier",
                "blueprint_pattern": f"Viral {multiplier}x Shorts outlier for '{query}' ({views:,} views)",
            })

        if not scored:
            return None
        scored.sort(key=lambda x: (x["outlier_score"], x["views"]), reverse=True)
        # Pick from top 3 to keep variety across consecutive runs
        top_pool = scored[:3]
        return random.choice(top_pool)

    try:
        result = await asyncio.to_thread(_run_ytdlp)
        if result:
            log.info(
                f"yt-dlp Viral Outlier → {result['topic']!r} "
                f"({result['views']:,} views, {result['outlier_score']}x)"
            )
        return result
    except Exception as exc:
        log.warning(f"yt-dlp outlier scan failed ({exc}) — falling back to Trends/RSS")
        return None


async def _fetch_from_pytrends(niche: str, queries: list[str]) -> str | None:
    """Fetch trending search query from Google Trends for any niche (or global)."""
    try:
        def _query():
            log.debug(f"Querying Google Trends (niche={niche!r}) …")
            pytrends = TrendReq(hl="en-US", tz=330)
            if niche == "Any":
                trending_df = pytrends.trending_searches(pn="united_states")
                candidates = [str(t).strip() for t in trending_df[0].tolist() if str(t).strip()]
                if candidates:
                    return random.choice(candidates[:8])

            seed = queries[0] if queries else niche
            pytrends.build_payload([seed], cat=0, timeframe="now 7-d")
            related = pytrends.related_queries()
            rising = related.get(seed, {}).get("rising")
            if rising is not None and not rising.empty:
                return str(rising.iloc[0]["query"]).strip()
            top_q = related.get(seed, {}).get("top")
            if top_q is not None and not top_q.empty:
                return str(top_q.iloc[0]["query"]).strip()
            return None

        chosen = await asyncio.to_thread(_query)
        if chosen:
            log.info(f"pytrends → chosen topic: {chosen!r}")
            return chosen
    except Exception as exc:
        log.debug(f"pytrends unavailable ({exc}) — falling back to RSS/Reddit")
    return None


async def _fetch_from_niche_rss_and_reddit(
    niche: str,
    queries: list[str],
    past_topics: list[str] | None = None,
) -> str | None:
    """Fetch trending headlines from Google News RSS + Reddit JSON for ANY niche."""
    def _parse_all() -> list[str]:
        headlines: list[str] = []
        # 1. Dynamic Google News RSS for the niche
        search_q = quote_plus(queries[0] if niche != "Any" else "viral trending")
        rss_url = f"https://news.google.com/rss/search?q={search_q}&hl=en-US&gl=US&ceid=US:en"
        try:
            feed = feedparser.parse(rss_url)
            for entry in feed.entries[:12]:
                title = (entry.get("title") or "").split(" - ")[0].strip()
                if title and len(title) >= 12 and not _is_duplicate_topic(title, past_topics):
                    headlines.append(title)
        except Exception as exc:
            log.debug(f"Google News RSS error: {exc}")

        # 2. Reddit public JSON for preset niche subreddits
        preset = NICHE_PRESETS.get(niche)
        if preset and preset.get("subreddits"):
            sub = random.choice(preset["subreddits"])
            try:
                resp = requests.get(
                    f"https://www.reddit.com/r/{sub}/top.json?t=week&limit=10",
                    headers={"User-Agent": "YTShortCreatorAI/3.1 (researcher)"},
                    timeout=10,
                )
                if resp.ok:
                    children = resp.json().get("data", {}).get("children", [])
                    for item in children:
                        title = (item.get("data", {}).get("title") or "").strip()
                        # Strip common TIL prefix
                        title = re.sub(r"^TIL\s+(that\s+)?", "", title, flags=re.IGNORECASE).strip()
                        if 15 <= len(title) <= 120 and not _is_duplicate_topic(title, past_topics):
                            headlines.append(title)
            except Exception as exc:
                log.debug(f"Reddit JSON error ({sub}): {exc}")

        return headlines

    headlines = await asyncio.to_thread(_parse_all)
    if headlines:
        chosen = random.choice(headlines[:10])
        log.info(f"Niche RSS/Reddit ({niche}) → chosen topic: {chosen!r}")
        return chosen
    return None


async def find_viral_topic(
    user_config: dict | None = None,
    past_topics: list[str] | None = None,
    niche: str | None = None,
) -> dict:
    """
    Returns a rich ResearchBrief dict for ANY niche:
      {
        "topic": str,
        "reference_title": str,
        "outlier_score": float,
        "source": "youtube_outlier" | "ytdlp_outlier" | "pytrends" | "niche_rss" | "default",
        "niche": str,
        "blueprint_pattern": str,
      }
    """
    active_niche, queries = _resolve_niche_queries(niche, user_config)
    yt_key = (
        get_user_conf("api_keys.youtube_data", user_config, "").strip()
        or os.getenv("YOUTUBE_API_KEY", "").strip()
    )

    def _with_formula(brief: dict) -> dict:
        formula, _ = classify_formula(brief.get("reference_title") or brief.get("topic") or "")
        brief["hook_formula"] = formula
        return brief

    # 1. Try YouTube Data API v3 Outlier (if key is present)
    outlier = await _fetch_youtube_outliers_api(yt_key, queries, past_topics=past_topics)
    if outlier:
        outlier["niche"] = active_niche
        return _with_formula(outlier)

    # 2. Try Free Zero-Key yt-dlp YouTube Shorts Outlier Scanner
    ytdlp_outlier = await _fetch_ytdlp_outliers(queries, past_topics=past_topics)
    if ytdlp_outlier:
        ytdlp_outlier["niche"] = active_niche
        return _with_formula(ytdlp_outlier)

    # 3. Try Google Trends
    trend = await _fetch_from_pytrends(active_niche, queries)
    if trend and not _is_duplicate_topic(trend, past_topics):
        return _with_formula({
            "topic": trend,
            "reference_title": trend,
            "outlier_score": 2.0,
            "source": "pytrends",
            "niche": active_niche,
            "blueprint_pattern": f"Real-time rising search trend ({active_niche})",
        })

    # 4. Try Dynamic Niche RSS + Reddit
    rss_topic = await _fetch_from_niche_rss_and_reddit(active_niche, queries, past_topics=past_topics)
    if rss_topic:
        return _with_formula({
            "topic": rss_topic,
            "reference_title": rss_topic,
            "outlier_score": 1.6,
            "source": "niche_rss",
            "niche": active_niche,
            "blueprint_pattern": f"Trending {active_niche} story",
        })

    # 5. Safe preset fallback
    preset = NICHE_PRESETS.get(active_niche)
    pool = preset["ideas"] if preset else DEFAULT_TOPICS
    non_dup = [t for t in pool if not _is_duplicate_topic(t, past_topics)]
    fallback = random.choice(non_dup or pool)
    log.warning(f"All live sources unavailable — using {active_niche} fallback topic: {fallback!r}")
    return _with_formula({
        "topic": fallback,
        "reference_title": fallback,
        "outlier_score": 1.0,
        "source": "default",
        "niche": active_niche,
        "blueprint_pattern": f"Evergreen viral {active_niche} hook",
    })


async def find_trending_topic(user_config: dict | None = None, niche: str | None = None) -> str:
    """Backwards-compatible entry point returning just the topic string."""
    brief = await find_viral_topic(user_config=user_config, niche=niche)
    return brief["topic"]


async def generate_quick_ideas(
    niche: str = "Any",
    user_config: dict | None = None,
    count: int = 4,
) -> list[str]:
    """
    Generate fresh viral topic ideas for any niche using Gemini free tier,
    falling back immediately to curated presets if Gemini is unavailable.
    """
    active_niche, _ = _resolve_niche_queries(niche, user_config)
    api_key = get_user_conf("api_keys.gemini", user_config, "").strip() or os.getenv("GEMINI_API_KEY", "").strip()
    model_name = get_user_conf("pipeline.gemini_model", user_config, GEMINI_MODEL)

    if api_key:
        try:
            from google import genai
            from google.genai import types

            client = genai.Client(api_key=api_key)
            niche_prompt = "any high-retention viral niche (psychology, history, money, health, science, culture)" if active_niche == "Any" else f"the '{active_niche}' niche"
            prompt = (
                f"Generate {count} fresh, curiosity-driven viral YouTube video topic ideas for {niche_prompt}. "
                f"Each idea must be concise (under 65 characters), punchy, and scroll-stopping. "
                f"Output ONLY a valid JSON array of {count} strings. No markdown."
            )

            def _call():
                return client.models.generate_content(
                    model=model_name,
                    contents=prompt,
                    config=types.GenerateContentConfig(temperature=1.0),
                )

            resp = await asyncio.to_thread(_call)
            raw = re.sub(r"```(?:json)?", "", resp.text or "").replace("```", "").strip()
            start = raw.find("[")
            end = raw.rfind("]")
            if start != -1 and end != -1:
                ideas = json.loads(raw[start:end + 1])
                cleaned = [str(i).strip() for i in ideas if str(i).strip()][:count]
                if cleaned:
                    return cleaned
        except Exception as exc:
            log.warning(f"Gemini quick ideas fallback ({exc})")

    preset = NICHE_PRESETS.get(active_niche)
    if preset:
        return list(preset["ideas"])[:count]
    return [
        f"3 Secrets About {active_niche} Almost Nobody Knows",
        f"The Biggest {active_niche} Mistake Beginners Make",
        f"How {active_niche} Changed Everything in 60 Seconds",
        f"1 Simple {active_niche} Trick That Actually Works",
    ][:count]


if __name__ == "__main__":
    print(f"\n🔥 Viral brief: {asyncio.run(find_viral_topic(niche='History'))}")
