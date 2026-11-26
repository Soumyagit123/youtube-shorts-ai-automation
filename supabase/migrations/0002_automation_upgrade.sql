-- 0002_automation_upgrade.sql
-- Adds Channel Voice persona (voice.md equivalent), YouTube OAuth storage,
-- Packaging/Analytics metadata on video_jobs, and multi-tenant Autopilot Schedules.

-- 1. Extend user_settings with channel_voice & youtube_oauth
ALTER TABLE public.user_settings
    ADD COLUMN IF NOT EXISTS channel_voice JSONB DEFAULT '{}'::jsonb,
    ADD COLUMN IF NOT EXISTS youtube_oauth JSONB DEFAULT '{}'::jsonb;

-- 2. Extend video_jobs with packaging (PAIR CHECK) & analytics snapshots
ALTER TABLE public.video_jobs
    ADD COLUMN IF NOT EXISTS packaging JSONB DEFAULT '{}'::jsonb,
    ADD COLUMN IF NOT EXISTS analytics JSONB DEFAULT '{}'::jsonb;

-- 3. Multi-Tenant Autopilot Schedules
CREATE TABLE IF NOT EXISTS public.channel_schedules (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    user_id UUID NOT NULL REFERENCES auth.users(id) ON DELETE CASCADE,
    enabled BOOLEAN NOT NULL DEFAULT FALSE,
    cadence TEXT NOT NULL DEFAULT 'daily', -- hourly, daily, weekdays
    run_hour INTEGER NOT NULL DEFAULT 18 CHECK (run_hour >= 0 AND run_hour <= 23),
    run_minute INTEGER NOT NULL DEFAULT 0 CHECK (run_minute >= 0 AND run_minute <= 59),
    timezone TEXT NOT NULL DEFAULT 'Asia/Kolkata',
    auto_publish BOOLEAN NOT NULL DEFAULT FALSE,
    last_run_at TIMESTAMP WITH TIME ZONE,
    updated_at TIMESTAMP WITH TIME ZONE DEFAULT NOW(),
    UNIQUE(user_id)
);

-- 4. Enable RLS on channel_schedules
ALTER TABLE public.channel_schedules ENABLE ROW LEVEL SECURITY;

CREATE POLICY "Users can view own schedule"
    ON public.channel_schedules FOR SELECT
    USING (auth.uid() = user_id);

CREATE POLICY "Users can insert own schedule"
    ON public.channel_schedules FOR INSERT
    WITH CHECK (auth.uid() = user_id);

CREATE POLICY "Users can update own schedule"
    ON public.channel_schedules FOR UPDATE
    USING (auth.uid() = user_id);

-- 5. Indexes for fast history & active schedule lookups
CREATE INDEX IF NOT EXISTS idx_video_jobs_user_created
    ON public.video_jobs (user_id, created_at DESC);

CREATE INDEX IF NOT EXISTS idx_channel_schedules_enabled
    ON public.channel_schedules (enabled) WHERE enabled = TRUE;
