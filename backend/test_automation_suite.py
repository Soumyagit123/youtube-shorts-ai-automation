"""
backend/test_automation_suite.py — Unit Tests for Phases 1–4 Upgrades
=====================================================================
Verifies:
  1. ConfigManager.path property & per-user get_user_conf multi-tenant isolation
  2. Packager PAIR CHECK heuristics (mobile length + zero word overlap)
  3. Researcher outlier multiplier calculation & fuzzy deduplication
  4. VideoBuilder word-level karaoke ASS subtitle generation
  5. AutopilotScheduler state management
"""

import os
import sys
import tempfile
from pathlib import Path

BASE_DIR = Path(__file__).resolve().parent
SITE_PACKAGES = BASE_DIR / "site-packages"
sys.path.insert(0, str(BASE_DIR))
sys.path.insert(0, str(SITE_PACKAGES))

from core.config_manager import config
from core.scheduler import AutopilotScheduler
from core.utils import get_user_conf
from modules.packager import run_pair_check
from modules.researcher import _is_duplicate_topic, compute_outlier_score
from modules.video_builder import _generate_ass_subtitles
from modules.youtube_api import build_auth_url, build_upload_body, is_youtube_oauth_connected


def test_config_and_multi_tenant_isolation():
    assert isinstance(config.path, Path), "ConfigManager.path must return a Path"
    tenant_a = {"api_keys": {"elevenlabs": "key_A", "fal_ai": "fal_A"}, "tts": {"edge_tts_voice": "en-US-GuyNeural"}}
    tenant_b = {"api_keys": {"elevenlabs": "key_B", "fal_ai": "fal_B"}, "tts": {"edge_tts_voice": "hi-IN-SwaraNeural"}}

    assert get_user_conf("api_keys.elevenlabs", tenant_a) == "key_A"
    assert get_user_conf("api_keys.elevenlabs", tenant_b) == "key_B"
    assert get_user_conf("tts.edge_tts_voice", tenant_a) == "en-US-GuyNeural"
    assert get_user_conf("tts.edge_tts_voice", tenant_b) == "hi-IN-SwaraNeural"
    print("PASS: test_config_and_multi_tenant_isolation")


def test_packager_pair_check():
    good = run_pair_check("This FREE AI Agent Runs My Channel", "ZERO MANUAL WORK")
    assert good["passed"] is True, f"Expected pass, got {good}"
    assert good["mobile_fit"] is True
    assert good["no_repeated_words"] is True

    overlap = run_pair_check("This FREE AI Agent Runs My Channel", "FREE AI AGENT")
    assert overlap["passed"] is False
    assert overlap["no_repeated_words"] is False
    assert "free" in overlap["repeated_words"]

    too_long = run_pair_check("A" * 65, "SHORT HOOK")
    assert too_long["passed"] is False
    assert too_long["mobile_fit"] is False
    print("PASS: test_packager_pair_check")


def test_researcher_outliers_and_dedup():
    assert compute_outlier_score(184000, 10000) == 18.4
    assert compute_outlier_score(5000, 0) == 1.0
    assert _is_duplicate_topic("OpenAI Releases New Coding Agent", ["OpenAI releases new coding agent today"]) is True
    assert _is_duplicate_topic("Quantum Computing Breakthrough", ["OpenAI releases new coding agent today"]) is False
    print("PASS: test_researcher_outliers_and_dedup")


def test_karaoke_ass_generation():
    timings = [
        {"word": "This", "start": 0.0, "end": 0.25},
        {"word": "AI", "start": 0.25, "end": 0.55},
        {"word": "agent", "start": 0.55, "end": 0.90},
        {"word": "works", "start": 0.90, "end": 1.30},
    ]
    with tempfile.TemporaryDirectory() as tmp:
        out_ass = Path(tmp) / "test.ass"
        _generate_ass_subtitles("This AI agent works", 1.3, out_ass, word_timings=timings)
        content = out_ass.read_text(encoding="utf-8")
        assert "{\\kf25}This" in content
        assert "{\\kf30}AI" in content
    print("PASS: test_karaoke_ass_generation")


def test_scheduler_memory_persistence():
    sched = AutopilotScheduler()
    saved = sched.save_schedule("test-user", {"enabled": True, "cadence": "daily", "run_hour": 9, "run_minute": 30})
    assert saved["enabled"] is True
    assert saved["run_hour"] == 9
    assert saved["run_minute"] == 30
    print("PASS: test_scheduler_memory_persistence")


def test_youtube_api_helpers():
    cfg = {
        "api_keys": {"youtube_client_id": "test-client-id.apps.googleusercontent.com"},
        "youtube_oauth": {"refresh_token": "tok_123"},
    }
    assert is_youtube_oauth_connected(cfg) is True
    assert is_youtube_oauth_connected({}) is False

    url = build_auth_url(state="st1", redirect_uri="http://localhost:8000/api/youtube/callback", user_config=cfg)
    assert "test-client-id.apps.googleusercontent.com" in url
    assert "youtube.upload" in url

    body = build_upload_body({"title": "My Short", "description": "Desc", "tags": ["ai", "shorts"]}, "unlisted")
    assert body["status"]["privacyStatus"] == "unlisted"
    assert body["snippet"]["title"] == "My Short"
    print("PASS: test_youtube_api_helpers")


if __name__ == "__main__":
    test_config_and_multi_tenant_isolation()
    test_packager_pair_check()
    test_researcher_outliers_and_dedup()
    test_karaoke_ass_generation()
    test_scheduler_memory_persistence()
    test_youtube_api_helpers()
    print("\nALL AUTOMATION SUITE TESTS PASSED!")
