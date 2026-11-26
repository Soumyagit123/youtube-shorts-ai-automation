"""
core/scheduler.py — Multi-Tenant Autopilot Scheduler
=====================================================
Runs scheduled YouTube Shorts pipelines per tenant based on Supabase
`channel_schedules` (or in-memory fallback when Supabase is unconfigured).
Uses a zero-dependency asyncio loop so it works out of the box without
requiring external broker infrastructure.
"""

import asyncio
from datetime import datetime, timezone
from typing import Callable, Awaitable

from config import get_logger
from core.config_manager import config

log = get_logger("scheduler")


class AutopilotScheduler:
    """Lightweight multi-tenant async scheduler polling Supabase `channel_schedules`."""

    def __init__(self):
        self._task: asyncio.Task | None = None
        self._running = False
        self._memory_schedules: dict[str, dict] = {}
        self._last_triggered: dict[str, str] = {}  # user_id -> YYYY-MM-DD HH:MM

    def start(self, trigger_callback: Callable[[str], Awaitable[None]]) -> None:
        if self._running:
            return
        self._running = True
        self._task = asyncio.create_task(self._loop(trigger_callback))
        log.info("Autopilot Scheduler started.")

    def stop(self) -> None:
        self._running = False
        if self._task:
            self._task.cancel()

    def get_schedule(self, user_id: str) -> dict:
        default = {
            "user_id": user_id,
            "enabled": False,
            "cadence": "daily",
            "run_hour": 18,
            "run_minute": 0,
            "timezone": "Asia/Kolkata",
            "auto_publish": False,
        }
        if config.supabase:
            try:
                res = (
                    config.supabase.table("channel_schedules")
                    .select("*")
                    .eq("user_id", user_id)
                    .single()
                    .execute()
                )
                if res.data:
                    return {**default, **res.data}
            except Exception:
                pass
        return self._memory_schedules.get(user_id, default)

    def save_schedule(self, user_id: str, payload: dict) -> dict:
        record = {
            "user_id": user_id,
            "enabled": bool(payload.get("enabled", False)),
            "cadence": str(payload.get("cadence", "daily")),
            "run_hour": int(payload.get("run_hour", 18)) % 24,
            "run_minute": int(payload.get("run_minute", 0)) % 60,
            "timezone": str(payload.get("timezone", "Asia/Kolkata")),
            "auto_publish": bool(payload.get("auto_publish", False)),
        }
        self._memory_schedules[user_id] = record
        if config.supabase:
            try:
                config.supabase.table("channel_schedules").upsert(record, on_conflict="user_id").execute()
            except Exception as e:
                log.warning(f"Could not persist schedule to Supabase (run 0002 migration): {e}")
        return record

    def _list_active_schedules(self) -> list[dict]:
        if config.supabase:
            try:
                res = config.supabase.table("channel_schedules").select("*").eq("enabled", True).execute()
                if res.data is not None:
                    return res.data
            except Exception:
                pass
        return [s for s in self._memory_schedules.values() if s.get("enabled")]

    async def _loop(self, trigger_callback: Callable[[str], Awaitable[None]]) -> None:
        while self._running:
            try:
                now_utc = datetime.now(timezone.utc)
                minute_key = now_utc.strftime("%Y-%m-%d %H:%M")
                for sched in self._list_active_schedules():
                    user_id = sched.get("user_id")
                    if not user_id or self._last_triggered.get(user_id) == minute_key:
                        continue
                    try:
                        from zoneinfo import ZoneInfo
                        local_now = now_utc.astimezone(ZoneInfo(sched.get("timezone", "UTC")))
                    except Exception:
                        local_now = now_utc

                    cadence = sched.get("cadence", "daily")
                    target_h = int(sched.get("run_hour", 18))
                    target_m = int(sched.get("run_minute", 0))

                    should_run = (
                        (cadence == "hourly" and local_now.minute == target_m)
                        or (cadence == "daily" and local_now.hour == target_h and local_now.minute == target_m)
                        or (cadence == "weekdays" and local_now.weekday() < 5 and local_now.hour == target_h and local_now.minute == target_m)
                    )
                    if should_run:
                        self._last_triggered[user_id] = minute_key
                        log.info(f"Autopilot triggering scheduled pipeline for user={user_id}")
                        asyncio.create_task(trigger_callback(user_id))
            except Exception as exc:
                log.error(f"Scheduler tick error: {exc}")
            await asyncio.sleep(30)


autopilot_scheduler = AutopilotScheduler()
