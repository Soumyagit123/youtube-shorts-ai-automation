"use client";

import { useState, useEffect, useCallback } from "react";
import { useAuth } from "@/context/AuthContext";
import { supabase } from "@/lib/supabase";

const API_BASE = process.env.NEXT_PUBLIC_API_URL || "http://localhost:8000";
const WS_BASE = API_BASE.replace(/^http/, "ws");

interface PairCheckResult {
    passed: boolean;
    score: number;
    title_length: number;
    mobile_fit: boolean;
    no_repeated_words: boolean;
    repeated_words: string[];
    thumb_punchy: boolean;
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

interface PipelineStatus {
    running: boolean;
    progress: number;
    logs: string[];
    video_url: string | null;
    packaging?: PackagingData | null;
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
    pipeline: {
        language: string;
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

const PIPELINE_STAGES = [
    { id: 1, label: "Outlier", threshold: 10 },
    { id: 2, label: "Script", threshold: 28 },
    { id: 3, label: "Voice", threshold: 45 },
    { id: 4, label: "Visuals", threshold: 65 },
    { id: 5, label: "Render", threshold: 82 },
    { id: 6, label: "Publish", threshold: 96 },
];

const QUICK_TOPICS = [
    "3 Free AI Agents Replacing Paid Software",
    "Why Developers Are Switching to Local AI",
    "Hidden Gemini 2.5 Trick Nobody Knows",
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
    const [activeTab, setActiveTab] = useState<"pipeline" | "settings" | "history">("pipeline");
    const [settingsSection, setSettingsSection] = useState<"credentials" | "engines" | "persona" | "publishing">("credentials");
    const [status, setStatus] = useState<PipelineStatus>({ running: false, progress: 0, logs: [], video_url: null, packaging: null });
    const [jobs, setJobs] = useState<VideoJob[]>([]);
    const [jobsLoading, setJobsLoading] = useState(false);
    const [publishingJobId, setPublishingJobId] = useState<string | null>(null);
    const [syncingAnalytics, setSyncingAnalytics] = useState(false);
    const [ytStatus, setYtStatus] = useState<YouTubeOAuthStatus>({ connected: false, channel_id: "", channel_title: "" });
    const [topic, setTopic] = useState("");
    const [autoTrending, setAutoTrending] = useState(false);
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
        pipeline: { language: "hi", upload_mode: "unlisted", output_folder: "output", gemini_model: "gemini-2.5-flash", active_profile_index: 0, chrome_profiles: [], trim_silence: true, auto_publish: true },
        channel_voice: {
            channel_name: "",
            niche_keywords: ["AI tools", "tech automation", "AI agents"],
            audience: "India, 18-30, Tech & Creators",
            language_style: "Hinglish",
            tone: "High-energy, punchy, curiosity-driven",
            hook_style: "Shocking stat or personal test",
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

    useEffect(() => {
        if (!user) return;
        let intervalId: ReturnType<typeof setInterval> | undefined;
        let ws: WebSocket | null = null;

        const fetchStatus = async () => {
            try {
                const res = await apiFetch("/api/pipeline/status");
                if (res.ok) setStatus(await res.json());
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
                    if (line.includes("Process complete!") || line.includes("CRITICAL ERROR:") || line.includes("Pipeline aborted")) {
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
    }, [status.running, activeTab, user, session?.access_token, apiFetch]);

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
                        pipeline: { ...prev.pipeline, ...(data.pipeline || {}) },
                        channel_voice: { ...prev.channel_voice, ...(data.channel_voice || {}) },
                    }));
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

    const runPipeline = async () => {
        const currentTopic = topic;
        setStatus({ running: true, progress: 0, logs: ["[INFO] Starting sequence..."], video_url: null, packaging: null });
        const res = await apiFetch("/api/pipeline/run", {
            method: "POST",
            headers: { "Content-Type": "application/json" },
            body: JSON.stringify({ topic: autoTrending ? null : currentTopic, language: settings.pipeline.language, mode: runMode }),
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
                            {activeTab === "pipeline" ? "Production Studio" : activeTab === "history" ? "Video Archive" : "Settings & Integrations"}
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
                                            <input
                                                type="text"
                                                value={topic}
                                                onChange={(e) => setTopic(e.target.value)}
                                                disabled={autoTrending}
                                                placeholder={autoTrending ? "Auto-Viral Outlier discovery will choose the highest-scoring topic..." : "Enter your YouTube Short topic..."}
                                                className="input"
                                                style={{ padding: "11px 14px", fontSize: "13.5px", opacity: autoTrending ? 0.55 : 1 }}
                                            />

                                            {!autoTrending && (
                                                <div style={{ display: "flex", gap: "6px", flexWrap: "wrap", alignItems: "center" }}>
                                                    <span style={{ fontSize: "11px", color: "var(--text-3)", marginRight: "4px" }}>Quick ideas:</span>
                                                    {QUICK_TOPICS.map((idea) => (
                                                        <button key={idea} type="button" onClick={() => setTopic(idea)} className="choice-btn" style={{ padding: "4px 10px", fontSize: "11.5px" }}>
                                                            {idea}
                                                        </button>
                                                    ))}
                                                </div>
                                            )}

                                            <div style={{ display: "flex", alignItems: "center", justifyContent: "space-between", gap: "10px", paddingTop: "6px", flexWrap: "wrap" }}>
                                                <div style={{ display: "flex", gap: "8px" }}>
                                                    <button onClick={runPipeline} disabled={status.running} className="btn-record">
                                                        <IconPlay size={12} /> {status.running ? "Rendering Short..." : "Generate & Render Short"}
                                                    </button>
                                                    {status.running ? (
                                                        <button onClick={abortPipeline} className="btn-danger"><IconStop /> Abort</button>
                                                    ) : (
                                                        (status.progress > 0 || status.logs.length > 0) && (
                                                            <button onClick={resetPipeline} className="btn-secondary"><IconRefresh /> New Short</button>
                                                        )
                                                    )}
                                                </div>
                                                <span className="mono" style={{ fontSize: "11.5px", color: "var(--text-3)" }}>
                                                    {settings.image.image_count} scenes · {settings.pipeline.language.toUpperCase()} · {settings.pipeline.upload_mode}
                                                </span>
                                            </div>
                                        </div>
                                    </div>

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

                                            {selectedPkg && (
                                                <div style={{ marginTop: "14px", padding: "12px 14px", borderRadius: "10px", background: "var(--cobalt-soft)", border: "1px solid var(--cobalt-border)", display: "flex", justifyContent: "space-between", alignItems: "center", gap: "12px", flexWrap: "wrap" }}>
                                                    <div>
                                                        <div style={{ fontSize: "11px", fontWeight: 700, color: "#93c5fd", marginBottom: "2px" }}>
                                                            PAIR CHECK · VARIANT {selectedPkg.variant} · {selectedPkg.pair_check?.passed ? "PASSED" : "REVIEW"}
                                                        </div>
                                                        <div style={{ fontSize: "13.5px", fontWeight: 600, color: "var(--text-1)" }}>
                                                            {selectedPkg.title} <span className="mono" style={{ fontSize: "11px", color: "var(--text-3)" }}>({selectedPkg.pair_check?.title_length}/60)</span>
                                                        </div>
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

                                {/* RIGHT ZONE: 9:16 VERTICAL SHORTS MONITOR */}
                                <div className="panel" style={{ padding: "18px 16px" }}>
                                    <div style={{ display: "flex", justifyContent: "space-between", alignItems: "center", marginBottom: "14px", padding: "0 4px" }}>
                                        <div>
                                            <div className="panel-title" style={{ fontSize: "13px" }}>9:16 Shorts Monitor</div>
                                            <div style={{ fontSize: "11px", color: "var(--text-3)" }}>Live playback &amp; feed preview</div>
                                        </div>
                                        <span className="mono" style={{ fontSize: "10.5px", color: "var(--text-3)", padding: "2px 6px", border: "1px solid var(--border)", borderRadius: "4px" }}>1080×1920</span>
                                    </div>

                                    <div className="phone-bezel">
                                        <div className="phone-screen">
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
                                            <div style={{ fontSize: "13px", fontWeight: 600 }}>Visuals Engine (Images)</div>
                                            <div style={{ fontSize: "11.5px", color: "var(--text-3)" }}>Cloudflare FLUX gives ~250 free/day</div>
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
