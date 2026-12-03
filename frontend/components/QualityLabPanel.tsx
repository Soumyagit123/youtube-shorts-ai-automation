"use client";

import { useState } from "react";

interface HookScoreItem {
    hook: string;
    properties: Record<string, number>;
    verdict: number;
    band: string;
    formula: string;
    matched_patterns: number;
    weakest: string;
    fix_tip: string;
}

interface TitleLintResult {
    passed: boolean;
    score: number;
    title_length: number;
    mobile_fit: boolean;
    mobile_head?: string;
    no_repeated_words: boolean;
    repeated_words: string[];
    thumb_punchy: boolean;
    all_caps_count?: number;
    vague_words?: string[];
    has_concrete_figure?: boolean;
    front_loaded?: boolean;
    issues?: { kind: string; message: string }[];
    good?: string[];
}

interface TranscriptToolResult {
    edl: {
        duration: number;
        cue_count: number;
        floor: number;
        cuts: { kind: string; start: number; end: number; why: string }[];
        removed: number;
        out: number;
        saved_pct: number;
    };
    chapters: {
        valid: boolean;
        chapters: { start: number; label: string; draft_title: string; seconds: number }[];
        block: string;
        reason?: string;
    };
    shorts_candidates: {
        start: number;
        end: number;
        duration: number;
        timecode: string;
        first_line: string;
        hook_score: number;
        hook_band: string;
        hook_formula: string;
        transcript: string;
    }[];
}

interface RetentionResult {
    points: number;
    start_pct: number;
    end_pct: number;
    hook_leak: number;
    hook_verdict: string;
    cliffs: { from: number; to: number; lost: number; at_seconds: number | null; said?: string }[];
    slide_per_unit: number;
    recommendation: string;
}

interface QualityLabPanelProps {
    apiFetch: (endpoint: string, options?: RequestInit) => Promise<Response>;
    initialTitle?: string;
    initialThumb?: string;
}

const SAMPLE_HOOKS = [
    "97% of channels quit before video 30 — why are you still making this mistake?",
    "Your first 15 seconds are costing you half your viewers before the topic even starts.",
    "Hey guys welcome back to my channel today we have an amazing video for you",
].join("\n");

const SAMPLE_SRT = `1
00:00:00,000 --> 00:00:12,000
Your first 30 seconds are why 80% of viewers leave your video immediately.

2
00:00:12,100 --> 00:00:12,800
um

3
00:00:14,500 --> 00:00:26,000
Here is the exact thumbnail change that doubled my click-through rate in 7 days.

4
00:00:26,200 --> 00:00:40,000
Finally, cut every silent pause over 0.45 seconds so the pacing never drags.`;

const SAMPLE_CSV = `Time,Retention
0,100
10,72
20,68
30,65
40,52
50,50
60,48
70,46
80,45
90,44
100,43`;

const bandColor = (band: string) => {
    const b = band.toUpperCase();
    if (b === "STRONG" || b === "HEALTHY" || b === "PASS") return "var(--emerald)";
    if (b === "WORKABLE" || b === "LEAKING") return "var(--amber)";
    return "#ef4444";
};

export default function QualityLabPanel({ apiFetch, initialTitle = "", initialThumb = "" }: QualityLabPanelProps) {
    const [tool, setTool] = useState<"hook" | "title" | "transcript" | "retention">("hook");

    // Hook Grader state
    const [hooksText, setHooksText] = useState(SAMPLE_HOOKS);
    const [hookResults, setHookResults] = useState<HookScoreItem[]>([]);
    const [hookBusy, setHookBusy] = useState(false);

    // Title Linter state
    const [lintTitle, setLintTitle] = useState(initialTitle || "3 Morning Habits Costing You 2 Hours");
    const [lintThumb, setLintThumb] = useState(initialThumb || "FIX BY 8AM");
    const [titleResult, setTitleResult] = useState<TitleLintResult | null>(null);
    const [titleBusy, setTitleBusy] = useState(false);

    // Transcript EDL & Chapters state
    const [transcriptText, setTranscriptText] = useState(SAMPLE_SRT);
    const [deadFloor, setDeadFloor] = useState("0.45");
    const [transcriptResult, setTranscriptResult] = useState<TranscriptToolResult | null>(null);
    const [transcriptBusy, setTranscriptBusy] = useState(false);
    const [copiedChapters, setCopiedChapters] = useState(false);

    // Retention Analyzer state
    const [retentionCsv, setRetentionCsv] = useState(SAMPLE_CSV);
    const [retentionTranscript, setRetentionTranscript] = useState(SAMPLE_SRT);
    const [retentionDuration, setRetentionDuration] = useState("40");
    const [retentionResult, setRetentionResult] = useState<RetentionResult | null>(null);
    const [retentionBusy, setRetentionBusy] = useState(false);

    const [errorMsg, setErrorMsg] = useState<string | null>(null);

    const runHookScorer = async () => {
        const lines = hooksText.split("\n").map((l) => l.trim()).filter(Boolean);
        if (!lines.length) return;
        setHookBusy(true);
        setErrorMsg(null);
        try {
            const res = await apiFetch("/api/tools/score-hook", {
                method: "POST",
                headers: { "Content-Type": "application/json" },
                body: JSON.stringify({ hooks: lines }),
            });
            const data = await res.json();
            if (!res.ok) throw new Error(data.detail || "Hook scoring failed");
            setHookResults(data.ranked || []);
        } catch (err) {
            setErrorMsg(err instanceof Error ? err.message : "Failed to score hooks");
        } finally {
            setHookBusy(false);
        }
    };

    const runTitleLinter = async () => {
        if (!lintTitle.trim()) return;
        setTitleBusy(true);
        setErrorMsg(null);
        try {
            const res = await apiFetch("/api/tools/lint-title", {
                method: "POST",
                headers: { "Content-Type": "application/json" },
                body: JSON.stringify({ title: lintTitle.trim(), thumbnail_text: lintThumb.trim() }),
            });
            const data = await res.json();
            if (!res.ok) throw new Error(data.detail || "Title lint failed");
            setTitleResult(data);
        } catch (err) {
            setErrorMsg(err instanceof Error ? err.message : "Failed to lint title");
        } finally {
            setTitleBusy(false);
        }
    };

    const runTranscriptTools = async () => {
        if (!transcriptText.trim()) return;
        setTranscriptBusy(true);
        setErrorMsg(null);
        try {
            const res = await apiFetch("/api/tools/transcript-edl", {
                method: "POST",
                headers: { "Content-Type": "application/json" },
                body: JSON.stringify({
                    transcript: transcriptText,
                    floor: parseFloat(deadFloor) || 0.45,
                    target_chapters: 7,
                }),
            });
            const data = await res.json();
            if (!res.ok) throw new Error(data.detail || "Transcript analysis failed");
            setTranscriptResult(data);
        } catch (err) {
            setErrorMsg(err instanceof Error ? err.message : "Failed to analyze transcript");
        } finally {
            setTranscriptBusy(false);
        }
    };

    const runRetentionAnalysis = async () => {
        if (!retentionCsv.trim()) return;
        setRetentionBusy(true);
        setErrorMsg(null);
        try {
            const durNum = parseFloat(retentionDuration);
            const res = await apiFetch("/api/tools/retention", {
                method: "POST",
                headers: { "Content-Type": "application/json" },
                body: JSON.stringify({
                    csv_text: retentionCsv,
                    transcript: retentionTranscript.trim() || null,
                    duration_seconds: Number.isFinite(durNum) && durNum > 0 ? durNum : null,
                }),
            });
            const data = await res.json();
            if (!res.ok) throw new Error(data.detail || "Retention analysis failed");
            setRetentionResult(data);
        } catch (err) {
            setErrorMsg(err instanceof Error ? err.message : "Failed to analyze retention");
        } finally {
            setRetentionBusy(false);
        }
    };

    const copyChapters = async () => {
        if (!transcriptResult?.chapters?.block) return;
        try {
            await navigator.clipboard.writeText(transcriptResult.chapters.block);
            setCopiedChapters(true);
            setTimeout(() => setCopiedChapters(false), 1800);
        } catch {
            // ignore clipboard failure
        }
    };

    return (
        <div style={{ maxWidth: "1100px", margin: "0 auto", display: "flex", flexDirection: "column", gap: "18px" }}>
            {/* HEADER & TOOL SWITCHER */}
            <div className="panel">
                <div className="panel-header" style={{ flexWrap: "wrap", gap: "12px" }}>
                    <div>
                        <div className="panel-title">Creator Quality Lab</div>
                        <div className="panel-desc">
                            Deterministic pre-publish graders for hooks, title/thumbnail pairs, transcript EDL &amp; chapters, and retention leaks.
                        </div>
                    </div>
                    <div className="segmented">
                        <button type="button" onClick={() => { setTool("hook"); setErrorMsg(null); }} className={`seg-btn ${tool === "hook" ? "active" : ""}`}>
                            Hook Grader
                        </button>
                        <button type="button" onClick={() => { setTool("title"); setErrorMsg(null); }} className={`seg-btn ${tool === "title" ? "active" : ""}`}>
                            Title &amp; Thumb
                        </button>
                        <button type="button" onClick={() => { setTool("transcript"); setErrorMsg(null); }} className={`seg-btn ${tool === "transcript" ? "active" : ""}`}>
                            EDL &amp; Chapters
                        </button>
                        <button type="button" onClick={() => { setTool("retention"); setErrorMsg(null); }} className={`seg-btn ${tool === "retention" ? "active" : ""}`}>
                            Retention Leaks
                        </button>
                    </div>
                </div>

                {errorMsg && (
                    <div style={{ padding: "10px 18px", borderBottom: "1px solid var(--border)", color: "#ef4444", fontSize: "12.5px" }}>
                        {errorMsg}
                    </div>
                )}

                {/* TOOL 1: HOOK GRADER */}
                {tool === "hook" && (
                    <div className="panel-body" style={{ display: "flex", flexDirection: "column", gap: "16px" }}>
                        <div style={{ display: "flex", flexDirection: "column", gap: "8px" }}>
                            <div style={{ display: "flex", justifyContent: "space-between", alignItems: "center" }}>
                                <label style={{ fontSize: "12px", fontWeight: 600, color: "var(--text-2)" }}>
                                    Candidate opening hooks (one per line)
                                </label>
                                <button type="button" className="btn-secondary" style={{ padding: "4px 10px", fontSize: "11px" }} onClick={() => setHooksText(SAMPLE_HOOKS)}>
                                    Load sample
                                </button>
                            </div>
                            <textarea
                                className="input"
                                rows={4}
                                value={hooksText}
                                onChange={(e) => setHooksText(e.target.value)}
                                placeholder="Paste 1 to 5 opening lines to grade against the 21 YouTube hook formulas..."
                                style={{ fontSize: "13px", lineHeight: 1.5, resize: "vertical" }}
                            />
                            <div style={{ display: "flex", alignItems: "center", justifyContent: "space-between", gap: "12px" }}>
                                <span style={{ fontSize: "11.5px", color: "var(--text-3)" }}>
                                    Scored on Specificity, Address, Stakes, Curiosity, and Brevity (60% mean + 40% weakest link).
                                </span>
                                <button type="button" className="btn-record" disabled={hookBusy} onClick={runHookScorer}>
                                    {hookBusy ? "Grading..." : "Grade Hooks"}
                                </button>
                            </div>
                        </div>

                        {hookResults.length > 0 && (
                            <div style={{ borderTop: "1px solid var(--border)", paddingTop: "14px", display: "flex", flexDirection: "column" }}>
                                {hookResults.map((r, idx) => (
                                    <div
                                        key={idx}
                                        style={{
                                            padding: "14px 0",
                                            borderBottom: idx < hookResults.length - 1 ? "1px solid var(--border)" : "none",
                                            display: "flex",
                                            flexDirection: "column",
                                            gap: "10px",
                                        }}
                                    >
                                        <div style={{ display: "flex", justifyContent: "space-between", alignItems: "flex-start", gap: "14px", flexWrap: "wrap" }}>
                                            <div style={{ flex: 1, minWidth: "240px" }}>
                                                <div style={{ display: "flex", alignItems: "center", gap: "8px", marginBottom: "4px" }}>
                                                    <span className="status-dot" style={{ background: bandColor(r.band) }} />
                                                    <span className="mono" style={{ fontSize: "11.5px", fontWeight: 700, color: bandColor(r.band) }}>
                                                        #{idx + 1} · {r.verdict}/100 ({r.band})
                                                    </span>
                                                    <span className="mono" style={{ fontSize: "11px", color: "var(--text-3)" }}>
                                                        Formula: {r.formula}
                                                    </span>
                                                </div>
                                                <div style={{ fontSize: "13.5px", fontWeight: 500, color: "var(--text-1)", lineHeight: 1.45 }}>
                                                    &ldquo;{r.hook}&rdquo;
                                                </div>
                                            </div>
                                        </div>

                                        <div style={{ display: "grid", gridTemplateColumns: "repeat(5, minmax(0, 1fr))", gap: "10px" }}>
                                            {Object.entries(r.properties).map(([prop, val]) => (
                                                <div key={prop} style={{ display: "flex", flexDirection: "column", gap: "4px" }}>
                                                    <div style={{ display: "flex", justifyContent: "space-between", fontSize: "10.5px" }}>
                                                        <span style={{ color: "var(--text-3)" }}>{prop}</span>
                                                        <span className="mono" style={{ color: "var(--text-2)" }}>{val}</span>
                                                    </div>
                                                    <div style={{ height: "4px", borderRadius: "2px", background: "var(--bg-input)", overflow: "hidden" }}>
                                                        <div
                                                            style={{
                                                                width: `${val}%`,
                                                                height: "100%",
                                                                background: val >= 72 ? "var(--emerald)" : val >= 50 ? "var(--amber)" : "#ef4444",
                                                            }}
                                                        />
                                                    </div>
                                                </div>
                                            ))}
                                        </div>

                                        <div style={{ fontSize: "11.5px", color: "var(--text-3)" }}>
                                            Weakest axis: <span className="mono" style={{ color: "var(--text-2)" }}>{r.weakest}</span> — {r.fix_tip}
                                        </div>
                                    </div>
                                ))}
                            </div>
                        )}
                    </div>
                )}

                {/* TOOL 2: TITLE & THUMBNAIL LINTER */}
                {tool === "title" && (
                    <div className="panel-body" style={{ display: "flex", flexDirection: "column", gap: "16px" }}>
                        <div style={{ display: "grid", gridTemplateColumns: "minmax(0, 2fr) minmax(0, 1fr)", gap: "12px" }}>
                            <div style={{ display: "flex", flexDirection: "column", gap: "6px" }}>
                                <label style={{ fontSize: "12px", fontWeight: 600, color: "var(--text-2)" }}>
                                    Video title <span className="mono" style={{ color: "var(--text-3)", fontWeight: 400 }}>({lintTitle.length}/60 chars)</span>
                                </label>
                                <input
                                    type="text"
                                    className="input"
                                    value={lintTitle}
                                    onChange={(e) => setLintTitle(e.target.value)}
                                    placeholder="e.g. 3 Morning Habits Costing You 2 Hours"
                                />
                            </div>
                            <div style={{ display: "flex", flexDirection: "column", gap: "6px" }}>
                                <label style={{ fontSize: "12px", fontWeight: 600, color: "var(--text-2)" }}>
                                    Thumbnail text <span style={{ color: "var(--text-3)", fontWeight: 400 }}>(2–3 words)</span>
                                </label>
                                <input
                                    type="text"
                                    className="input"
                                    value={lintThumb}
                                    onChange={(e) => setLintThumb(e.target.value)}
                                    placeholder="e.g. FIX BY 8AM"
                                />
                            </div>
                        </div>

                        <div style={{ display: "flex", justifyContent: "space-between", alignItems: "center" }}>
                            <span style={{ fontSize: "11.5px", color: "var(--text-3)" }}>
                                Checks 40-char mobile cut, 60-char desktop cut, word duplication, vague adjectives, ALL-CAPS ceiling, and concrete figures.
                            </span>
                            <button type="button" className="btn-record" disabled={titleBusy} onClick={runTitleLinter}>
                                {titleBusy ? "Checking..." : "Run PAIR CHECK"}
                            </button>
                        </div>

                        {titleResult && (
                            <div style={{ borderTop: "1px solid var(--border)", paddingTop: "16px", display: "flex", flexDirection: "column", gap: "14px" }}>
                                <div style={{ display: "flex", justifyContent: "space-between", alignItems: "center", flexWrap: "wrap", gap: "12px" }}>
                                    <div style={{ display: "flex", alignItems: "center", gap: "8px" }}>
                                        <span className="status-dot" style={{ background: titleResult.passed ? "var(--emerald)" : "#ef4444" }} />
                                        <span className="mono" style={{ fontSize: "13px", fontWeight: 700, color: titleResult.passed ? "var(--emerald)" : "#ef4444" }}>
                                            {titleResult.score}/100 · {titleResult.passed ? "PASSED" : "NEEDS FIX"}
                                        </span>
                                    </div>
                                    <span className="mono" style={{ fontSize: "11.5px", color: "var(--text-3)" }}>
                                        Mobile feed preview: &ldquo;{titleResult.mobile_head || lintTitle.slice(0, 40)}{titleResult.title_length > 40 ? "..." : ""}&rdquo;
                                    </span>
                                </div>

                                <div style={{ display: "grid", gridTemplateColumns: "repeat(2, minmax(0, 1fr))", gap: "16px" }}>
                                    <div style={{ display: "flex", flexDirection: "column", gap: "6px" }}>
                                        <div style={{ fontSize: "11.5px", fontWeight: 600, color: "var(--text-2)" }}>Issues ({titleResult.issues?.length || 0})</div>
                                        {(!titleResult.issues || titleResult.issues.length === 0) ? (
                                            <div style={{ fontSize: "12px", color: "var(--emerald)" }}>Zero lint issues found.</div>
                                        ) : (
                                            titleResult.issues.map((iss, idx) => (
                                                <div key={idx} style={{ fontSize: "12px", color: "var(--text-2)", padding: "6px 0", borderBottom: "1px solid var(--border)" }}>
                                                    <span className="mono" style={{ color: "#ef4444", marginRight: "8px" }}>{iss.kind}</span>
                                                    {iss.message}
                                                </div>
                                            ))
                                        )}
                                    </div>
                                    <div style={{ display: "flex", flexDirection: "column", gap: "6px" }}>
                                        <div style={{ fontSize: "11.5px", fontWeight: 600, color: "var(--text-2)" }}>Passing checks ({titleResult.good?.length || 0})</div>
                                        {(titleResult.good || []).map((g, idx) => (
                                            <div key={idx} style={{ fontSize: "12px", color: "var(--text-2)", padding: "6px 0", borderBottom: "1px solid var(--border)" }}>
                                                <span className="mono" style={{ color: "var(--emerald)", marginRight: "8px" }}>ok</span>
                                                {g}
                                            </div>
                                        ))}
                                    </div>
                                </div>
                            </div>
                        )}
                    </div>
                )}

                {/* TOOL 3: TRANSCRIPT EDL, CHAPTERS & SHORTS FINDER */}
                {tool === "transcript" && (
                    <div className="panel-body" style={{ display: "flex", flexDirection: "column", gap: "16px" }}>
                        <div style={{ display: "flex", flexDirection: "column", gap: "8px" }}>
                            <div style={{ display: "flex", justifyContent: "space-between", alignItems: "center", gap: "8px", flexWrap: "wrap" }}>
                                <label style={{ fontSize: "12px", fontWeight: 600, color: "var(--text-2)" }}>
                                    Timestamped transcript (SRT, VTT, or Whisper JSON)
                                </label>
                                <div style={{ display: "flex", alignItems: "center", gap: "8px" }}>
                                    <span style={{ fontSize: "11.5px", color: "var(--text-3)" }}>Dead-air floor (s):</span>
                                    <input
                                        type="text"
                                        className="input mono"
                                        value={deadFloor}
                                        onChange={(e) => setDeadFloor(e.target.value)}
                                        style={{ width: "64px", padding: "4px 8px", fontSize: "12px" }}
                                    />
                                    <button type="button" className="btn-secondary" style={{ padding: "4px 10px", fontSize: "11px" }} onClick={() => setTranscriptText(SAMPLE_SRT)}>
                                        Load sample
                                    </button>
                                </div>
                            </div>
                            <textarea
                                className="input mono"
                                rows={6}
                                value={transcriptText}
                                onChange={(e) => setTranscriptText(e.target.value)}
                                placeholder="Paste SRT, VTT, or Whisper JSON here..."
                                style={{ fontSize: "12px", lineHeight: 1.5, resize: "vertical" }}
                            />
                            <div style={{ display: "flex", justifyContent: "flex-end" }}>
                                <button type="button" className="btn-record" disabled={transcriptBusy} onClick={runTranscriptTools}>
                                    {transcriptBusy ? "Analyzing..." : "Generate EDL, Chapters & Shorts"}
                                </button>
                            </div>
                        </div>

                        {transcriptResult && (
                            <div style={{ borderTop: "1px solid var(--border)", paddingTop: "16px", display: "grid", gridTemplateColumns: "repeat(2, minmax(0, 1fr))", gap: "20px" }}>
                                {/* EDL Cuts */}
                                <div style={{ display: "flex", flexDirection: "column", gap: "8px" }}>
                                    <div style={{ display: "flex", justifyContent: "space-between", alignItems: "center" }}>
                                        <span style={{ fontSize: "12.5px", fontWeight: 600, color: "var(--text-1)" }}>Edit Decision List (EDL)</span>
                                        <span className="mono" style={{ fontSize: "11.5px", color: "var(--emerald)" }}>
                                            -{transcriptResult.edl.removed}s ({transcriptResult.edl.saved_pct}% tighter)
                                        </span>
                                    </div>
                                    {transcriptResult.edl.cuts.length === 0 ? (
                                        <div style={{ fontSize: "12px", color: "var(--text-3)" }}>No dead air, filler cues, or retakes detected.</div>
                                    ) : (
                                        transcriptResult.edl.cuts.map((c, idx) => (
                                            <div key={idx} style={{ display: "flex", justifyContent: "space-between", fontSize: "12px", padding: "6px 0", borderBottom: "1px solid var(--border)", gap: "8px" }}>
                                                <span className="mono" style={{ color: c.kind === "REPEAT" ? "#ef4444" : "var(--amber)", minWidth: "56px" }}>{c.kind}</span>
                                                <span className="mono" style={{ color: "var(--text-2)" }}>{c.start.toFixed(2)}s → {c.end.toFixed(2)}s</span>
                                                <span style={{ color: "var(--text-3)", flex: 1, textAlign: "right", overflow: "hidden", textOverflow: "ellipsis", whiteSpace: "nowrap" }}>{c.why}</span>
                                            </div>
                                        ))
                                    )}
                                </div>

                                {/* Validated Chapters */}
                                <div style={{ display: "flex", flexDirection: "column", gap: "8px" }}>
                                    <div style={{ display: "flex", justifyContent: "space-between", alignItems: "center" }}>
                                        <div style={{ display: "flex", alignItems: "center", gap: "6px" }}>
                                            <span className="status-dot" style={{ background: transcriptResult.chapters.valid ? "var(--emerald)" : "var(--amber)" }} />
                                            <span style={{ fontSize: "12.5px", fontWeight: 600, color: "var(--text-1)" }}>
                                                YouTube Chapters ({transcriptResult.chapters.valid ? "Valid" : "Needs 3+ / 10s+"})
                                            </span>
                                        </div>
                                        <button type="button" className="btn-secondary" style={{ padding: "4px 10px", fontSize: "11px" }} onClick={copyChapters}>
                                            {copiedChapters ? "Copied" : "Copy block"}
                                        </button>
                                    </div>
                                    <pre className="mono" style={{ margin: 0, padding: "10px 12px", borderRadius: "8px", background: "var(--bg-input)", border: "1px solid var(--border)", fontSize: "12px", color: "var(--text-1)", whiteSpace: "pre-wrap" }}>
                                        {transcriptResult.chapters.block || transcriptResult.chapters.reason || "No chapters generated."}
                                    </pre>
                                </div>

                                {/* Shorts Candidates */}
                                {transcriptResult.shorts_candidates.length > 0 && (
                                    <div style={{ gridColumn: "1 / -1", borderTop: "1px solid var(--border)", paddingTop: "14px", display: "flex", flexDirection: "column", gap: "8px" }}>
                                        <div style={{ fontSize: "12.5px", fontWeight: 600, color: "var(--text-1)" }}>
                                            Shorts Hiding Inside This Video ({transcriptResult.shorts_candidates.length})
                                        </div>
                                        {transcriptResult.shorts_candidates.map((s, idx) => (
                                            <div key={idx} style={{ padding: "8px 0", borderBottom: "1px solid var(--border)", display: "flex", flexDirection: "column", gap: "4px" }}>
                                                <div style={{ display: "flex", justifyContent: "space-between", alignItems: "center", gap: "8px" }}>
                                                    <span className="mono" style={{ fontSize: "11.5px", color: "var(--text-2)" }}>
                                                        {s.timecode} ({s.duration}s) · {s.hook_formula}
                                                    </span>
                                                    <span className="mono" style={{ fontSize: "11.5px", fontWeight: 700, color: bandColor(s.hook_band) }}>
                                                        Hook {s.hook_score}/100 ({s.hook_band})
                                                    </span>
                                                </div>
                                                <div style={{ fontSize: "12.5px", color: "var(--text-1)" }}>&ldquo;{s.first_line}&rdquo;</div>
                                            </div>
                                        ))}
                                    </div>
                                )}
                            </div>
                        )}
                    </div>
                )}

                {/* TOOL 4: RETENTION LEAK ANALYZER */}
                {tool === "retention" && (
                    <div className="panel-body" style={{ display: "flex", flexDirection: "column", gap: "16px" }}>
                        <div style={{ display: "grid", gridTemplateColumns: "minmax(0, 1fr) minmax(0, 1fr)", gap: "12px" }}>
                            <div style={{ display: "flex", flexDirection: "column", gap: "6px" }}>
                                <div style={{ display: "flex", justifyContent: "space-between", alignItems: "center" }}>
                                    <label style={{ fontSize: "12px", fontWeight: 600, color: "var(--text-2)" }}>YouTube Studio Retention CSV</label>
                                    <button type="button" className="btn-secondary" style={{ padding: "3px 9px", fontSize: "11px" }} onClick={() => { setRetentionCsv(SAMPLE_CSV); setRetentionTranscript(SAMPLE_SRT); setRetentionDuration("40"); }}>
                                        Load sample
                                    </button>
                                </div>
                                <textarea
                                    className="input mono"
                                    rows={6}
                                    value={retentionCsv}
                                    onChange={(e) => setRetentionCsv(e.target.value)}
                                    placeholder="Paste exported Audience Retention CSV..."
                                    style={{ fontSize: "12px", resize: "vertical" }}
                                />
                            </div>
                            <div style={{ display: "flex", flexDirection: "column", gap: "6px" }}>
                                <div style={{ display: "flex", justifyContent: "space-between", alignItems: "center", gap: "8px" }}>
                                    <label style={{ fontSize: "12px", fontWeight: 600, color: "var(--text-2)" }}>Optional SRT/VTT transcript</label>
                                    <div style={{ display: "flex", alignItems: "center", gap: "6px" }}>
                                        <span style={{ fontSize: "11px", color: "var(--text-3)" }}>Duration (s):</span>
                                        <input
                                            type="text"
                                            className="input mono"
                                            value={retentionDuration}
                                            onChange={(e) => setRetentionDuration(e.target.value)}
                                            style={{ width: "60px", padding: "3px 8px", fontSize: "11.5px" }}
                                        />
                                    </div>
                                </div>
                                <textarea
                                    className="input mono"
                                    rows={6}
                                    value={retentionTranscript}
                                    onChange={(e) => setRetentionTranscript(e.target.value)}
                                    placeholder="Optional: paste transcript so each cliff shows the exact line spoken..."
                                    style={{ fontSize: "12px", resize: "vertical" }}
                                />
                            </div>
                        </div>

                        <div style={{ display: "flex", justifyContent: "flex-end" }}>
                            <button type="button" className="btn-record" disabled={retentionBusy} onClick={runRetentionAnalysis}>
                                {retentionBusy ? "Analyzing..." : "Diagnose Retention Leaks"}
                            </button>
                        </div>

                        {retentionResult && (
                            <div style={{ borderTop: "1px solid var(--border)", paddingTop: "16px", display: "flex", flexDirection: "column", gap: "14px" }}>
                                <div style={{ display: "grid", gridTemplateColumns: "repeat(3, minmax(0, 1fr))", gap: "12px" }}>
                                    <div style={{ padding: "10px 12px", borderRadius: "8px", background: "var(--bg-input)", border: "1px solid var(--border)" }}>
                                        <div style={{ fontSize: "11px", color: "var(--text-3)" }}>Hook Leak (first 30s)</div>
                                        <div className="mono" style={{ fontSize: "16px", fontWeight: 700, color: bandColor(retentionResult.hook_verdict), marginTop: "4px" }}>
                                            -{retentionResult.hook_leak}% ({retentionResult.hook_verdict})
                                        </div>
                                    </div>
                                    <div style={{ padding: "10px 12px", borderRadius: "8px", background: "var(--bg-input)", border: "1px solid var(--border)" }}>
                                        <div style={{ fontSize: "11px", color: "var(--text-3)" }}>Start → End Retention</div>
                                        <div className="mono" style={{ fontSize: "16px", fontWeight: 700, color: "var(--text-1)", marginTop: "4px" }}>
                                            {retentionResult.start_pct}% → {retentionResult.end_pct}%
                                        </div>
                                    </div>
                                    <div style={{ padding: "10px 12px", borderRadius: "8px", background: "var(--bg-input)", border: "1px solid var(--border)" }}>
                                        <div style={{ fontSize: "11px", color: "var(--text-3)" }}>Middle Slide Rate</div>
                                        <div className="mono" style={{ fontSize: "16px", fontWeight: 700, color: "var(--text-1)", marginTop: "4px" }}>
                                            {retentionResult.slide_per_unit}% / step
                                        </div>
                                    </div>
                                </div>

                                <div style={{ fontSize: "12.5px", color: "var(--text-1)", padding: "10px 12px", borderRadius: "8px", background: "var(--bg-input)", border: "1px solid var(--border)" }}>
                                    <strong style={{ color: "var(--amber)" }}>Next fix:</strong> {retentionResult.recommendation}
                                </div>

                                <div style={{ display: "flex", flexDirection: "column", gap: "6px" }}>
                                    <div style={{ fontSize: "12px", fontWeight: 600, color: "var(--text-2)" }}>Steepest drop-off cliffs</div>
                                    {retentionResult.cliffs.length === 0 ? (
                                        <div style={{ fontSize: "12px", color: "var(--text-3)" }}>No single drop steeper than 0.8%.</div>
                                    ) : (
                                        retentionResult.cliffs.map((c, idx) => (
                                            <div key={idx} style={{ padding: "7px 0", borderBottom: "1px solid var(--border)", display: "flex", justifyContent: "space-between", gap: "12px", fontSize: "12px", alignItems: "baseline" }}>
                                                <span className="mono" style={{ color: "#ef4444", minWidth: "60px" }}>-{c.lost}%</span>
                                                <span className="mono" style={{ color: "var(--text-2)", minWidth: "70px" }}>
                                                    {c.at_seconds !== null ? `${c.at_seconds}s` : `${c.from}%`}
                                                </span>
                                                <span style={{ color: "var(--text-3)", flex: 1 }}>
                                                    {c.said ? `"${c.said}"` : "Add transcript to see what was spoken here"}
                                                </span>
                                            </div>
                                        ))
                                    )}
                                </div>
                            </div>
                        )}
                    </div>
                )}
            </div>
        </div>
    );
}
