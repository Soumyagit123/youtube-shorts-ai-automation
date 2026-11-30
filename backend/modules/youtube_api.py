"""
modules/youtube_api.py — YouTube Data API v3 OAuth, Upload, Comments & Analytics
===============================================================================
Zero-extra-dependency (uses `requests`) multi-tenant YouTube integration:
  - Per-user OAuth2 consent URL + token exchange + automatic access_token refresh
  - Resumable MP4 upload (title, description, tags, privacyStatus, optional publishAt)
  - Live Video Analytics sync (views, likes, comments)
  - Comment fetching & posting replies
"""

import asyncio
import json
import os
import time
from pathlib import Path
from urllib.parse import urlencode

import requests

from config import get_logger
from core.utils import get_user_conf

log = get_logger("youtube_api")

GOOGLE_AUTH_URL = "https://accounts.google.com/o/oauth2/v2/auth"
GOOGLE_TOKEN_URL = "https://oauth2.googleapis.com/token"
YT_API_BASE = "https://www.googleapis.com/youtube/v3"
YT_UPLOAD_URL = "https://www.googleapis.com/upload/youtube/v3/videos"

SCOPES = [
    "https://www.googleapis.com/auth/youtube.upload",
    "https://www.googleapis.com/auth/youtube.readonly",
    "https://www.googleapis.com/auth/youtube.force-ssl",
]


def _get_oauth_client(user_config: dict | None = None) -> tuple[str, str]:
    client_id = (
        get_user_conf("api_keys.youtube_client_id", user_config, "").strip()
        or os.getenv("YOUTUBE_CLIENT_ID", "").strip()
    )
    client_secret = (
        get_user_conf("api_keys.youtube_client_secret", user_config, "").strip()
        or os.getenv("YOUTUBE_CLIENT_SECRET", "").strip()
    )
    return client_id, client_secret


def build_auth_url(
    state: str,
    redirect_uri: str,
    user_config: dict | None = None,
) -> str:
    """Build the Google OAuth2 consent URL for connecting a user's YouTube channel."""
    client_id, _ = _get_oauth_client(user_config)
    if not client_id:
        raise ValueError(
            "YouTube OAuth Client ID not configured. Add YOUTUBE_CLIENT_ID in backend/.env or Settings."
        )
    params = {
        "client_id": client_id,
        "redirect_uri": redirect_uri,
        "response_type": "code",
        "scope": " ".join(SCOPES),
        "access_type": "offline",
        "prompt": "consent",
        "state": state,
    }
    return f"{GOOGLE_AUTH_URL}?{urlencode(params)}"


async def exchange_code_for_tokens(
    code: str,
    redirect_uri: str,
    user_config: dict | None = None,
) -> dict:
    """Exchange OAuth authorization code for access + refresh tokens and fetch channel info."""
    client_id, client_secret = _get_oauth_client(user_config)
    if not client_id or not client_secret:
        raise ValueError("YouTube OAuth Client ID and Client Secret are required.")

    def _exchange() -> dict:
        resp = requests.post(
            GOOGLE_TOKEN_URL,
            data={
                "code": code,
                "client_id": client_id,
                "client_secret": client_secret,
                "redirect_uri": redirect_uri,
                "grant_type": "authorization_code",
            },
            timeout=20,
        )
        resp.raise_for_status()
        tokens = resp.json()
        tokens["expires_at"] = int(time.time()) + int(tokens.get("expires_in", 3500))

        # Fetch connected channel name & ID
        ch_resp = requests.get(
            f"{YT_API_BASE}/channels",
            params={"part": "snippet,statistics", "mine": "true"},
            headers={"Authorization": f"Bearer {tokens['access_token']}"},
            timeout=15,
        )
        if ch_resp.ok and ch_resp.json().get("items"):
            ch = ch_resp.json()["items"][0]
            tokens["channel_id"] = ch.get("id", "")
            tokens["channel_title"] = ch.get("snippet", {}).get("title", "Connected Channel")
        return tokens

    return await asyncio.to_thread(_exchange)


async def get_valid_access_token(user_config: dict | None) -> str:
    """Return a valid OAuth access_token, refreshing via refresh_token if expired."""
    oauth = get_user_conf("youtube_oauth", user_config, {}) or {}
    access_token = oauth.get("access_token", "")
    refresh_token = oauth.get("refresh_token", "")
    expires_at = int(oauth.get("expires_at", 0) or 0)

    if access_token and time.time() < expires_at - 120:
        return access_token

    if not refresh_token:
        raise RuntimeError("YouTube OAuth not connected (missing refresh_token).")

    client_id, client_secret = _get_oauth_client(user_config)
    if not client_id or not client_secret:
        raise RuntimeError("YouTube OAuth Client ID/Secret missing for token refresh.")

    def _refresh() -> str:
        resp = requests.post(
            GOOGLE_TOKEN_URL,
            data={
                "client_id": client_id,
                "client_secret": client_secret,
                "refresh_token": refresh_token,
                "grant_type": "refresh_token",
            },
            timeout=20,
        )
        resp.raise_for_status()
        data = resp.json()
        new_token = data["access_token"]
        oauth["access_token"] = new_token
        oauth["expires_at"] = int(time.time()) + int(data.get("expires_in", 3500))
        return new_token

    return await asyncio.to_thread(_refresh)


def is_youtube_oauth_connected(user_config: dict | None) -> bool:
    oauth = get_user_conf("youtube_oauth", user_config, {}) or {}
    return bool(oauth.get("refresh_token") or oauth.get("access_token"))


def build_upload_body(metadata: dict, upload_mode: str = "unlisted") -> dict:
    """Construct the YouTube Data API v3 video resource metadata payload."""
    privacy_map = {
        "public": "public",
        "unlisted": "unlisted",
        "private": "private",
        "draft": "private",
    }
    privacy = privacy_map.get(upload_mode.lower(), "unlisted")
    return {
        "snippet": {
            "title": str(metadata.get("title", "AI Short"))[:100],
            "description": str(metadata.get("description", ""))[:5000],
            "tags": list(metadata.get("tags", []))[:30],
            "categoryId": "28",  # Science & Technology
        },
        "status": {
            "privacyStatus": privacy,
            "selfDeclaredMadeForKids": False,
        },
    }


async def upload_video_via_api(
    video_path: Path,
    metadata: dict,
    user_config: dict | None = None,
    visibility: str | None = None,
) -> dict:
    """
    Upload an MP4 file directly to YouTube via Data API v3 resumable upload.
    Returns {"video_id": str, "url": str, "privacy": str}.
    """
    if not Path(video_path).exists():
        raise FileNotFoundError(f"Video not found: {video_path}")

    access_token = await get_valid_access_token(user_config)
    upload_mode = str(visibility or get_user_conf("pipeline.upload_mode", user_config, "unlisted"))
    body = build_upload_body(metadata, upload_mode)
    file_size = Path(video_path).stat().st_size

    def _upload_sync() -> dict:
        init_resp = requests.post(
            YT_UPLOAD_URL,
            params={"uploadType": "resumable", "part": "snippet,status"},
            headers={
                "Authorization": f"Bearer {access_token}",
                "Content-Type": "application/json; charset=UTF-8",
                "X-Upload-Content-Length": str(file_size),
                "X-Upload-Content-Type": "video/mp4",
            },
            data=json.dumps(body),
            timeout=30,
        )
        init_resp.raise_for_status()
        upload_url = init_resp.headers["Location"]

        with open(video_path, "rb") as vf:
            put_resp = requests.put(
                upload_url,
                headers={
                    "Authorization": f"Bearer {access_token}",
                    "Content-Type": "video/mp4",
                    "Content-Length": str(file_size),
                },
                data=vf,
                timeout=300,
            )
            put_resp.raise_for_status()
            data = put_resp.json()
            vid_id = data.get("id", "")
            return {
                "video_id": vid_id,
                "url": f"https://youtube.com/shorts/{vid_id}" if vid_id else "",
                "privacy": body["status"]["privacyStatus"],
            }

    result = await asyncio.to_thread(_upload_sync)
    log.info(f"YouTube API upload succeeded → {result['url']} ({result['privacy']})")
    return result


async def fetch_video_analytics(video_ids: list[str], user_config: dict | None = None) -> dict[str, dict]:
    """Fetch live views, likes, and comment counts for a list of YouTube video IDs."""
    clean_ids = [v for v in video_ids if v]
    if not clean_ids:
        return {}

    headers = {}
    params: dict[str, str] = {"part": "statistics", "id": ",".join(clean_ids[:50])}

    if is_youtube_oauth_connected(user_config):
        token = await get_valid_access_token(user_config)
        headers["Authorization"] = f"Bearer {token}"
    else:
        api_key = (
            get_user_conf("api_keys.youtube_data", user_config, "").strip()
            or os.getenv("YOUTUBE_API_KEY", "").strip()
        )
        if not api_key:
            return {}
        params["key"] = api_key

    def _fetch() -> dict[str, dict]:
        resp = requests.get(f"{YT_API_BASE}/videos", params=params, headers=headers, timeout=15)
        resp.raise_for_status()
        out: dict[str, dict] = {}
        for item in resp.json().get("items", []):
            stats = item.get("statistics", {})
            out[item["id"]] = {
                "views": int(stats.get("viewCount", 0) or 0),
                "likes": int(stats.get("likeCount", 0) or 0),
                "comments": int(stats.get("commentCount", 0) or 0),
            }
        return out

    return await asyncio.to_thread(_fetch)


async def fetch_video_comments(video_id: str, user_config: dict | None = None) -> list[dict]:
    """Fetch top-level comments for a YouTube video."""
    access_token = await get_valid_access_token(user_config)

    def _fetch() -> list[dict]:
        resp = requests.get(
            f"{YT_API_BASE}/commentThreads",
            params={"part": "snippet", "videoId": video_id, "maxResults": 20, "order": "relevance"},
            headers={"Authorization": f"Bearer {access_token}"},
            timeout=15,
        )
        resp.raise_for_status()
        comments = []
        for item in resp.json().get("items", []):
            top = item.get("snippet", {}).get("topLevelComment", {})
            snip = top.get("snippet", {})
            comments.append({
                "comment_id": top.get("id", ""),
                "author": snip.get("authorDisplayName", ""),
                "text": snip.get("textDisplay", ""),
                "likes": int(snip.get("likeCount", 0) or 0),
            })
        return comments

    return await asyncio.to_thread(_fetch)


async def reply_to_comment(parent_id: str, text: str, user_config: dict | None = None) -> dict:
    """Post a reply to a YouTube comment via Data API v3."""
    access_token = await get_valid_access_token(user_config)

    def _post() -> dict:
        resp = requests.post(
            f"{YT_API_BASE}/comments",
            params={"part": "snippet"},
            headers={
                "Authorization": f"Bearer {access_token}",
                "Content-Type": "application/json",
            },
            json={"snippet": {"parentId": parent_id, "textOriginal": text}},
            timeout=15,
        )
        resp.raise_for_status()
        return resp.json()

    return await asyncio.to_thread(_post)
