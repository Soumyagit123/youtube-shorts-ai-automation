"use client";

import { useState, useEffect, useCallback } from "react";
import { useAuth } from "@/context/AuthContext";
import { supabase } from "@/lib/supabase";
import QualityLabPanel from "@/components/QualityLabPanel";

const API_BASE = process.env.NEXT_PUBLIC_API_URL || "http://localhost:8000";
const WS_BASE = API_BASE.replace(/^http/, "ws");

interface PairCheckResult {
    passed: boolean;
    score: number;
    title_length: number;
    mobile_fit: boolean;
    mobile_head?: string;
    no_repeated_words: boolean;
    repeated_words: string[];
    thumb_punchy: boolean;
    issues?: { kind: string; message: string }[];
    good?: string[];
}

interface HookAnalysis {
    winning_hook: string;
    verdict: number;
    band: string;
    formula: string;
    properties: Record<string, number>;
    weakest: string;
    fix_tip: string;
}

interface PackagingVariant {
    variant: string;
    title: string;
    thumbnail_text: string;
    thumbnail_prompt: string;
    pair_check: PairCheckResult;
}

interface PackagingData {
    selected?: PackagingVariant;
    variants?: PackagingVariant[];
}

interface StyleBlueprint {
    style_name: string;
    avg_cut_seconds: number;
    recommended_scenes: number;
    pacing: string;
    wpm: number;
    hook_pattern?: string;
    visual_mood?: string;
    color_grade?: string;
    caption_style?: {
        primary_color?: string;
        position?: string;
        words_per_chunk?: number;
        uppercase?: boolean;
    };
    editing_notes?: string;
    source?: string;
}

interface ReviewScene {
    scene_id: number;
    narration_segment?: string;
    video_query: string;
    image_prompt?: string;
    visual_mood?: string;
    media_path?: string;
}

interface ReviewManifest {
    job_id: string;
    topic: string;
    niche: string;
    aspect_ratio: string;
    revision: number;
    voiceover_text: string;
    english_subtitle_text?: string;
    preview_url: string;
    local_preview_url?: string;
    metadata: {
        title?: string;
        description?: string;
        tags?: string[];
    };
    scenes: ReviewScene[];
}

interface PipelineStatus {
    running: boolean;
    progress: number;
    logs: string[];
    video_url: string | null;
    packaging?: PackagingData | null;
    hook_analysis?: HookAnalysis | null;
    job_id?: string | null;
    pending_review?: boolean;
    review_manifest?: ReviewManifest | null;
}

interface ChromeProfile {
    name: string;
    path: string;
    profile_name?: string;
}

interface ChannelVoice {
    channel_name?: string;
    niche_keywords: string[];
    audience: string;
    language_style: string;
    tone: string;
    hook_style: string;
    cta: string;
    forbidden_words: string[];
}

interface SettingsState {
    api_keys: Record<string, string>;
    tts: {
        backend: string;
        chatterbox_path?: string;
        chatterbox_reference_audio?: string;
        edge_tts_voice: string;
        elevenlabs_voice_id?: string;
    };
    image: {
        backend: string;
        comfyui_url?: string;
        image_count: number;
    };
    video?: {
        visual_mode: string;
        backend: string;
        fallback: string;
    };
    pipeline: {
        language: string;
        niche?: string;
        aspect_ratio?: string;
        upload_mode: string;
        output_folder?: string;
        gemini_model?: string;
        active_profile_index: number;
        chrome_profiles: ChromeProfile[];
        trim_silence?: boolean;
        auto_publish?: boolean;
    };
    channel_voice: ChannelVoice;
}

interface ScheduleState {
    enabled: boolean;
    cadence: string;
    run_hour: number;
    run_minute: number;
    timezone: string;
    auto_publish: boolean;
}

interface YouTubeOAuthStatus {
    connected: boolean;
    channel_id: string;
    channel_title: string;
}

interface VideoJob {
    id: string;
    topic: string;
    status: string;
    video_url?: string | null;
    created_at?: string;
    error_message?: string | null;
    packaging?: PackagingData;
    analytics?: { views?: number; likes?: number; comments?: number };
    metadata?: {
        title?: string;
        youtube_video_id?: string;
        youtube_url?: string;
        packaging?: PackagingData;
    };
}

const TTS_BACKENDS = [
    { id: "edge_tts", label: "Edge TTS (Gemini fallback)" },
    { id: "chatterbox", label: "Chatterbox Local" },
    { id: "elevenlabs", label: "ElevenLabs" },
    { id: "google_tts", label: "Google Cloud TTS" },
    { id: "kokoro", label: "Kokoro TTS" },
];

const IMAGE_BACKENDS = [
    { id: "cloudflare_ai", label: "Cloudflare FLUX (Free)" },
    { id: "pollinations", label: "Pollinations" },
    { id: "gemini_imagen", label: "Gemini Imagen" },
    { id: "fal_ai", label: "Fal.ai" },
    { id: "stable_horde", label: "Stable Horde" },
    { id: "replicate", label: "Replicate" },
    { id: "comfyui", label: "ComfyUI Local" },
];

const VIDEO_BACKENDS = [
    { id: "ytdlp_broll", label: "YouTube Free B-Roll (Zero-Key)" },
    { id: "archive_org", label: "Internet Archive (Zero-Key)" },
];

const PIPELINE_STAGES = [
    { id: 1, label: "Outlier", threshold: 10 },
    { id: 2, label: "Script", threshold: 28 },
    { id: 3, label: "Voice", threshold: 45 },
    { id: 4, label: "Visuals", threshold: 65 },
    { id: 5, label: "Render", threshold: 82 },
    { id: 6, label: "Publish", threshold: 96 },
];

const NICHE_OPTIONS = [
    "Any",
    "Finance",
    "Fitness",
    "Psychology",
    "History",
    "Motivation",
    "Travel",
    "Cooking",
    "Gaming",
    "Tech",
    "Custom",
];

const NICHE_QUICK_IDEAS: Record<string, string[]> = {
    Any: [
        "Why 90% of People Waste Their Morning Without Realizing It",
        "The Hidden Psychology Trick Stores Use to Make You Spend More",
        "3 Ancient Inventions Scientists Still Cannot Explain",
    ],
    Finance: [
        "The 50/30/20 Money Rule Explained in 45 Seconds",
        "3 Silent Expenses Keeping Middle-Class Earners Broke",
        "How Compound Interest Turns Small Daily Savings Into Wealth",
    ],
    Fitness: [
        "What Happens If You Walk 10,000 Steps Every Day for 30 Days",
        "3 Gym Mistakes That Kill Your Muscle Growth",
        "Why Sleeping 6 Hours Destroys Your Fat Loss Progress",
    ],
    Psychology: [
        "3 Psychological Tricks to Instantly Command Respect in Any Room",
        "The Spotlight Effect: Why Nobody Notices Your Mistakes",
        "How to Tell Someone Is Lying in Under 5 Seconds",
    ],
    History: [
        "The Shortest War in History Lasted Only 38 Minutes",
        "How One Mistake Accidentally Started World War I",
        "The Lost Roman Concrete Recipe Scientists Just Rediscovered",
    ],
    Motivation: [
        "The 5-Second Rule That Kills Procrastination Instantly",
        "Why Motivation Always Fails (And What Builds Real Discipline)",
        "One Mindset Shift That Separates Top 1% Performers",
    ],
    Travel: [
        "3 Secret Places on Earth That Don't Feel Real",
        "Why Japan's Streets Are Spotless Without Trash Cans",
        "The Airport Hack That Saves Hours Every Flight",
    ],
    Cooking: [
        "The 1-Ingredient Trick Chefs Use for Crispy Potatoes",
        "3 Cooking Mistakes Ruining Your Homemade Pasta",
        "Why You Should Never Wash Mushrooms Before Cooking",
    ],
    Gaming: [
        "5 Insane Hidden Details in GTA You Probably Missed",
        "The Impossible Speedrun Trick That Broke Gaming History",
        "3 Underrated Free Games Better Than AAA Titles",
    ],
    Tech: [
        "3 Free AI Tools Replacing Expensive Paid Software",
        "Why Developers Are Switching to Local AI on Laptops",
        "The Hidden Smartphone Feature Almost Nobody Uses",
    ],
};

const ASPECT_RATIO_OPTIONS = [
    { id: "9:16", label: "9:16 Shorts", dims: "1080×1920", cssRatio: "9 / 16" },
    { id: "16:9", label: "16:9 YouTube", dims: "1920×1080", cssRatio: "16 / 9" },
    { id: "1:1", label: "1:1 Square", dims: "1080×1080", cssRatio: "1 / 1" },
    { id: "4:5", label: "4:5 Feed", dims: "1080×1350", cssRatio: "4 / 5" },
];

const CREDENTIAL_FIELDS = [
    { id: "gemini", label: "Gemini API Key", desc: "Required · Scripts, PAIR CHECK & TTS fallback" },
    { id: "cloudflare_account_id", label: "Cloudflare Account ID", desc: "Free FLUX.1 Schnell image generation" },
    { id: "cloudflare_api_token", label: "Cloudflare Workers AI Token", desc: "Free FLUX.1 Schnell (~250 images/day)" },
    { id: "youtube_data", label: "YouTube Data API v3 Key", desc: "Optional · Outlier virality research" },
    { id: "youtube_client_id", label: "YouTube OAuth Client ID", desc: "Optional · Cloud publishing & analytics" },
    { id: "youtube_client_secret", label: "YouTube OAuth Client Secret", desc: "Optional · Cloud publishing & analytics" },
    { id: "elevenlabs", label: "ElevenLabs API Key", desc: "Optional · Premium voice synthesis" },
    { id: "google_tts", label: "Google Cloud TTS JSON Path", desc: "Optional · Service account file path" },
    { id: "fal_ai", label: "Fal.ai API Key", desc: "Optional · Paid fast SDXL/FLUX" },
    { id: "replicate", label: "Replicate API Key", desc: "Optional · Cloud image models" },
    { id: "stable_horde", label: "Stable Horde API Key", desc: "Optional · Community GPU queue" },
];

const resolveVideoUrl = (url: string | null | undefined) => {
    if (!url) return "";
    return url.startsWith("http://") || url.startsWith("https://") ? url : `${API_BASE}${url}`;
};

/* Crisp 1.75px Stroke Studio Icons */
const IconPlay = ({ size = 13 }: { size?: number }) => (
    <svg width={size} height={size} viewBox="0 0 24 24" fill="currentColor"><polygon points="6 4 20 12 6 20 6 4" /></svg>
);
const IconStudio = () => (
    <svg width="15" height="15" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="1.75" strokeLinecap="round" strokeLinejoin="round"><rect x="2" y="4" width="20" height="16" rx="2" /><polygon points="10 9 15 12 10 15 10 9" /></svg>
);
const IconArchive = () => (
    <svg width="15" height="15" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="1.75" strokeLinecap="round" strokeLinejoin="round"><rect x="3" y="3" width="7" height="7" rx="1" /><rect x="14" y="3" width="7" height="7" rx="1" /><rect x="3" y="14" width="7" height="7" rx="1" /><rect x="14" y="14" width="7" height="7" rx="1" /></svg>
);
const IconQuality = () => (
    <svg width="15" height="15" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="1.75" strokeLinecap="round" strokeLinejoin="round"><path d="M12 20V10" /><path d="M18 20V4" /><path d="M6 20v-4" /></svg>
);
const IconSettings = () => (
    <svg width="15" height="15" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="1.75" strokeLinecap="round" strokeLinejoin="round"><circle cx="12" cy="12" r="3" /><path d="M19.4 15a1.65 1.65 0 0 0 .33 1.82l.06.06a2 2 0 1 1-2.83 2.83l-.06-.06a1.65 1.65 0 0 0-1.82-.33 1.65 1.65 0 0 0-1 1.51V21a2 2 0 1 1-4 0v-.09A1.65 1.65 0 0 0 9 19.4a1.65 1.65 0 0 0-1.82.33l-.06.06a2 2 0 1 1-2.83-2.83l.06-.06a1.65 1.65 0 0 0 .33-1.82 1.65 1.65 0 0 0-1.51-1H3a2 2 0 1 1 0-4h.09A1.65 1.65 0 0 0 4.6 9a1.65 1.65 0 0 0-.33-1.82l-.06-.06a2 2 0 1 1 2.83-2.83l.06.06a1.65 1.65 0 0 0 1.82.33H9a1.65 1.65 0 0 0 1-1.51V3a2 2 0 1 1 4 0v.09a1.65 1.65 0 0 0 1 1.51 1.65 1.65 0 0 0 1.82-.33l.06-.06a2 2 0 1 1 2.83 2.83l-.06.06a1.65 1.65 0 0 0-.33 1.82V9a1.65 1.65 0 0 0 1.51 1H21a2 2 0 1 1 0 4h-.09a1.65 1.65 0 0 0-1.51 1z" /></svg>
);
const IconEye = ({ open }: { open: boolean }) =>
    open ? (
        <svg width="14" height="14" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="1.75" strokeLinecap="round" strokeLinejoin="round"><path d="M17.94 17.94A10.07 10.07 0 0 1 12 20c-7 0-11-8-11-8a18.45 18.45 0 0 1 5.06-5.94" /><path d="M9.9 4.24A9.12 9.12 0 0 1 12 4c7 0 11 8 11 8a18.5 18.5 0 0 1-2.16 3.19" /><line x1="1" y1="1" x2="23" y2="23" /></svg>
    ) : (
        <svg width="14" height="14" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="1.75" strokeLinecap="round" strokeLinejoin="round"><path d="M1 12s4-8 11-8 11 8 11 8-4 8-11 8-11-8-11-8z" /><circle cx="12" cy="12" r="3" /></svg>
    );
const IconSun = () => (
    <svg width="14" height="14" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="1.75" strokeLinecap="round" strokeLinejoin="round"><circle cx="12" cy="12" r="4" /><path d="M12 2v2" /><path d="M12 20v2" /><path d="m4.93 4.93 1.41 1.41" /><path d="m17.66 17.66 1.41 1.41" /><path d="M2 12h2" /><path d="M20 12h2" /><path d="m6.34 17.66-1.41 1.41" /><path d="m19.07 4.93-1.41 1.41" /></svg>
);
const IconMoon = () => (
    <svg width="14" height="14" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="1.75" strokeLinecap="round" strokeLinejoin="round"><path d="M12 3a6 6 0 0 0 9 9 9 9 0 1 1-9-9Z" /></svg>
);
const IconDownload = () => (
    <svg width="13" height="13" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="1.75" strokeLinecap="round" strokeLinejoin="round"><path d="M21 15v4a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2v-4" /><polyline points="7 10 12 15 17 10" /><line x1="12" y1="15" x2="12" y2="3" /></svg>
);
const IconRefresh = () => (
    <svg width="13" height="13" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="1.75" strokeLinecap="round" strokeLinejoin="round"><path d="M21 12a9 9 0 1 1-9-9c2.52 0 4.93 1 6.74 2.74L21 8" /><path d="M21 3v5h-5" /></svg>
);
const IconCheck = () => (
    <svg width="12" height="12" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2.4" strokeLinecap="round" strokeLinejoin="round"><polyline points="20 6 9 17 4 12" /></svg>
);
const IconStop = () => (
    <svg width="12" height="12" viewBox="0 0 24 24" fill="currentColor"><rect x="6" y="6" width="12" height="12" rx="1.5" /></svg>
);

export default function BroadcastCreatorStudio() {
    const { user, session, loading, signOut } = useAuth();
    const [theme, setTheme] = useState<"dark" | "light">("dark");
    const [activeTab, setActiveTab] = useState<"pipeline" | "tools" | "settings" | "history">("pipeline");
    const [settingsSection, setSettingsSection] = useState<"credentials" | "engines" | "persona" | "publishing">("credentials");
    const [status, setStatus] = useState<PipelineStatus>({ running: false, progress: 0, logs: [], video_url: null, packaging: null });
    const [jobs, setJobs] = useState<VideoJob[]>([]);
    const [jobsLoading, setJobsLoading] = useState(false);
    const [publishingJobId, setPublishingJobId] = useState<string | null>(null);
    const [syncingAnalytics, setSyncingAnalytics] = useState(false);
    const [ytStatus, setYtStatus] = useState<YouTubeOAuthStatus>({ connected: false, channel_id: "", channel_title: "" });
    const [topic, setTopic] = useState("");
    const [selectedNiche, setSelectedNiche] = useState("Any");
    const [customNiche, setCustomNiche] = useState("");
    const [aspectRatio, setAspectRatio] = useState("9:16");
    const [quickIdeas, setQuickIdeas] = useState<string[]>(NICHE_QUICK_IDEAS.Any);
    const [loadingIdeas, setLoadingIdeas] = useState(false);
    const [autoTrending, setAutoTrending] = useState(false);
    const [requireApproval, setRequireApproval] = useState(true);
    const [publishVisibility, setPublishVisibility] = useState<"private" | "unlisted" | "public">("unlisted");
    const [reviewTitle, setReviewTitle] = useState("");
    const [reviewVoiceover, setReviewVoiceover] = useState("");
    const [reviewScenes, setReviewScenes] = useState<(ReviewScene & { dirty?: boolean; visual_mode?: string })[]>([]);
    const [reviewBusy, setReviewBusy] = useState(false);
    const [referenceUrl, setReferenceUrl] = useState("");
    const [styleBlueprint, setStyleBlueprint] = useState<StyleBlueprint | null>(null);
    const [analyzingRef, setAnalyzingRef] = useState(false);
    const [runMode] = useState("full");
    const [email, setEmail] = useState("");
    const [password, setPassword] = useState("");
    const [authLoading, setAuthLoading] = useState(false);
    const [authMode, setAuthMode] = useState<"login" | "signup">("login");
    const [profileName, setProfileName] = useState("");
    const [launchingProfile, setLaunchingProfile] = useState(false);

    const [settings, setSettings] = useState<SettingsState>({
        api_keys: {
            gemini: "",
            pexels: "",
            pixabay: "",
            cloudflare_account_id: "",
            cloudflare_api_token: "",
            youtube_data: "",
            youtube_client_id: "",
            youtube_client_secret: "",
            elevenlabs: "",
            google_tts: "",
            fal_ai: "",
            replicate: "",
            stable_horde: "",
        },
        tts: { backend: "edge_tts", chatterbox_path: "", chatterbox_reference_audio: "my_voice_reference.wav", edge_tts_voice: "hi-IN-MadhurNeural", elevenlabs_voice_id: "" },
        image: { backend: "cloudflare_ai", comfyui_url: "http://127.0.0.1:8188", image_count: 6 },
        video: { visual_mode: "ai_images", backend: "ytdlp_broll", fallback: "archive_org" },
        pipeline: { language: "hi", niche: "Any", aspect_ratio: "9:16", upload_mode: "unlisted", output_folder: "output", gemini_model: "gemini-2.5-flash", active_profile_index: 0, chrome_profiles: [], trim_silence: true, auto_publish: true },
        channel_voice: {
            channel_name: "",
            niche_keywords: [],
            audience: "Curious global & Indian viewers, 18-35",
            language_style: "Hinglish",
            tone: "High-energy, punchy, curiosity-driven",
            hook_style: "Shocking stat, mystery question, or personal experiment",
            cta: "Follow karo aur notification on karo",
            forbidden_words: ["clickbait"],
        },
    });

    const [schedule, setSchedule] = useState<ScheduleState>({
        enabled: false,
        cadence: "daily",
        run_hour: 18,
        run_minute: 0,
        timezone: "Asia/Kolkata",
        auto_publish: false,
    });

    const [visibleKeys, setVisibleKeys] = useState<Record<string, boolean>>({});
    const toggleKeyVisibility = (key: string) => {
        setVisibleKeys((prev) => ({ ...prev, [key]: !prev[key] }));
    };

    const apiFetch = useCallback(async (endpoint: string, options: RequestInit = {}) => {
        const url = `${API_BASE}${endpoint}`;
        const headers: Record<string, string> = {
            ...(options.headers as Record<string, string> | undefined),
            Authorization: `Bearer ${session?.access_token || ""}`,
        };
        return fetch(url, { ...options, headers });
    }, [session?.access_token]);

    const syncReviewFields = useCallback((m: ReviewManifest | null | undefined) => {
        if (!m) return;
        setReviewTitle(m.metadata?.title || m.topic || "");
        setReviewVoiceover(m.voiceover_text || "");
        setReviewScenes((m.scenes || []).map((s) => ({ ...s, dirty: false })));
    }, []);

    useEffect(() => {
        if (!user) return;
        let intervalId: ReturnType<typeof setInterval> | undefined;
        let ws: WebSocket | null = null;

        const fetchStatus = async () => {
            try {
                const res = await apiFetch("/api/pipeline/status");
                if (res.ok) {
                    const next = (await res.json()) as PipelineStatus;
                    setStatus(next);
                    if (next.pending_review && next.review_manifest) {
                        syncReviewFields(next.review_manifest);
                    }
                }
            } catch { /* ignore */ }
        };

        if (activeTab === "pipeline") fetchStatus();

        if (status.running) {
            intervalId = setInterval(fetchStatus, 3000);
            try {
                const tokenParam = encodeURIComponent(session?.access_token || "");
                ws = new WebSocket(`${WS_BASE}/ws/logs?token=${tokenParam}`);
                ws.onmessage = (event) => {
                    const line = String(event.data);
                    setStatus((prev) => ({
                        ...prev,
                        logs: [...(prev.logs || []).slice(-49), line],
                    }));
                    if (
                        line.includes("Process complete!") ||
                        line.includes("Ready for Human Review!") ||
                        line.includes("CRITICAL ERROR:") ||
                        line.includes("Pipeline aborted")
                    ) {
                        void fetchStatus();
                    }
                };
                ws.onclose = () => { void fetchStatus(); };
            } catch { /* fallback */ }
        }

        return () => {
            if (intervalId) clearInterval(intervalId);
            if (ws) ws.close();
        };
    }, [status.running, activeTab, user, session?.access_token, apiFetch, syncReviewFields]);

    useEffect(() => {
        if (!user) return;
        const fetchAll = async () => {
            try {
                const [sRes, scRes, ytRes, jRes] = await Promise.all([
                    apiFetch("/api/settings"),
                    apiFetch("/api/schedule"),
                    apiFetch("/api/youtube/status"),
                    apiFetch("/api/jobs"),
                ]);
                if (sRes.ok) {
                    const data = (await sRes.json()) as Partial<SettingsState>;
                    setSettings((prev) => ({
                        ...prev,
                        ...data,
                        api_keys: { ...prev.api_keys, ...(data.api_keys || {}) },
                        tts: { ...prev.tts, ...(data.tts || {}) },
                        image: { ...prev.image, ...(data.image || {}) },
                        video: { ...(prev.video || { visual_mode: "ai_images", backend: "ytdlp_broll", fallback: "archive_org" }), ...(data.video || {}) },
                        pipeline: { ...prev.pipeline, ...(data.pipeline || {}) },
                        channel_voice: { ...prev.channel_voice, ...(data.channel_voice || {}) },
                    }));
                    if (data.pipeline?.aspect_ratio) setAspectRatio(data.pipeline.aspect_ratio);
                    if (data.pipeline?.niche) {
                        const savedNiche = data.pipeline.niche;
                        if (NICHE_OPTIONS.includes(savedNiche)) {
                            setSelectedNiche(savedNiche);
                            setQuickIdeas(NICHE_QUICK_IDEAS[savedNiche] || NICHE_QUICK_IDEAS.Any);
                        } else {
                            setSelectedNiche("Custom");
                            setCustomNiche(savedNiche);
                        }
                    }
                }
                if (scRes.ok) setSchedule(await scRes.json());
                if (ytRes.ok) setYtStatus(await ytRes.json());
                if (jRes.ok) setJobs(await jRes.json());
            } catch { /* ignore */ }
        };
        fetchAll();
    }, [user, apiFetch]);

    const loadJobs = useCallback(async () => {
        if (!user) return;
        setJobsLoading(true);
        try {
            const res = await apiFetch("/api/jobs");
            if (res.ok) setJobs(await res.json());
        } catch { /* ignore */ }
        setJobsLoading(false);
    }, [user, apiFetch]);

    const effectiveNiche = selectedNiche === "Custom" ? (customNiche.trim() || "Any") : selectedNiche;
    const activeArMeta = ASPECT_RATIO_OPTIONS.find((a) => a.id === aspectRatio) || ASPECT_RATIO_OPTIONS[0];

    const handleNicheChange = (nextNiche: string) => {
        setSelectedNiche(nextNiche);
        if (nextNiche !== "Custom") {
            setQuickIdeas(NICHE_QUICK_IDEAS[nextNiche] || NICHE_QUICK_IDEAS.Any);
        }
    };

    const refreshQuickIdeas = async () => {
        setLoadingIdeas(true);
        try {
            const res = await apiFetch("/api/topics/ideas", {
                method: "POST",
                headers: { "Content-Type": "application/json" },
                body: JSON.stringify({ niche: effectiveNiche, count: 4 }),
            });
            if (res.ok) {
                const data = (await res.json()) as { ideas?: string[] };
                if (data.ideas && data.ideas.length > 0) setQuickIdeas(data.ideas);
            }
        } catch { /* ignore */ }
        setLoadingIdeas(false);
    };

    const applyReviewEdits = async () => {
        const m = status.review_manifest;
        if (!m) return;
        setReviewBusy(true);
        try {
            const sceneEdits = reviewScenes
                .filter((s) => s.dirty)
                .map((s) => ({
                    scene_id: s.scene_id,
                    video_query: s.video_query,
                    image_prompt: s.image_prompt,
                    narration_segment: s.narration_segment,
                    regenerate_media: true,
                    visual_mode: s.visual_mode || undefined,
                }));
            const res = await apiFetch(`/api/pipeline/${m.job_id}/edit`, {
                method: "POST",
                headers: { "Content-Type": "application/json" },
                body: JSON.stringify({
                    title: reviewTitle,
                    voiceover_text: reviewVoiceover,
                    scene_edits: sceneEdits,
                }),
            });
            const data = (await res.json()) as { manifest?: ReviewManifest; detail?: string };
            if (res.ok && data.manifest) {
                setStatus((prev) => ({
                    ...prev,
                    video_url: data.manifest?.local_preview_url || data.manifest?.preview_url || prev.video_url,
                    review_manifest: data.manifest,
                    pending_review: true,
                }));
                syncReviewFields(data.manifest);
                alert(`Updated to Revision v${data.manifest.revision}! Watch the updated preview on the right.`);
            } else {
                alert(data.detail || "Failed to apply edits.");
            }
        } catch {
            alert("Error applying edits.");
        }
        setReviewBusy(false);
    };

    const approveAndPublish = async () => {
        const m = status.review_manifest;
        if (!m) return;
        setReviewBusy(true);
        try {
            const res = await apiFetch(`/api/pipeline/${m.job_id}/publish`, {
                method: "POST",
                headers: { "Content-Type": "application/json" },
                body: JSON.stringify({ visibility: publishVisibility }),
            });
            const data = (await res.json()) as { url?: string; visibility?: string; detail?: string };
            if (res.ok) {
                setStatus((prev) => ({ ...prev, pending_review: false, review_manifest: null, progress: 100 }));
                alert(`Published to YouTube (${publishVisibility.toUpperCase()})! ${data.url || ""}`);
                await loadJobs();
            } else {
                alert(data.detail || "Publish failed.");
            }
        } catch {
            alert("Error publishing video.");
        }
        setReviewBusy(false);
    };

    const discardReview = async () => {
        const m = status.review_manifest;
        if (!m || !confirm("Discard this draft video?")) return;
        setReviewBusy(true);
        try {
            await apiFetch(`/api/pipeline/${m.job_id}/discard`, { method: "DELETE" });
            setStatus((prev) => ({ ...prev, pending_review: false, review_manifest: null, progress: 0, video_url: null }));
        } catch { /* ignore */ }
        setReviewBusy(false);
    };

    const analyzeReferenceByUrl = async () => {
        if (!referenceUrl.trim()) { alert("Paste a YouTube Short, Reel, or video URL first."); return; }
        setAnalyzingRef(true);
        try {
            const res = await apiFetch("/api/reference/analyze", {
                method: "POST",
                headers: { "Content-Type": "application/json" },
                body: JSON.stringify({ url: referenceUrl.trim() }),
            });
            const data = (await res.json()) as { style_blueprint?: StyleBlueprint; detail?: string };
            if (res.ok && data.style_blueprint) {
                setStyleBlueprint(data.style_blueprint);
            } else {
                alert(data.detail || "Failed to analyze reference video.");
            }
        } catch {
            alert("Error analyzing reference video.");
        }
        setAnalyzingRef(false);
    };

    const uploadReferenceFile = async (file: File | undefined) => {
        if (!file) return;
        setAnalyzingRef(true);
        try {
            const form = new FormData();
            form.append("file", file);
            const res = await apiFetch("/api/reference/upload", {
                method: "POST",
                body: form,
            });
            const data = (await res.json()) as { style_blueprint?: StyleBlueprint; detail?: string };
            if (res.ok && data.style_blueprint) {
                setStyleBlueprint(data.style_blueprint);
                setReferenceUrl(file.name);
            } else {
                alert(data.detail || "Failed to analyze uploaded video.");
            }
        } catch {
            alert("Error uploading reference video.");
        }
        setAnalyzingRef(false);
    };

    const runPipeline = async () => {
        const currentTopic = topic;
        setStatus({ running: true, progress: 0, logs: ["[INFO] Starting sequence..."], video_url: null, packaging: null, pending_review: false, review_manifest: null });
        const res = await apiFetch("/api/pipeline/run", {
            method: "POST",
            headers: { "Content-Type": "application/json" },
            body: JSON.stringify({
                topic: autoTrending ? null : currentTopic,
                language: settings.pipeline.language,
                mode: runMode,
                niche: effectiveNiche,
                aspect_ratio: aspectRatio,
                require_approval: requireApproval,
                reference_url: referenceUrl.trim() || null,
                style_blueprint: styleBlueprint,
            }),
        });
        if (!res.ok) {
            const err = (await res.json().catch(() => ({ detail: "Failed to start pipeline" }))) as { detail?: string };
            alert(err.detail || "Failed to start pipeline");
            setStatus((prev) => ({ ...prev, running: false }));
        } else {
            setTopic("");
        }
    };

    const resetPipeline = async () => {
        try { await apiFetch("/api/pipeline/reset", { method: "POST" }); } catch { /* ignore */ }
        setTopic("");
        setStatus({ running: false, progress: 0, logs: [], video_url: null, packaging: null });
    };

    const abortPipeline = async () => {
        await apiFetch("/api/pipeline/abort", { method: "POST" });
    };

    const saveSettings = async () => {
        const res = await apiFetch("/api/settings", {
            method: "POST",
            headers: { "Content-Type": "application/json" },
            body: JSON.stringify(settings),
        });
        if (res.ok) alert("Settings saved.");
        else alert("Failed to save configuration.");
    };

    const saveSchedule = async () => {
        const res = await apiFetch("/api/schedule", {
            method: "POST",
            headers: { "Content-Type": "application/json" },
            body: JSON.stringify(schedule),
        });
        if (res.ok) alert("Schedule saved.");
        else alert("Failed to save schedule.");
    };

    const connectYouTubeOAuth = async () => {
        try {
            const res = await apiFetch("/api/youtube/auth");
            const data = (await res.json()) as { auth_url?: string; detail?: string };
            if (res.ok && data.auth_url) window.location.href = data.auth_url;
            else alert(data.detail || "Save your YouTube OAuth Client ID & Secret first.");
        } catch { alert("Error starting YouTube OAuth."); }
    };

    const disconnectYouTubeOAuth = async () => {
        if (!confirm("Disconnect your YouTube OAuth channel?")) return;
        const res = await apiFetch("/api/youtube/disconnect", { method: "POST" });
        if (res.ok) setYtStatus({ connected: false, channel_id: "", channel_title: "" });
    };

    const publishJob = async (jobId: string) => {
        setPublishingJobId(jobId);
        try {
            const res = await apiFetch(`/api/jobs/${jobId}/publish`, { method: "POST" });
            const data = (await res.json()) as { url?: string; detail?: string };
            if (res.ok) {
                alert(`Published to YouTube: ${data.url || ""}`);
                await loadJobs();
            } else alert(data.detail || "Publish failed.");
        } catch { alert("Error publishing job."); }
        setPublishingJobId(null);
    };

    const syncAnalytics = async () => {
        setSyncingAnalytics(true);
        try {
            const res = await apiFetch("/api/analytics/sync");
            if (res.ok) await loadJobs();
        } catch { /* ignore */ }
        setSyncingAnalytics(false);
    };

    const setupNewProfile = async () => {
        if (!profileName.trim()) { alert("Enter a profile name first."); return; }
        setLaunchingProfile(true);
        try {
            const res = await apiFetch("/api/settings/setup_profile", {
                method: "POST",
                headers: { "Content-Type": "application/json" },
                body: JSON.stringify({ name: profileName }),
            });
            if (res.ok) {
                alert("Chrome setup window opened on your desktop.");
                setProfileName("");
            } else alert("Failed to launch setup window.");
        } catch { alert("Error launching setup."); }
        setLaunchingProfile(false);
    };

    const removeProfile = async (index: number) => {
        if (!confirm("Remove this Chrome profile?")) return;
        try {
            const res = await apiFetch(`/api/settings/profile/${index}`, { method: "DELETE" });
            if (res.ok) {
                const sres = await apiFetch("/api/settings");
                if (sres.ok) setSettings(await sres.json());
            }
        } catch { alert("Error removing profile."); }
    };

    const scanExistingProfiles = async () => {
        try {
            const res = await apiFetch("/api/settings/profiles/scan");
            if (res.ok) {
                const found = (await res.json()) as ChromeProfile[];
                if (found.length === 0) { alert("No GhostCreator profiles found in D:\\ChromeProfiles."); return; }
                const currentPaths = new Set((settings.pipeline.chrome_profiles || []).map((p) => p.path));
                const toAdd = found.filter((p) => !currentPaths.has(p.path));
                if (toAdd.length === 0) { alert("All found profiles are already imported."); return; }
                if (confirm(`Import ${toAdd.length} profile(s)?`)) {
                    const newSettings: SettingsState = {
                        ...settings,
                        pipeline: { ...settings.pipeline, chrome_profiles: [...(settings.pipeline.chrome_profiles || []), ...toAdd] },
                    };
                    setSettings(newSettings);
                    await apiFetch("/api/settings", { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(newSettings) });
                    alert("Profiles imported.");
                }
            }
        } catch { alert("Error scanning profiles."); }
    };

    const handleLogin = async (e: React.FormEvent) => {
        e.preventDefault();
        setAuthLoading(true);
        const { error } = await supabase.auth.signInWithPassword({ email, password });
        if (error) alert(error.message);
        setAuthLoading(false);
    };

    const handleSignUp = async (e: React.FormEvent) => {
        e.preventDefault();
        setAuthLoading(true);
        const { error } = await supabase.auth.signUp({ email, password });
        if (error) alert(error.message);
        else alert("Check your email for confirmation.");
        setAuthLoading(false);
    };

    if (loading) {
        return (
            <div style={{ height: "100vh", display: "flex", alignItems: "center", justifyContent: "center", background: "var(--bg-app)", color: "var(--text-3)" }}>
                Loading studio...
            </div>
        );
    }

    if (!user) {
        const isSignup = authMode === "signup";
        return (
            <div data-theme={theme} style={{ height: "100vh", display: "flex", alignItems: "center", justifyContent: "center", background: "var(--bg-app)", padding: "24px" }}>
                <div className="panel" style={{ width: "100%", maxWidth: "400px", padding: "30px" }}>
                    <div style={{ display: "flex", alignItems: "center", gap: "12px", marginBottom: "22px" }}>
                        <div className="brand-icon"><IconPlay size={13} /></div>
                        <div>
                            <div className="display" style={{ fontSize: "17px", fontWeight: 800 }}>Shorts Studio</div>
                            <div style={{ fontSize: "12px", color: "var(--text-3)" }}>Automated YouTube Shorts Suite</div>
                        </div>
                    </div>

                    <div className="segmented" style={{ width: "100%", marginBottom: "18px" }}>
                        <button type="button" onClick={() => setAuthMode("login")} className={`seg-btn ${!isSignup ? "active" : ""}`} style={{ flex: 1 }}>Sign in</button>
                        <button type="button" onClick={() => setAuthMode("signup")} className={`seg-btn ${isSignup ? "active" : ""}`} style={{ flex: 1 }}>Create account</button>
                    </div>

                    <form onSubmit={isSignup ? handleSignUp : handleLogin} style={{ display: "flex", flexDirection: "column", gap: "12px" }}>
                        <div>
                            <label style={{ display: "block", fontSize: "12px", color: "var(--text-2)", marginBottom: "5px" }}>Email</label>
                            <input type="email" placeholder="you@studio.com" value={email} onChange={(e) => setEmail(e.target.value)} className="input" required />
                        </div>
                        <div>
                            <label style={{ display: "block", fontSize: "12px", color: "var(--text-2)", marginBottom: "5px" }}>Password</label>
                            <input type="password" placeholder="••••••••" value={password} onChange={(e) => setPassword(e.target.value)} className="input" required />
                        </div>
                        <button type="submit" disabled={authLoading} className="btn-record" style={{ width: "100%", padding: "10px", marginTop: "6px" }}>
                            {authLoading ? "Signing in..." : isSignup ? "Create account" : "Sign in to Studio"}
                        </button>
                    </form>
                </div>
            </div>
        );
    }

    const selectedPkg = status.packaging?.selected;
    const configuredKeysCount = Object.values(settings.api_keys).filter((v) => Boolean(v && v.trim())).length;
    const activeChromeProfile = settings.pipeline.chrome_profiles?.[settings.pipeline.active_profile_index]?.name;
    const latestVideoUrl = status.video_url || jobs.find((j) => j.video_url)?.video_url || null;

    return (
        <div className="app-shell" data-theme={theme}>
            {/* SIDEBAR */}
            <aside className="sidebar">
                <div>
                    <div className="brand-row">
                        <div className="brand-icon"><IconPlay size={13} /></div>
                        <div>
                            <div className="display" style={{ fontSize: "14.5px", fontWeight: 800 }}>Shorts Studio</div>
                            <div style={{ fontSize: "11px", color: "var(--text-3)" }}>Broadcast AI Suite</div>
                        </div>
                    </div>

                    <nav>
                        <button onClick={() => setActiveTab("pipeline")} className={`nav-btn ${activeTab === "pipeline" ? "active" : ""}`}>
                            <IconStudio /> Production Studio
                        </button>
                        <button onClick={() => setActiveTab("tools")} className={`nav-btn ${activeTab === "tools" ? "active" : ""}`}>
                            <IconQuality /> Quality Lab
                        </button>
                        <button onClick={() => { setActiveTab("history"); void loadJobs(); }} className={`nav-btn ${activeTab === "history" ? "active" : ""}`}>
                            <IconArchive /> Video Archive
                        </button>
                        <button onClick={() => setActiveTab("settings")} className={`nav-btn ${activeTab === "settings" ? "active" : ""}`}>
                            <IconSettings /> Settings &amp; Keys
                        </button>
                    </nav>
                </div>

                {/* SIDEBAR TELEMETRY */}
                <div style={{ borderTop: "1px solid var(--border)", paddingTop: "14px", display: "flex", flexDirection: "column", gap: "12px" }}>
                    <div style={{ background: "var(--bg-input)", border: "1px solid var(--border)", borderRadius: "10px", padding: "11px 12px", display: "flex", flexDirection: "column", gap: "6px", fontSize: "11.5px" }}>
                        <div style={{ display: "flex", justifyContent: "space-between", alignItems: "center" }}>
                            <span style={{ color: "var(--text-3)" }}>Autopilot</span>
                            <span style={{ display: "inline-flex", alignItems: "center", gap: "6px", color: schedule.enabled ? "var(--emerald)" : "var(--text-3)", fontWeight: 600 }}>
                                <span className="status-dot" style={{ background: schedule.enabled ? "var(--emerald)" : "var(--text-3)" }} />
                                {schedule.enabled ? `${schedule.cadence} ${String(schedule.run_hour).padStart(2, "0")}:${String(schedule.run_minute).padStart(2, "0")}` : "Manual"}
                            </span>
                        </div>
                        <div style={{ display: "flex", justifyContent: "space-between" }}>
                            <span style={{ color: "var(--text-3)" }}>Voice</span>
                            <span className="mono" style={{ color: "var(--text-2)" }}>{settings.tts.backend}</span>
                        </div>
                        <div style={{ display: "flex", justifyContent: "space-between" }}>
                            <span style={{ color: "var(--text-3)" }}>Visuals</span>
                            <span className="mono" style={{ color: "var(--text-2)" }}>{settings.image.backend}</span>
                        </div>
                    </div>

                    <div style={{ display: "flex", alignItems: "center", justifyContent: "space-between", padding: "0 4px" }}>
                        <span style={{ fontSize: "11.5px", color: "var(--text-2)", overflow: "hidden", textOverflow: "ellipsis", whiteSpace: "nowrap", maxWidth: "145px" }} title={user.email || ""}>
                            {user.email}
                        </span>
                        <button onClick={signOut} style={{ background: "none", border: "none", color: "var(--text-3)", fontSize: "11.5px", fontWeight: 500, cursor: "pointer" }}>
                            Sign out
                        </button>
                    </div>
                </div>
            </aside>

            {/* MAIN CONTENT */}
            <div className="main-col">
                <header className="topbar">
                    <div style={{ display: "flex", alignItems: "center", gap: "12px" }}>
                        <h1 className="display" style={{ fontSize: "16px", fontWeight: 700 }}>
                            {activeTab === "pipeline" ? "Production Studio" : activeTab === "tools" ? "Quality Lab" : activeTab === "history" ? "Video Archive" : "Settings & Integrations"}
                        </h1>
                        <span style={{ display: "inline-flex", alignItems: "center", gap: "6px", fontSize: "11.5px", fontWeight: 600, color: status.running ? "var(--amber)" : "var(--emerald)", background: status.running ? "var(--amber-soft)" : "var(--emerald-soft)", border: `1px solid ${status.running ? "rgba(245,158,11,0.3)" : "var(--emerald-border)"}`, padding: "3px 10px", borderRadius: "999px" }}>
                            <span className="status-dot" style={{ background: status.running ? "var(--amber)" : "var(--emerald)" }} />
                            {status.running ? `Rendering ${status.progress}%` : "Ready"}
                        </span>
                    </div>

                    <div style={{ display: "flex", alignItems: "center", gap: "8px", flexShrink: 0 }}>
                        <button onClick={() => setTheme(theme === "dark" ? "light" : "dark")} className="btn-secondary" title="Toggle theme" style={{ padding: "7px 10px" }}>
                            {theme === "dark" ? <IconSun /> : <IconMoon />}
                        </button>
                        {activeTab !== "pipeline" && (
                            <button onClick={() => setActiveTab("pipeline")} className="btn-record" style={{ padding: "7px 14px", fontSize: "12px" }}>
                                <IconPlay size={11} /> New Short
                            </button>
                        )}
                    </div>
                </header>

                <main className="workspace">

                    {/* TAB 1: BROADCAST PRODUCTION STUDIO */}
                    {activeTab === "pipeline" && (
                        <div style={{ maxWidth: "1260px", margin: "0 auto" }}>

                            {/* KPI STRIP */}
                            <div className="kpi-grid">
                                <div className="kpi-card">
                                    <div className="kpi-label"><span>Rendered Shorts</span></div>
                                    <div className="kpi-value">{jobs.length}</div>
                                </div>
                                <div className="kpi-card">
                                    <div className="kpi-label"><span>Visual Engine</span></div>
                                    <div className="kpi-value" style={{ fontSize: "15px" }}>{IMAGE_BACKENDS.find((b) => b.id === settings.image.backend)?.label || settings.image.backend}</div>
                                </div>
                                <div className="kpi-card">
                                    <div className="kpi-label"><span>Publishing Target</span></div>
                                    <div className="kpi-value" style={{ fontSize: "15px" }}>
                                        {ytStatus.connected ? (ytStatus.channel_title || "YouTube OAuth") : (activeChromeProfile ? `Chrome: ${activeChromeProfile}` : "Not Linked")}
                                    </div>
                                </div>
                                <div className="kpi-card">
                                    <div className="kpi-label"><span>Autopilot</span></div>
                                    <div className="kpi-value" style={{ fontSize: "15px", color: schedule.enabled ? "var(--emerald)" : "var(--text-2)" }}>
                                        {schedule.enabled ? "Active Schedule" : "On Demand"}
                                    </div>
                                </div>
                            </div>

                            {/* 2-ZONE STUDIO: COMPOSER + TIMELINE + CONSOLE (LEFT) | 9:16 MONITOR (RIGHT) */}
                            <div style={{ display: "grid", gridTemplateColumns: "minmax(0, 1fr) 316px", gap: "20px", alignItems: "start" }}>

                                {/* LEFT ZONE */}
                                <div style={{ display: "flex", flexDirection: "column", gap: "18px", minWidth: 0 }}>

                                    {/* DIRECTOR'S COMPOSER */}
                                    <div className="panel">
                                        <div className="panel-header">
                                            <div>
                                                <div className="panel-title">Director&apos;s Brief</div>
                                                <div className="panel-desc">Type a topic or switch to Auto-Viral Outlier discovery.</div>
                                            </div>
                                            <div className="segmented">
                                                <button type="button" onClick={() => setAutoTrending(false)} className={`seg-btn ${!autoTrending ? "active" : ""}`}>Custom Topic</button>
                                                <button type="button" onClick={() => setAutoTrending(true)} className={`seg-btn ${autoTrending ? "active" : ""}`}>Auto-Viral Outlier</button>
                                            </div>
                                        </div>

                                        <div className="panel-body" style={{ display: "flex", flexDirection: "column", gap: "12px" }}>
                                            {/* NICHE & VIDEO SIZE ROW */}
                                            <div style={{ display: "flex", gap: "10px", flexWrap: "wrap", alignItems: "center", justifyContent: "space-between" }}>
                                                <div style={{ display: "flex", gap: "8px", alignItems: "center", flexWrap: "wrap" }}>
                                                    <span style={{ fontSize: "11.5px", color: "var(--text-3)", fontWeight: 600 }}>Niche:</span>
                                                    <select
                                                        className="input"
                                                        value={selectedNiche}
                                                        onChange={(e) => handleNicheChange(e.target.value)}
                                                        style={{ width: "auto", minWidth: "135px", padding: "6px 10px", fontSize: "12px" }}
                                                    >
                                                        {NICHE_OPTIONS.map((n) => (
                                                            <option key={n} value={n}>{n === "Any" ? "Any Niche (Viral)" : n}</option>
                                                        ))}
                                                    </select>
                                                    {selectedNiche === "Custom" && (
                                                        <input
                                                            type="text"
                                                            value={customNiche}
                                                            onChange={(e) => setCustomNiche(e.target.value)}
                                                            placeholder="e.g. Stoicism, Cricket, Cars..."
                                                            className="input"
                                                            style={{ width: "180px", padding: "6px 10px", fontSize: "12px" }}
                                                        />
                                                    )}
                                                </div>

                                                <div style={{ display: "flex", gap: "6px", alignItems: "center", flexWrap: "wrap" }}>
                                                    <span style={{ fontSize: "11.5px", color: "var(--text-3)", fontWeight: 600 }}>Size:</span>
                                                    {ASPECT_RATIO_OPTIONS.map((ar) => (
                                                        <button
                                                            key={ar.id}
                                                            type="button"
                                                            onClick={() => setAspectRatio(ar.id)}
                                                            className={`choice-btn ${aspectRatio === ar.id ? "active" : ""}`}
                                                            style={{ padding: "5px 9px", fontSize: "11.5px" }}
                                                            title={ar.dims}
                                                        >
                                                            {ar.label}
                                                        </button>
                                                    ))}
                                                </div>
                                            </div>

                                            <input
                                                type="text"
                                                value={topic}
                                                onChange={(e) => setTopic(e.target.value)}
                                                disabled={autoTrending}
                                                placeholder={autoTrending ? `Auto-Viral Outlier will discover a trending ${effectiveNiche} topic...` : `Enter any ${effectiveNiche === "Any" ? "" : effectiveNiche + " "}topic...`}
                                                className="input"
                                                style={{ padding: "11px 14px", fontSize: "13.5px", opacity: autoTrending ? 0.55 : 1 }}
                                            />

                                            {!autoTrending && (
                                                <div style={{ display: "flex", gap: "6px", flexWrap: "wrap", alignItems: "center" }}>
                                                    <span style={{ fontSize: "11px", color: "var(--text-3)", marginRight: "4px" }}>Quick ideas:</span>
                                                    {quickIdeas.map((idea) => (
                                                        <button key={idea} type="button" onClick={() => setTopic(idea)} className="choice-btn" style={{ padding: "4px 10px", fontSize: "11.5px" }}>
                                                            {idea}
                                                        </button>
                                                    ))}
                                                    <button
                                                        type="button"
                                                        onClick={refreshQuickIdeas}
                                                        disabled={loadingIdeas}
                                                        className="btn-secondary"
                                                        style={{ padding: "4px 9px", fontSize: "11px" }}
                                                    >
                                                        <IconRefresh /> {loadingIdeas ? "Generating..." : "Fresh Ideas"}
                                                    </button>
                                                </div>
                                            )}

                                            {/* OPTIONAL REFERENCE VIDEO STYLE CLONER */}
                                            <div style={{ padding: "10px 12px", borderRadius: "8px", background: "var(--bg-input)", border: "1px solid var(--border)", display: "flex", flexDirection: "column", gap: "8px" }}>
                                                <div style={{ display: "flex", justifyContent: "space-between", alignItems: "center", gap: "8px", flexWrap: "wrap" }}>
                                                    <span style={{ fontSize: "11.5px", fontWeight: 600, color: "var(--text-2)" }}>
                                                        Reference Video Style <span style={{ color: "var(--text-3)", fontWeight: 400 }}>(Optional · Clones pacing, captions &amp; color grade)</span>
                                                    </span>
                                                    {styleBlueprint && (
                                                        <button
                                                            type="button"
                                                            onClick={() => { setStyleBlueprint(null); setReferenceUrl(""); }}
                                                            style={{ background: "none", border: "none", color: "var(--text-3)", fontSize: "11px", cursor: "pointer" }}
                                                        >
                                                            Clear Style
                                                        </button>
                                                    )}
                                                </div>
                                                <div style={{ display: "flex", gap: "8px", flexWrap: "wrap", alignItems: "center" }}>
                                                    <input
                                                        type="text"
                                                        value={referenceUrl}
                                                        onChange={(e) => setReferenceUrl(e.target.value)}
                                                        placeholder="Paste YouTube Short / Reel URL to clone its editing style..."
                                                        className="input"
                                                        style={{ flex: 1, minWidth: "220px", padding: "7px 10px", fontSize: "12px" }}
                                                    />
                                                    <button
                                                        type="button"
                                                        onClick={analyzeReferenceByUrl}
                                                        disabled={analyzingRef || !referenceUrl.trim()}
                                                        className="btn-secondary"
                                                        style={{ padding: "7px 12px", fontSize: "11.5px" }}
                                                    >
                                                        {analyzingRef ? "Analyzing..." : "Analyze URL"}
                                                    </button>
                                                    <label className="btn-secondary" style={{ padding: "7px 12px", fontSize: "11.5px", cursor: "pointer" }}>
                                                        {analyzingRef ? "..." : "Upload MP4"}
                                                        <input
                                                            type="file"
                                                            accept="video/mp4,video/webm,video/quicktime"
                                                            style={{ display: "none" }}
                                                            onChange={(e) => void uploadReferenceFile(e.target.files?.[0])}
                                                        />
                                                    </label>
                                                </div>
                                                {styleBlueprint && (
                                                    <div style={{ display: "flex", gap: "6px", flexWrap: "wrap", alignItems: "center", paddingTop: "2px" }}>
                                                        <span className="mono" style={{ fontSize: "11px", padding: "3px 8px", borderRadius: "6px", background: "var(--emerald-soft)", border: "1px solid var(--emerald-border)", color: "var(--emerald)" }}>
                                                            Style: {styleBlueprint.style_name}
                                                        </span>
                                                        <span className="mono" style={{ fontSize: "11px", padding: "3px 8px", borderRadius: "6px", background: "var(--bg-panel)", border: "1px solid var(--border)", color: "var(--text-2)" }}>
                                                            {styleBlueprint.avg_cut_seconds}s cuts · {styleBlueprint.recommended_scenes} scenes
                                                        </span>
                                                        <span className="mono" style={{ fontSize: "11px", padding: "3px 8px", borderRadius: "6px", background: "var(--bg-panel)", border: "1px solid var(--border)", color: "var(--text-2)" }}>
                                                            {styleBlueprint.wpm} WPM
                                                        </span>
                                                        <span className="mono" style={{ fontSize: "11px", padding: "3px 8px", borderRadius: "6px", background: "var(--bg-panel)", border: "1px solid var(--border)", color: "var(--amber)" }}>
                                                            {styleBlueprint.color_grade} · captions: {styleBlueprint.caption_style?.position || "bottom"}
                                                        </span>
                                                    </div>
                                                )}
                                            </div>

                                            <div style={{ display: "flex", alignItems: "center", justifyContent: "space-between", gap: "10px", paddingTop: "6px", flexWrap: "wrap" }}>
                                                <div style={{ display: "flex", gap: "8px" }}>
                                                    <button onClick={runPipeline} disabled={status.running} className="btn-record">
                                                        <IconPlay size={12} /> {status.running ? "Rendering Video..." : "Generate & Render Video"}
                                                    </button>
                                                    <label style={{ display: "inline-flex", alignItems: "center", gap: "6px", fontSize: "12px", color: "var(--text-2)", cursor: "pointer", padding: "0 6px" }}>
                                                        <input type="checkbox" checked={requireApproval} onChange={(e) => setRequireApproval(e.target.checked)} style={{ accentColor: "var(--emerald)" }} />
                                                        Human Review before Publish
                                                    </label>
                                                    {status.running ? (
                                                        <button onClick={abortPipeline} className="btn-danger"><IconStop /> Abort</button>
                                                    ) : (
                                                        (status.progress > 0 || status.logs.length > 0) && (
                                                            <button onClick={resetPipeline} className="btn-secondary"><IconRefresh /> New Video</button>
                                                        )
                                                    )}
                                                </div>
                                                <span className="mono" style={{ fontSize: "11.5px", color: "var(--text-3)" }}>
                                                    {aspectRatio} · {effectiveNiche} · {settings.image.image_count} scenes · {settings.pipeline.language.toUpperCase()} · {settings.pipeline.upload_mode}
                                                </span>
                                            </div>
                                        </div>
                                    </div>

                                    {/* HUMAN VERIFICATION & SCENE EDITOR CHECKPOINT */}
                                    {!status.running && status.pending_review && status.review_manifest && (
                                        <div className="panel" style={{ borderColor: "var(--amber)", background: "var(--bg-panel)" }}>
                                            <div className="panel-header" style={{ background: "var(--amber-soft)" }}>
                                                <div>
                                                    <div className="panel-title" style={{ color: "var(--amber)" }}>
                                                        Human Verification Checkpoint · Revision v{status.review_manifest.revision}
                                                    </div>
                                                    <div className="panel-desc">
                                                        Watch the preview on the right. Edit any scene &amp; re-render, or approve and choose YouTube visibility.
                                                    </div>
                                                </div>
                                                <button type="button" onClick={discardReview} disabled={reviewBusy} className="btn-danger" style={{ padding: "6px 12px", fontSize: "11.5px" }}>
                                                    Discard Draft
                                                </button>
                                            </div>

                                            <div className="panel-body" style={{ display: "flex", flexDirection: "column", gap: "14px" }}>
                                                {/* APPROVE & PUBLISH BAR */}
                                                <div style={{ display: "flex", justifyContent: "space-between", alignItems: "center", gap: "12px", flexWrap: "wrap", padding: "12px 14px", borderRadius: "10px", background: "var(--emerald-soft)", border: "1px solid var(--emerald-border)" }}>
                                                    <div style={{ display: "flex", alignItems: "center", gap: "8px", flexWrap: "wrap" }}>
                                                        <span style={{ fontSize: "12px", fontWeight: 700, color: "var(--emerald)" }}>YouTube Visibility:</span>
                                                        {(["private", "unlisted", "public"] as const).map((vis) => (
                                                            <button
                                                                key={vis}
                                                                type="button"
                                                                onClick={() => setPublishVisibility(vis)}
                                                                className={`choice-btn ${publishVisibility === vis ? "active" : ""}`}
                                                                style={{ padding: "5px 11px", fontSize: "11.5px", textTransform: "capitalize" }}
                                                            >
                                                                {vis}
                                                            </button>
                                                        ))}
                                                    </div>
                                                    <button type="button" onClick={approveAndPublish} disabled={reviewBusy} className="btn-record" style={{ padding: "8px 16px", fontSize: "12.5px" }}>
                                                        <IconCheck /> {reviewBusy ? "Publishing..." : `Approve & Publish (${publishVisibility.toUpperCase()})`}
                                                    </button>
                                                </div>

                                                {/* TITLE & VOICEOVER EDITS */}
                                                <div style={{ display: "grid", gridTemplateColumns: "1fr", gap: "10px" }}>
                                                    <div>
                                                        <label style={{ display: "block", fontSize: "11.5px", color: "var(--text-3)", marginBottom: "4px" }}>Video Title</label>
                                                        <input className="input" value={reviewTitle} onChange={(e) => setReviewTitle(e.target.value)} />
                                                    </div>
                                                    <div>
                                                        <label style={{ display: "block", fontSize: "11.5px", color: "var(--text-3)", marginBottom: "4px" }}>Voiceover Script (edit to re-synthesize narration)</label>
                                                        <textarea
                                                            className="input"
                                                            rows={3}
                                                            value={reviewVoiceover}
                                                            onChange={(e) => setReviewVoiceover(e.target.value)}
                                                            style={{ resize: "vertical", fontFamily: "inherit" }}
                                                        />
                                                    </div>
                                                </div>

                                                {/* SCENE-BY-SCENE EDITOR */}
                                                <div>
                                                    <div style={{ fontSize: "12px", fontWeight: 700, color: "var(--text-2)", marginBottom: "8px" }}>
                                                        Scene-by-Scene Storyboard (edit any scene&apos;s search query &amp; mark to regenerate)
                                                    </div>
                                                    <div style={{ display: "flex", flexDirection: "column", gap: "8px" }}>
                                                        {reviewScenes.map((sc, idx) => (
                                                            <div
                                                                key={sc.scene_id}
                                                                style={{
                                                                    display: "grid",
                                                                    gridTemplateColumns: "72px 1fr 125px auto",
                                                                    gap: "8px",
                                                                    alignItems: "center",
                                                                    padding: "8px 10px",
                                                                    borderRadius: "8px",
                                                                    background: "var(--bg-input)",
                                                                    border: `1px solid ${sc.dirty ? "var(--amber)" : "var(--border)"}`,
                                                                }}
                                                            >
                                                                <span className="mono" style={{ fontSize: "11px", fontWeight: 700, color: sc.dirty ? "var(--amber)" : "var(--text-3)" }}>
                                                                    SCENE {String(sc.scene_id).padStart(2, "0")}
                                                                </span>
                                                                <input
                                                                    className="input"
                                                                    style={{ padding: "6px 10px", fontSize: "12px" }}
                                                                    value={sc.video_query}
                                                                    placeholder="Stock video search query..."
                                                                    onChange={(e) => {
                                                                        const next = [...reviewScenes];
                                                                        next[idx] = { ...sc, video_query: e.target.value, dirty: true };
                                                                        setReviewScenes(next);
                                                                    }}
                                                                />
                                                                <select
                                                                    className="input"
                                                                    style={{ padding: "6px 8px", fontSize: "11.5px" }}
                                                                    value={sc.visual_mode || "real_video"}
                                                                    onChange={(e) => {
                                                                        const next = [...reviewScenes];
                                                                        next[idx] = { ...sc, visual_mode: e.target.value, dirty: true };
                                                                        setReviewScenes(next);
                                                                    }}
                                                                >
                                                                    <option value="real_video">Real Video</option>
                                                                    <option value="ai_images">AI Image</option>
                                                                </select>
                                                                <label style={{ display: "inline-flex", alignItems: "center", gap: "5px", fontSize: "11px", color: "var(--text-2)", cursor: "pointer" }}>
                                                                    <input
                                                                        type="checkbox"
                                                                        checked={Boolean(sc.dirty)}
                                                                        onChange={(e) => {
                                                                            const next = [...reviewScenes];
                                                                            next[idx] = { ...sc, dirty: e.target.checked };
                                                                            setReviewScenes(next);
                                                                        }}
                                                                        style={{ accentColor: "var(--amber)" }}
                                                                    />
                                                                    Regen
                                                                </label>
                                                            </div>
                                                        ))}
                                                    </div>
                                                </div>

                                                <div style={{ display: "flex", justifyContent: "flex-end", gap: "10px" }}>
                                                    <button type="button" onClick={applyReviewEdits} disabled={reviewBusy} className="btn-secondary" style={{ padding: "8px 16px", fontSize: "12px" }}>
                                                        <IconRefresh /> {reviewBusy ? "Re-Rendering..." : "Apply Edits & Re-Render Video"}
                                                    </button>
                                                </div>
                                            </div>
                                        </div>
                                    )}

                                    {/* COMPLETION BANNER */}
                                    {!status.running && status.progress === 100 && (
                                        <div className="panel" style={{ borderColor: "var(--emerald-border)", background: "var(--emerald-soft)", padding: "14px 18px", display: "flex", justifyContent: "space-between", alignItems: "center", gap: "12px", flexWrap: "wrap" }}>
                                            <div style={{ display: "flex", alignItems: "center", gap: "10px" }}>
                                                <span className="status-dot" style={{ background: "var(--emerald)", width: "8px", height: "8px" }} />
                                                <div>
                                                    <div className="display" style={{ fontSize: "13.5px", fontWeight: 700, color: "var(--emerald)" }}>Render Complete — Ready for Next Short</div>
                                                    <div style={{ fontSize: "12px", color: "var(--text-2)" }}>Preview your video in the 9:16 monitor on the right or start a new run.</div>
                                                </div>
                                            </div>
                                            <div style={{ display: "flex", gap: "8px" }}>
                                                {status.video_url && (
                                                    <a href={resolveVideoUrl(status.video_url)} target="_blank" rel="noreferrer" className="btn-secondary">
                                                        <IconDownload /> Download MP4
                                                    </a>
                                                )}
                                                <button onClick={resetPipeline} className="btn-record" style={{ padding: "8px 14px", fontSize: "12px" }}><IconRefresh /> Start Next</button>
                                            </div>
                                        </div>
                                    )}

                                    {/* NLE TIMELINE PROGRESS */}
                                    <div className="panel">
                                        <div className="panel-header">
                                            <div>
                                                <div className="panel-title">Render Timeline</div>
                                                <div className="panel-desc">6-stage autonomous production pipeline</div>
                                            </div>
                                            <span className="mono" style={{ fontSize: "13px", fontWeight: 700, color: status.progress === 100 ? "var(--emerald)" : "var(--text-1)" }}>{status.progress}%</span>
                                        </div>
                                        <div className="panel-body">
                                            <div className="timeline-track">
                                                {PIPELINE_STAGES.map((stage) => {
                                                    const isDone = status.progress >= stage.threshold + 12 || status.progress === 100;
                                                    const isActive = !isDone && status.progress >= stage.threshold;
                                                    return (
                                                        <div key={stage.id} className={`timeline-clip ${isDone ? "done" : isActive ? "active" : ""}`}>
                                                            <div style={{ display: "flex", justifyContent: "space-between", alignItems: "center", marginBottom: "4px" }}>
                                                                <span className="mono" style={{ fontSize: "10px", color: "var(--text-3)" }}>0{stage.id}</span>
                                                                <span style={{ color: isDone ? "var(--emerald)" : isActive ? "var(--accent)" : "var(--text-3)" }}>
                                                                    {isDone ? <IconCheck /> : <span className="status-dot" style={{ background: isActive ? "var(--accent)" : "var(--border-strong)" }} />}
                                                                </span>
                                                            </div>
                                                            <div className="display" style={{ fontSize: "12px", fontWeight: 600, color: isDone || isActive ? "var(--text-1)" : "var(--text-3)" }}>
                                                                {stage.label}
                                                            </div>
                                                        </div>
                                                    );
                                                })}
                                            </div>

                                            {status.hook_analysis && (
                                                <div style={{ marginTop: "14px", padding: "12px 14px", borderRadius: "10px", background: "var(--bg-input)", border: "1px solid var(--border)", display: "flex", flexDirection: "column", gap: "8px" }}>
                                                    <div style={{ display: "flex", justifyContent: "space-between", alignItems: "center", gap: "10px", flexWrap: "wrap" }}>
                                                        <div style={{ display: "flex", alignItems: "center", gap: "8px" }}>
                                                            <span
                                                                className="status-dot"
                                                                style={{
                                                                    background:
                                                                        status.hook_analysis.band === "STRONG"
                                                                            ? "var(--emerald)"
                                                                            : status.hook_analysis.band === "WORKABLE"
                                                                            ? "var(--amber)"
                                                                            : "#ef4444",
                                                                }}
                                                            />
                                                            <span className="mono" style={{ fontSize: "11px", fontWeight: 700, color: "var(--text-1)" }}>
                                                                HOOK GRADER · {status.hook_analysis.verdict}/100 ({status.hook_analysis.band})
                                                            </span>
                                                            <span className="mono" style={{ fontSize: "11px", color: "var(--text-3)" }}>
                                                                Formula: {status.hook_analysis.formula}
                                                            </span>
                                                        </div>
                                                        <button
                                                            type="button"
                                                            onClick={() => setActiveTab("tools")}
                                                            className="btn-secondary"
                                                            style={{ padding: "3px 9px", fontSize: "11px" }}
                                                        >
                                                            Open Quality Lab
                                                        </button>
                                                    </div>
                                                    <div style={{ fontSize: "12.5px", color: "var(--text-1)", lineHeight: 1.4 }}>
                                                        &ldquo;{status.hook_analysis.winning_hook}&rdquo;
                                                    </div>
                                                    <div style={{ display: "flex", gap: "12px", flexWrap: "wrap", fontSize: "10.5px" }} className="mono">
                                                        {Object.entries(status.hook_analysis.properties || {}).map(([k, v]) => (
                                                            <span key={k} style={{ color: "var(--text-3)" }}>
                                                                {k}: <strong style={{ color: v >= 72 ? "var(--emerald)" : v >= 50 ? "var(--amber)" : "#ef4444" }}>{v}</strong>
                                                            </span>
                                                        ))}
                                                    </div>
                                                </div>
                                            )}

                                            {selectedPkg && (
                                                <div style={{ marginTop: "12px", padding: "12px 14px", borderRadius: "10px", background: "var(--cobalt-soft)", border: "1px solid var(--cobalt-border)", display: "flex", justifyContent: "space-between", alignItems: "center", gap: "12px", flexWrap: "wrap" }}>
                                                    <div>
                                                        <div style={{ fontSize: "11px", fontWeight: 700, color: "#93c5fd", marginBottom: "2px" }}>
                                                            PAIR CHECK · VARIANT {selectedPkg.variant} · {selectedPkg.pair_check?.score ?? 0}/100 · {selectedPkg.pair_check?.passed ? "PASSED" : "REVIEW"}
                                                        </div>
                                                        <div style={{ fontSize: "13.5px", fontWeight: 600, color: "var(--text-1)" }}>
                                                            {selectedPkg.title} <span className="mono" style={{ fontSize: "11px", color: "var(--text-3)" }}>({selectedPkg.pair_check?.title_length}/60)</span>
                                                        </div>
                                                        {selectedPkg.pair_check?.issues && selectedPkg.pair_check.issues.length > 0 && (
                                                            <div style={{ fontSize: "11px", color: "var(--amber)", marginTop: "3px" }}>
                                                                Note: {selectedPkg.pair_check.issues[0].message}
                                                            </div>
                                                        )}
                                                    </div>
                                                    <span className="mono" style={{ fontSize: "11.5px", padding: "4px 10px", borderRadius: "6px", background: "var(--bg-input)", border: "1px solid var(--border)", color: "var(--amber)" }}>
                                                        Thumb: {selectedPkg.thumbnail_text}
                                                    </span>
                                                </div>
                                            )}
                                        </div>
                                    </div>

                                    {/* LIVE CONSOLE */}
                                    <div className="panel">
                                        <div className="panel-header" style={{ padding: "12px 18px" }}>
                                            <div className="panel-title" style={{ fontSize: "13px" }}>Live Execution Console</div>
                                            <span className="mono" style={{ fontSize: "11px", color: "var(--text-3)" }}>{status.logs.length} lines</span>
                                        </div>
                                        <div className="console">
                                            {status.logs.length === 0 ? (
                                                <div style={{ color: "#52525b" }}>Studio idle. Click &ldquo;Generate &amp; Render Short&rdquo; to begin.</div>
                                            ) : (
                                                status.logs.map((log, i) => (
                                                    <div key={i} style={{ display: "flex", gap: "10px", marginBottom: "3px" }}>
                                                        <span style={{ color: "#3f3f46", userSelect: "none", minWidth: "20px" }}>{i.toString().padStart(2, "0")}</span>
                                                        <span style={{ color: log.includes("ERROR") ? "#f87171" : log.includes("complete") || log.includes("successful") ? "#34d399" : "#d4d4d8", wordBreak: "break-word" }}>{log}</span>
                                                    </div>
                                                ))
                                            )}
                                        </div>
                                    </div>
                                </div>

                                {/* RIGHT ZONE: ADAPTIVE VIDEO MONITOR */}
                                <div className="panel" style={{ padding: "18px 16px" }}>
                                    <div style={{ display: "flex", justifyContent: "space-between", alignItems: "center", marginBottom: "14px", padding: "0 4px" }}>
                                        <div>
                                            <div className="panel-title" style={{ fontSize: "13px" }}>{aspectRatio} Studio Monitor</div>
                                            <div style={{ fontSize: "11px", color: "var(--text-3)" }}>Live playback &amp; format preview</div>
                                        </div>
                                        <span className="mono" style={{ fontSize: "10.5px", color: "var(--text-3)", padding: "2px 6px", border: "1px solid var(--border)", borderRadius: "4px" }}>{activeArMeta.dims}</span>
                                    </div>

                                    <div className="phone-bezel" style={{ borderRadius: aspectRatio === "16:9" ? "12px" : undefined, padding: aspectRatio === "16:9" ? "6px" : undefined }}>
                                        <div className="phone-screen" style={{ aspectRatio: activeArMeta.cssRatio, borderRadius: aspectRatio === "16:9" ? "8px" : undefined }}>
                                            {latestVideoUrl && !status.running ? (
                                                <video
                                                    key={latestVideoUrl}
                                                    src={resolveVideoUrl(latestVideoUrl)}
                                                    controls
                                                    playsInline
                                                    style={{ width: "100%", height: "100%", objectFit: "cover", background: "#000" }}
                                                />
                                            ) : (
                                                <>
                                                    <div style={{ padding: "16px 14px", display: "flex", justifyContent: "space-between", alignItems: "center" }}>
                                                        <span className="mono" style={{ fontSize: "10px", color: "#9ca3af" }}>SHORTS PREVIEW</span>
                                                        <span className="status-dot" style={{ background: status.running ? "#ef4444" : "#10b981" }} />
                                                    </div>
                                                    <div style={{ padding: "0 18px", textAlign: "center" }}>
                                                        <div className="display" style={{ fontSize: "20px", fontWeight: 800, color: "#fbbf24", textTransform: "uppercase", lineHeight: 1.2, textShadow: "0 2px 14px rgba(0,0,0,0.8)" }}>
                                                            {selectedPkg?.thumbnail_text || (status.running ? `RENDERING ${status.progress}%` : "READY TO RENDER")}
                                                        </div>
                                                        <div style={{ fontSize: "11.5px", color: "#9ca3af", marginTop: "8px" }}>
                                                            {status.running ? "Synthesizing audio, visuals & karaoke captions..." : "Your rendered Short will play right here."}
                                                        </div>
                                                    </div>
                                                    <div style={{ padding: "14px", background: "linear-gradient(180deg, transparent, rgba(0,0,0,0.85))" }}>
                                                        <div style={{ fontSize: "12px", fontWeight: 600, color: "#ffffff", lineHeight: 1.35 }}>
                                                            {selectedPkg?.title || topic || "Auto-Viral YouTube Short"}
                                                        </div>
                                                        <div style={{ fontSize: "10.5px", color: "#9ca3af", marginTop: "4px" }}>
                                                            @{ytStatus.channel_title || activeChromeProfile || "yourchannel"} · Shorts
                                                        </div>
                                                    </div>
                                                </>
                                            )}
                                        </div>
                                    </div>

                                    {latestVideoUrl && (
                                        <div style={{ marginTop: "14px", display: "flex", justifyContent: "center" }}>
                                            <a href={resolveVideoUrl(latestVideoUrl)} target="_blank" rel="noreferrer" className="btn-secondary" style={{ width: "100%" }}>
                                                <IconDownload /> Download Latest MP4
                                            </a>
                                        </div>
                                    )}
                                </div>
                            </div>
                        </div>
                    )}

                    {/* TAB 1B: CREATOR QUALITY LAB */}
                    {activeTab === "tools" && (
                        <QualityLabPanel
                            apiFetch={apiFetch}
                            initialTitle={selectedPkg?.title}
                            initialThumb={selectedPkg?.thumbnail_text}
                        />
                    )}

                    {/* TAB 2: VISUAL VIDEO ARCHIVE GRID */}
                    {activeTab === "history" && (
                        <div style={{ maxWidth: "1220px", margin: "0 auto" }}>
                            <div style={{ display: "flex", justifyContent: "space-between", alignItems: "center", marginBottom: "18px", flexWrap: "wrap", gap: "12px" }}>
                                <div>
                                    <div className="display" style={{ fontSize: "16px", fontWeight: 700 }}>Generated Shorts ({jobs.length})</div>
                                    <div style={{ fontSize: "12px", color: "var(--text-3)" }}>Preview, download, publish, and track analytics from Supabase.</div>
                                </div>
                                <div style={{ display: "flex", gap: "8px" }}>
                                    <button onClick={syncAnalytics} disabled={syncingAnalytics} className="btn-secondary">
                                        {syncingAnalytics ? "Syncing..." : "Sync YouTube Analytics"}
                                    </button>
                                    <button onClick={loadJobs} className="btn-secondary"><IconRefresh /> Refresh</button>
                                </div>
                            </div>

                            {jobsLoading ? (
                                <div className="panel" style={{ padding: "48px", textAlign: "center", color: "var(--text-3)" }}>Loading video archive...</div>
                            ) : jobs.length === 0 ? (
                                <div className="panel" style={{ padding: "56px", textAlign: "center", color: "var(--text-3)" }}>No videos generated yet.</div>
                            ) : (
                                <div className="archive-grid">
                                    {jobs.map((job) => {
                                        const pkg = job.packaging?.selected || job.metadata?.packaging?.selected;
                                        const ytUrl = job.metadata?.youtube_url;
                                        const stats = job.analytics;
                                        return (
                                            <div key={job.id} className="video-card">
                                                <div style={{ height: "170px", background: "#090a0e", position: "relative", borderBottom: "1px solid var(--border)" }}>
                                                    {job.video_url ? (
                                                        <video src={resolveVideoUrl(job.video_url)} controls preload="metadata" style={{ width: "100%", height: "100%", objectFit: "cover" }} />
                                                    ) : (
                                                        <div style={{ height: "100%", display: "flex", alignItems: "center", justifyContent: "center", color: "var(--text-3)", fontSize: "12px" }}>
                                                            {job.status === "failed" ? "Render failed" : "No video file"}
                                                        </div>
                                                    )}
                                                    <span style={{ position: "absolute", top: "10px", right: "10px", padding: "3px 8px", borderRadius: "999px", fontSize: "10.5px", fontWeight: 700, background: "rgba(0,0,0,0.72)", color: job.status === "completed" ? "var(--emerald)" : job.status === "failed" ? "#f87171" : "var(--amber)", border: "1px solid rgba(255,255,255,0.12)" }}>
                                                        {String(job.status || "unknown").toUpperCase()}
                                                    </span>
                                                </div>

                                                <div style={{ padding: "14px 16px", flex: 1, display: "flex", flexDirection: "column", justifyContent: "space-between", gap: "10px" }}>
                                                    <div>
                                                        <div className="display" style={{ fontSize: "13.5px", fontWeight: 700, color: "var(--text-1)", lineHeight: 1.35 }}>
                                                            {job.metadata?.title || job.topic}
                                                        </div>
                                                        <div style={{ fontSize: "11.5px", color: "var(--text-3)", marginTop: "4px" }}>
                                                            {job.created_at ? new Date(job.created_at).toLocaleString() : ""}
                                                        </div>
                                                        {pkg && (
                                                            <div className="mono" style={{ fontSize: "11px", color: "var(--amber)", marginTop: "6px" }}>
                                                                Thumb: {pkg.thumbnail_text}
                                                            </div>
                                                        )}
                                                        {stats && stats.views !== undefined && (
                                                            <div className="mono" style={{ fontSize: "11px", color: "var(--emerald)", marginTop: "4px" }}>
                                                                {stats.views} views · {stats.likes ?? 0} likes · {stats.comments ?? 0} comments
                                                            </div>
                                                        )}
                                                        {job.error_message && (
                                                            <div className="mono" style={{ fontSize: "11px", color: "#f87171", marginTop: "4px" }}>
                                                                {job.error_message.slice(0, 80)}
                                                            </div>
                                                        )}
                                                    </div>

                                                    <div style={{ display: "flex", gap: "8px", paddingTop: "8px", borderTop: "1px solid var(--border)" }}>
                                                        {ytUrl ? (
                                                            <a href={ytUrl} target="_blank" rel="noreferrer" className="btn-record" style={{ flex: 1, padding: "7px 10px", fontSize: "12px" }}>YouTube</a>
                                                        ) : (
                                                            job.status === "completed" && job.video_url && ytStatus.connected && (
                                                                <button onClick={() => publishJob(job.id)} disabled={publishingJobId === job.id} className="btn-record" style={{ flex: 1, padding: "7px 10px", fontSize: "12px" }}>
                                                                    {publishingJobId === job.id ? "Uploading..." : "Publish"}
                                                                </button>
                                                            )
                                                        )}
                                                        {job.video_url && (
                                                            <a href={resolveVideoUrl(job.video_url)} target="_blank" rel="noreferrer" className="btn-secondary" style={{ flex: 1, padding: "7px 10px", fontSize: "12px" }}>
                                                                <IconDownload /> MP4
                                                            </a>
                                                        )}
                                                    </div>
                                                </div>
                                            </div>
                                        );
                                    })}
                                </div>
                            )}
                        </div>
                    )}

                    {/* TAB 3: SUB-TABBED PRO SETTINGS */}
                    {activeTab === "settings" && (
                        <div style={{ maxWidth: "1020px", margin: "0 auto", display: "flex", flexDirection: "column", gap: "18px" }}>
                            <div style={{ display: "flex", justifyContent: "space-between", alignItems: "center", flexWrap: "wrap", gap: "12px" }}>
                                <div className="segmented">
                                    <button type="button" onClick={() => setSettingsSection("credentials")} className={`seg-btn ${settingsSection === "credentials" ? "active" : ""}`}>Credentials ({configuredKeysCount})</button>
                                    <button type="button" onClick={() => setSettingsSection("engines")} className={`seg-btn ${settingsSection === "engines" ? "active" : ""}`}>Engines &amp; Pipeline</button>
                                    <button type="button" onClick={() => setSettingsSection("persona")} className={`seg-btn ${settingsSection === "persona" ? "active" : ""}`}>Channel Persona</button>
                                    <button type="button" onClick={() => setSettingsSection("publishing")} className={`seg-btn ${settingsSection === "publishing" ? "active" : ""}`}>YouTube &amp; Autopilot</button>
                                </div>
                                <button onClick={saveSettings} className="btn-record" style={{ padding: "8px 18px", fontSize: "12.5px" }}>Save All Settings</button>
                            </div>

                            {settingsSection === "credentials" && (
                                <div className="panel">
                                    <div className="panel-header">
                                        <div>
                                            <div className="panel-title">API Keys &amp; Credentials</div>
                                            <div className="panel-desc">Encrypted per user in Supabase. Click the eye icon to reveal any key.</div>
                                        </div>
                                        <span className="mono" style={{ fontSize: "12px", color: "var(--emerald)" }}>{configuredKeysCount} / {CREDENTIAL_FIELDS.length} configured</span>
                                    </div>
                                    <div>
                                        {CREDENTIAL_FIELDS.map((field) => {
                                            const isSet = Boolean(settings.api_keys[field.id]?.trim());
                                            const isVisible = Boolean(visibleKeys[field.id]);
                                            return (
                                                <div key={field.id} className="list-row" style={{ flexWrap: "wrap" }}>
                                                    <div style={{ flex: "0 0 290px", minWidth: "240px" }}>
                                                        <div style={{ display: "flex", alignItems: "center", gap: "8px", fontSize: "13px", fontWeight: 600, color: "var(--text-1)" }}>
                                                            <span className="status-dot" style={{ background: isSet ? "var(--emerald)" : "var(--border-strong)" }} />
                                                            {field.label}
                                                        </div>
                                                        <div style={{ fontSize: "11.5px", color: "var(--text-3)", marginTop: "2px", paddingLeft: "15px" }}>{field.desc}</div>
                                                    </div>
                                                    <div className="input-wrap" style={{ flex: 1, minWidth: "240px" }}>
                                                        <input
                                                            type={isVisible ? "text" : "password"}
                                                            placeholder="Not configured"
                                                            className="input"
                                                            value={settings.api_keys[field.id] || ""}
                                                            onChange={(e) => setSettings({ ...settings, api_keys: { ...settings.api_keys, [field.id]: e.target.value } })}
                                                        />
                                                        <button type="button" onClick={() => toggleKeyVisibility(field.id)} className="icon-btn" aria-label={isVisible ? "Hide key" : "Show key"}>
                                                            <IconEye open={isVisible} />
                                                        </button>
                                                    </div>
                                                </div>
                                            );
                                        })}
                                    </div>
                                </div>
                            )}

                            {settingsSection === "engines" && (
                                <div className="panel">
                                    <div className="panel-header">
                                        <div>
                                            <div className="panel-title">Generation Engines &amp; Pipeline Defaults</div>
                                            <div className="panel-desc">Choose your TTS engine, image provider, and default render settings.</div>
                                        </div>
                                    </div>

                                    <div className="list-row" style={{ flexWrap: "wrap" }}>
                                        <div style={{ flex: "0 0 220px" }}>
                                            <div style={{ fontSize: "13px", fontWeight: 600 }}>Voiceover Engine (TTS)</div>
                                            <div style={{ fontSize: "11.5px", color: "var(--text-3)" }}>Edge TTS auto-falls back to Gemini TTS</div>
                                        </div>
                                        <div style={{ flex: 1, display: "flex", flexDirection: "column", gap: "10px" }}>
                                            <div className="choice-grid">
                                                {TTS_BACKENDS.map((b) => (
                                                    <button key={b.id} type="button" onClick={() => setSettings({ ...settings, tts: { ...settings.tts, backend: b.id } })} className={`choice-btn ${settings.tts.backend === b.id ? "active" : ""}`}>{b.label}</button>
                                                ))}
                                            </div>
                                            <div style={{ display: "grid", gridTemplateColumns: "1fr 1fr", gap: "10px" }}>
                                                <select className="input" value={settings.tts.edge_tts_voice} onChange={(e) => setSettings({ ...settings, tts: { ...settings.tts, edge_tts_voice: e.target.value } })}>
                                                    {["hi-IN-MadhurNeural", "hi-IN-SwaraNeural", "en-US-GuyNeural", "en-US-JennyNeural"].map((v) => <option key={v}>{v}</option>)}
                                                </select>
                                                <input className="input" placeholder="ElevenLabs Voice ID" value={settings.tts.elevenlabs_voice_id || ""} onChange={(e) => setSettings({ ...settings, tts: { ...settings.tts, elevenlabs_voice_id: e.target.value } })} />
                                            </div>
                                        </div>
                                    </div>

                                    <div className="list-row" style={{ flexWrap: "wrap" }}>
                                        <div style={{ flex: "0 0 220px" }}>
                                            <div style={{ fontSize: "13px", fontWeight: 600 }}>Visual Mode (CPU-Friendly)</div>
                                            <div style={{ fontSize: "11.5px", color: "var(--text-3)" }}>Real HD stock video clips or AI images</div>
                                        </div>
                                        <div style={{ flex: 1, display: "flex", flexDirection: "column", gap: "10px" }}>
                                            <div className="segmented" style={{ width: "fit-content" }}>
                                                <button
                                                    type="button"
                                                    onClick={() => setSettings({ ...settings, video: { ...(settings.video || { backend: "ytdlp_broll", fallback: "archive_org" }), visual_mode: "ai_images" } })}
                                                    className={`seg-btn ${(settings.video?.visual_mode || "ai_images") === "ai_images" ? "active" : ""}`}
                                                >
                                                    AI Visuals + Dynamic Motion (Best Match)
                                                </button>
                                                <button
                                                    type="button"
                                                    onClick={() => setSettings({ ...settings, video: { ...(settings.video || { backend: "ytdlp_broll", fallback: "archive_org" }), visual_mode: "real_video" } })}
                                                    className={`seg-btn ${settings.video?.visual_mode === "real_video" ? "active" : ""}`}
                                                >
                                                    YouTube B-Roll Clips (Zero-Key)
                                                </button>
                                            </div>
                                            {settings.video?.visual_mode === "real_video" && (
                                                <div className="choice-grid">
                                                    {VIDEO_BACKENDS.map((b) => (
                                                        <button
                                                            key={b.id}
                                                            type="button"
                                                            onClick={() => setSettings({ ...settings, video: { ...(settings.video || { visual_mode: "real_video", fallback: "archive_org" }), backend: b.id } })}
                                                            className={`choice-btn ${(settings.video?.backend || "ytdlp_broll") === b.id ? "active" : ""}`}
                                                        >
                                                            {b.label}
                                                        </button>
                                                    ))}
                                                </div>
                                            )}
                                        </div>
                                    </div>

                                    <div className="list-row" style={{ flexWrap: "wrap" }}>
                                        <div style={{ flex: "0 0 220px" }}>
                                            <div style={{ fontSize: "13px", fontWeight: 600 }}>AI Image Fallback Engine</div>
                                            <div style={{ fontSize: "11.5px", color: "var(--text-3)" }}>Used in AI Images mode or fallback</div>
                                        </div>
                                        <div className="choice-grid" style={{ flex: 1 }}>
                                            {IMAGE_BACKENDS.map((b) => (
                                                <button key={b.id} type="button" onClick={() => setSettings({ ...settings, image: { ...settings.image, backend: b.id } })} className={`choice-btn ${settings.image.backend === b.id ? "active" : ""}`}>{b.label}</button>
                                            ))}
                                        </div>
                                    </div>

                                    <div className="list-row" style={{ flexWrap: "wrap" }}>
                                        <div style={{ flex: "0 0 220px" }}>
                                            <div style={{ fontSize: "13px", fontWeight: 600 }}>Render Parameters</div>
                                            <div style={{ fontSize: "11.5px", color: "var(--text-3)" }}>Model, language, scenes &amp; visibility</div>
                                        </div>
                                        <div style={{ flex: 1, display: "grid", gridTemplateColumns: "repeat(auto-fit, minmax(135px, 1fr))", gap: "10px" }}>
                                            <select className="input" value={settings.pipeline.gemini_model || "gemini-2.5-flash"} onChange={(e) => setSettings({ ...settings, pipeline: { ...settings.pipeline, gemini_model: e.target.value } })}>
                                                <option value="gemini-1.5-flash">gemini-1.5-flash</option>
                                                <option value="gemini-2.0-flash">gemini-2.0-flash</option>
                                                <option value="gemini-2.5-flash">gemini-2.5-flash</option>
                                            </select>
                                            <select className="input" value={settings.pipeline.language} onChange={(e) => setSettings({ ...settings, pipeline: { ...settings.pipeline, language: e.target.value } })}>
                                                <option value="hi">Hindi (hi)</option>
                                                <option value="en">English (en)</option>
                                                <option value="bn">Bengali (bn)</option>
                                            </select>
                                            <select className="input" value={settings.image.image_count} onChange={(e) => setSettings({ ...settings, image: { ...settings.image, image_count: parseInt(e.target.value, 10) } })}>
                                                {["4", "6", "8", "10"].map((c) => <option key={c} value={c}>{c} scenes</option>)}
                                            </select>
                                            <select className="input" value={settings.pipeline.aspect_ratio || "9:16"} onChange={(e) => { setSettings({ ...settings, pipeline: { ...settings.pipeline, aspect_ratio: e.target.value } }); setAspectRatio(e.target.value); }}>
                                                {ASPECT_RATIO_OPTIONS.map((ar) => <option key={ar.id} value={ar.id}>{ar.label} ({ar.dims})</option>)}
                                            </select>
                                            <select className="input" value={settings.pipeline.upload_mode} onChange={(e) => setSettings({ ...settings, pipeline: { ...settings.pipeline, upload_mode: e.target.value } })}>
                                                <option value="public">Public</option>
                                                <option value="unlisted">Unlisted</option>
                                                <option value="private">Private</option>
                                                <option value="draft">Draft</option>
                                            </select>
                                        </div>
                                    </div>

                                    <div className="list-row">
                                        <div>
                                            <div style={{ fontSize: "13px", fontWeight: 600 }}>Auto-Publish to YouTube</div>
                                            <div style={{ fontSize: "11.5px", color: "var(--text-3)" }}>Automatically upload as soon as rendering finishes</div>
                                        </div>
                                        <input type="checkbox" checked={Boolean(settings.pipeline.auto_publish)} onChange={(e) => setSettings({ ...settings, pipeline: { ...settings.pipeline, auto_publish: e.target.checked } })} style={{ width: "17px", height: "17px", accentColor: "var(--accent)", cursor: "pointer" }} />
                                    </div>
                                </div>
                            )}

                            {settingsSection === "persona" && (
                                <div className="panel">
                                    <div className="panel-header">
                                        <div>
                                            <div className="panel-title">Channel Voice Persona (voice.md)</div>
                                            <div className="panel-desc">Injected into Gemini 2.5 Flash so every script matches your brand style.</div>
                                        </div>
                                    </div>
                                    <div className="panel-body" style={{ display: "grid", gridTemplateColumns: "1fr 1fr", gap: "14px" }}>
                                        <div style={{ gridColumn: "1 / -1" }}>
                                            <label style={{ display: "block", fontSize: "12px", color: "var(--text-2)", marginBottom: "6px" }}>Niche Keywords (comma-separated)</label>
                                            <input className="input" value={Array.isArray(settings.channel_voice?.niche_keywords) ? settings.channel_voice.niche_keywords.join(", ") : ""} onChange={(e) => setSettings({ ...settings, channel_voice: { ...settings.channel_voice, niche_keywords: e.target.value.split(",").map((s) => s.trim()).filter(Boolean) } })} />
                                        </div>
                                        <div>
                                            <label style={{ display: "block", fontSize: "12px", color: "var(--text-2)", marginBottom: "6px" }}>Target Audience</label>
                                            <input className="input" value={settings.channel_voice?.audience || ""} onChange={(e) => setSettings({ ...settings, channel_voice: { ...settings.channel_voice, audience: e.target.value } })} />
                                        </div>
                                        <div>
                                            <label style={{ display: "block", fontSize: "12px", color: "var(--text-2)", marginBottom: "6px" }}>Language Style</label>
                                            <input className="input" value={settings.channel_voice?.language_style || ""} onChange={(e) => setSettings({ ...settings, channel_voice: { ...settings.channel_voice, language_style: e.target.value } })} />
                                        </div>
                                        <div>
                                            <label style={{ display: "block", fontSize: "12px", color: "var(--text-2)", marginBottom: "6px" }}>Hook Style</label>
                                            <input className="input" value={settings.channel_voice?.hook_style || ""} onChange={(e) => setSettings({ ...settings, channel_voice: { ...settings.channel_voice, hook_style: e.target.value } })} />
                                        </div>
                                        <div>
                                            <label style={{ display: "block", fontSize: "12px", color: "var(--text-2)", marginBottom: "6px" }}>Closing CTA</label>
                                            <input className="input" value={settings.channel_voice?.cta || ""} onChange={(e) => setSettings({ ...settings, channel_voice: { ...settings.channel_voice, cta: e.target.value } })} />
                                        </div>
                                    </div>
                                </div>
                            )}

                            {settingsSection === "publishing" && (
                                <div className="panel">
                                    <div className="panel-header">
                                        <div>
                                            <div className="panel-title">YouTube Publishing &amp; Autopilot Schedule</div>
                                            <div className="panel-desc">Manage OAuth, local Chrome profiles, and hands-free scheduling.</div>
                                        </div>
                                    </div>

                                    <div className="list-row" style={{ flexWrap: "wrap" }}>
                                        <div>
                                            <div style={{ fontSize: "13px", fontWeight: 600 }}>YouTube Cloud OAuth</div>
                                            <div style={{ fontSize: "11.5px", color: "var(--text-3)" }}>{ytStatus.connected ? `Connected: ${ytStatus.channel_title || "Channel"}` : "Not connected — using Chrome profile fallback"}</div>
                                        </div>
                                        {ytStatus.connected ? (
                                            <button onClick={disconnectYouTubeOAuth} className="btn-danger">Disconnect</button>
                                        ) : (
                                            <button onClick={connectYouTubeOAuth} className="btn-secondary">Connect YouTube</button>
                                        )}
                                    </div>

                                    <div className="list-row" style={{ flexWrap: "wrap" }}>
                                        <div style={{ flex: "0 0 220px" }}>
                                            <div style={{ fontSize: "13px", fontWeight: 600 }}>Local Chrome Profiles</div>
                                            <div style={{ fontSize: "11.5px", color: "var(--text-3)" }}>Stored in D:\ChromeProfiles</div>
                                        </div>
                                        <div style={{ flex: 1, display: "flex", flexDirection: "column", gap: "10px" }}>
                                            <div className="choice-grid">
                                                {settings.pipeline.chrome_profiles?.length > 0 ? (
                                                    settings.pipeline.chrome_profiles.map((p, idx) => (
                                                        <button key={idx} type="button" onClick={() => setSettings({ ...settings, pipeline: { ...settings.pipeline, active_profile_index: idx } })} className={`choice-btn ${settings.pipeline.active_profile_index === idx ? "active" : ""}`}>{p.name}</button>
                                                    ))
                                                ) : (
                                                    <span style={{ fontSize: "12px", color: "var(--text-3)" }}>No profiles configured</span>
                                                )}
                                                {settings.pipeline.chrome_profiles?.length > 0 && (
                                                    <button onClick={() => removeProfile(settings.pipeline.active_profile_index)} className="btn-danger" style={{ padding: "5px 10px", fontSize: "11.5px" }}>Remove</button>
                                                )}
                                            </div>
                                            <div style={{ display: "flex", gap: "8px" }}>
                                                <input type="text" className="input" placeholder="New profile name" value={profileName} onChange={(e) => setProfileName(e.target.value)} />
                                                <button onClick={setupNewProfile} disabled={launchingProfile} className="btn-secondary">{launchingProfile ? "Opening..." : "Setup"}</button>
                                                <button onClick={scanExistingProfiles} className="btn-secondary">Scan D:\</button>
                                            </div>
                                        </div>
                                    </div>

                                    <div className="list-row" style={{ flexWrap: "wrap" }}>
                                        <div style={{ flex: "0 0 220px" }}>
                                            <div style={{ fontSize: "13px", fontWeight: 600 }}>Autopilot Scheduler</div>
                                            <div style={{ fontSize: "11.5px", color: "var(--text-3)" }}>Automated recurring Shorts</div>
                                        </div>
                                        <div style={{ flex: 1, display: "flex", flexDirection: "column", gap: "10px" }}>
                                            <div style={{ display: "grid", gridTemplateColumns: "1fr 80px 80px 1fr", gap: "8px" }}>
                                                <select className="input" value={schedule.cadence} onChange={(e) => setSchedule({ ...schedule, cadence: e.target.value })}>
                                                    <option value="hourly">Hourly</option>
                                                    <option value="daily">Daily</option>
                                                    <option value="weekdays">Weekdays</option>
                                                </select>
                                                <input type="number" min={0} max={23} className="input" value={schedule.run_hour} onChange={(e) => setSchedule({ ...schedule, run_hour: parseInt(e.target.value, 10) || 0 })} />
                                                <input type="number" min={0} max={59} className="input" value={schedule.run_minute} onChange={(e) => setSchedule({ ...schedule, run_minute: parseInt(e.target.value, 10) || 0 })} />
                                                <input className="input" value={schedule.timezone} onChange={(e) => setSchedule({ ...schedule, timezone: e.target.value })} />
                                            </div>
                                            <div style={{ display: "flex", justifyContent: "space-between", alignItems: "center", flexWrap: "wrap", gap: "10px" }}>
                                                <div style={{ display: "flex", gap: "16px", fontSize: "12.5px", color: "var(--text-2)" }}>
                                                    <label style={{ display: "inline-flex", alignItems: "center", gap: "6px", cursor: "pointer" }}>
                                                        <input type="checkbox" checked={Boolean(schedule.enabled)} onChange={(e) => setSchedule({ ...schedule, enabled: e.target.checked })} style={{ accentColor: "var(--emerald)" }} />
                                                        Enable Autopilot
                                                    </label>
                                                    <label style={{ display: "inline-flex", alignItems: "center", gap: "6px", cursor: "pointer" }}>
                                                        <input type="checkbox" checked={Boolean(schedule.auto_publish)} onChange={(e) => setSchedule({ ...schedule, auto_publish: e.target.checked })} style={{ accentColor: "var(--emerald)" }} />
                                                        Auto-Publish
                                                    </label>
                                                </div>
                                                <button onClick={saveSchedule} className="btn-secondary">Save Schedule</button>
                                            </div>
                                        </div>
                                    </div>
                                </div>
                            )}
                        </div>
                    )}
                </main>
            </div>
        </div>
    );
}
