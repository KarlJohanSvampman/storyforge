import { useCallback, useEffect, useRef, useState } from "react";
import { AlertTriangle, CheckCircle2, Download, Film, LoaderCircle, RefreshCw, ShieldCheck, XCircle } from "lucide-react";

type VideoRenderJob = {
  id: string;
  status: "queued" | "running" | "completed" | "failed";
  render_source: "webm_upload" | "headless_animatic" | "headless_3d" | "final_cut";
  sequence_revision: number;
  output_size_bytes: number | null;
  duration_ms: number | null;
  width: number | null;
  height: number | null;
  error_message: string;
  download_url: string | null;
  preview_url: string | null;
  created_at: string;
};

type QualityCheck = { key: string; label: string; status: "pass" | "warning" | "fail"; detail: string; value?: unknown };
type QualityReport = {
  status: "passed" | "review" | "failed";
  scanned_at?: string;
  master?: { sha256: string; size_bytes: number; duration_ms: number; width: number; height: number; frame_rate: number };
  checks: QualityCheck[];
  summary?: { passed: number; warnings: number; failed: number };
};

type Props = {
  projectId: string;
  sequenceId: string;
  sequenceName: string;
  sequenceRevision: number;
  itemCount: number;
  editable: boolean;
  onCompleted?: () => Promise<void> | void;
};

async function api<T>(path: string, init?: RequestInit): Promise<T> {
  const response = await fetch(path, { ...init, credentials: "same-origin" });
  if (!response.ok) {
    const body = await response.json().catch(() => null);
    throw new Error(body?.detail || `Request failed (${response.status})`);
  }
  return response.json() as Promise<T>;
}

export default function FinalCutRenderer({
  projectId, sequenceId, sequenceName, sequenceRevision, itemCount, editable, onCompleted,
}: Props) {
  const [jobs, setJobs] = useState<VideoRenderJob[]>([]);
  const [activeJobId, setActiveJobId] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const [resolution, setResolution] = useState<"720p" | "1080p" | "1440p" | "4k">("1080p");
  const [frameRate, setFrameRate] = useState<24 | 25 | 30 | 48 | 50 | 60>(24);
  const [subtitleFontSize, setSubtitleFontSize] = useState(36);
  const [subtitlePosition, setSubtitlePosition] = useState<"bottom" | "middle" | "top">("bottom");
  const [subtitleBoxOpacity, setSubtitleBoxOpacity] = useState(0.72);
  const [subtitleTextColor, setSubtitleTextColor] = useState("#ffffff");
  const [subtitleFontFamily, setSubtitleFontFamily] = useState<"sans" | "serif" | "mono">("sans");
  const [subtitleFontWeight, setSubtitleFontWeight] = useState<"normal" | "bold">("normal");
  const [subtitleAlignment, setSubtitleAlignment] = useState<"left" | "center" | "right">("center");
  const [subtitleOutlineWidth, setSubtitleOutlineWidth] = useState(2);
  const [deliveryProfile, setDeliveryProfile] = useState<"web_streaming" | "broadcast" | "archive" | "social">("web_streaming");
  const [qualityReport, setQualityReport] = useState<QualityReport | null>(null);
  const [qcBusy, setQcBusy] = useState(false);
  const [manualReview, setManualReview] = useState<string[]>([]);
  const manualReviewItems = [
    "Watch the complete master, including opening and closing cards.",
    "Review black/frozen-frame flags and confirm any intentional stills or fades.",
    "Check subtitle wording, timing, legibility and safe placement.",
    "Listen to the complete mix and verify dialogue/music balance.",
    "Confirm credits, media rights and required approvals.",
    "Confirm delivery profile, resolution, frame rate and final filename.",
  ];
  const onCompletedRef = useRef(onCompleted);
  const notifiedJobsRef = useRef(new Set<string>());
  useEffect(() => { onCompletedRef.current = onCompleted; }, [onCompleted]);

  const refresh = useCallback(async () => {
    const rows = await api<VideoRenderJob[]>(
      `/api/projects/${projectId}/edit-sequences/${sequenceId}/video-renders`,
    );
    const finalJobs = rows.filter(job => job.render_source === "final_cut");
    setJobs(finalJobs);
    setActiveJobId(current => current && finalJobs.some(job => job.id === current)
      ? current : finalJobs[0]?.id || "");
  }, [projectId, sequenceId]);

  useEffect(() => {
    let alive = true;
    setJobs([]);
    setActiveJobId("");
    setError("");
    api<VideoRenderJob[]>(`/api/projects/${projectId}/edit-sequences/${sequenceId}/video-renders`)
      .then(rows => {
        if (!alive) return;
        const finalJobs = rows.filter(job => job.render_source === "final_cut");
        setJobs(finalJobs);
        setActiveJobId(finalJobs[0]?.id || "");
      })
      .catch(err => { if (alive) setError(err instanceof Error ? err.message : "Could not load Final Cut renders."); });
    return () => { alive = false; };
  }, [projectId, sequenceId]);

  const activeJob = jobs.find(job => job.id === activeJobId) || null;
  useEffect(() => { setQualityReport(null); }, [activeJobId]);
  useEffect(() => {
    if (!activeJobId) { setManualReview([]); return; }
    try {
      const stored = JSON.parse(localStorage.getItem(`storyforge-final-qc:${activeJobId}`) || "[]");
      setManualReview(Array.isArray(stored) ? stored.filter((item): item is string => typeof item === "string") : []);
    } catch { setManualReview([]); }
  }, [activeJobId]);
  const isProcessing = jobs.some(job => job.status === "queued" || job.status === "running");

  useEffect(() => {
    if (!isProcessing) return;
    let alive = true;
    const poll = async () => {
      try {
        const rows = await api<VideoRenderJob[]>(
          `/api/projects/${projectId}/edit-sequences/${sequenceId}/video-renders`,
        );
        if (!alive) return;
        const finalJobs = rows.filter(job => job.render_source === "final_cut");
        setJobs(finalJobs);
        setActiveJobId(current => current && finalJobs.some(job => job.id === current)
          ? current : finalJobs[0]?.id || "");
        for (const job of finalJobs) {
          if (job.status === "completed" && !notifiedJobsRef.current.has(job.id)) {
            notifiedJobsRef.current.add(job.id);
            await onCompletedRef.current?.();
          }
        }
      } catch (err) {
        if (alive) setError(err instanceof Error ? err.message : "Could not refresh render status.");
      }
    };
    const timer = window.setInterval(() => { void poll(); }, 2500);
    void poll();
    return () => { alive = false; window.clearInterval(timer); };
  }, [isProcessing, projectId, sequenceId]);

  async function runQualityControl() {
    if (!activeJob || activeJob.status !== "completed") return;
    setQcBusy(true);
    setError("");
    try {
      const report = await api<QualityReport>(
        `/api/projects/${projectId}/video-renders/${activeJob.id}/quality-control`,
      );
      setQualityReport(report);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Could not inspect the final master.");
    } finally {
      setQcBusy(false);
    }
  }

  async function renderFinalCut() {
    setBusy(true);
    setError("");
    try {
      const job = await api<VideoRenderJob>(
        `/api/projects/${projectId}/edit-sequences/${sequenceId}/final-cut-renders`,
        { method: "POST", body: JSON.stringify({ resolution, frame_rate: frameRate, subtitle_font_size: subtitleFontSize, subtitle_position: subtitlePosition, subtitle_box_opacity: subtitleBoxOpacity, subtitle_text_color: subtitleTextColor, subtitle_font_family: subtitleFontFamily, subtitle_font_weight: subtitleFontWeight, subtitle_alignment: subtitleAlignment, subtitle_outline_width: subtitleOutlineWidth, delivery_profile: deliveryProfile }) },
      );
      setJobs(current => [job, ...current]);
      setActiveJobId(job.id);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Could not queue Final Cut rendering.");
    } finally {
      setBusy(false);
    }
  }

  return <section className="final-cut-renderer">
    <div className="audio-timeline-heading">
      <div><div className="section-kicker">M5 · FINAL MASTER</div><h4>Render finished film</h4></div>
      <Film size={18} />
    </div>
    <p className="muted-note">Current edit revision: {sequenceRevision}. The server assembles the approved rendered clips directly. It applies clip trims, fades/dissolves,
      supported image effects, independent full-frame title and credit cards, styled subtitles and the Final Cut audio tracks, then encodes an H.264 MP4.
      It does not rebuild or capture the 3D previs scene.
    </p>
    {error && <p className="production-error">{error}</p>}
    <div className="final-cut-export-settings">
      <label>Export resolution
        <select value={resolution} disabled={!editable || busy || isProcessing} onChange={event => setResolution(event.target.value as typeof resolution)}>
          <option value="720p">HD · 1280 × 720</option>
          <option value="1080p">Full HD · 1920 × 1080</option>
          <option value="1440p">QHD · 2560 × 1440</option>
          <option value="4k">4K UHD · 3840 × 2160</option>
        </select>
      </label>
      <label>Frame rate
        <select value={frameRate} disabled={!editable || busy || isProcessing} onChange={event => setFrameRate(Number(event.target.value) as typeof frameRate)}>
          {[24, 25, 30, 48, 50, 60].map(rate => <option key={rate} value={rate}>{rate} FPS</option>)}
        </select>
      </label>
    </div>
    <div className="final-cut-export-settings">
      <label>Delivery profile
        <select value={deliveryProfile} disabled={!editable || busy || isProcessing} onChange={event => setDeliveryProfile(event.target.value as typeof deliveryProfile)}>
          <option value="web_streaming">Web streaming · −16 LUFS · balanced size</option>
          <option value="broadcast">Broadcast · −23 LUFS · conservative master</option>
          <option value="archive">Archive · −18 LUFS · higher picture quality</option>
          <option value="social">Social · −14 LUFS · mobile-forward</option>
        </select>
      </label>
    </div>
    <div className="final-cut-subtitle-style">
      <strong>Subtitle typography</strong>
      <label>Font size
        <input type="number" min="18" max="72" value={subtitleFontSize} disabled={!editable || busy || isProcessing} onChange={event => setSubtitleFontSize(Math.max(18, Math.min(72, Number(event.target.value))))} />
      </label>
      <label>Position
        <select value={subtitlePosition} disabled={!editable || busy || isProcessing} onChange={event => setSubtitlePosition(event.target.value as typeof subtitlePosition)}>
          <option value="bottom">Bottom</option><option value="middle">Middle</option><option value="top">Top</option>
        </select>
      </label>
      <label>Font family
        <select value={subtitleFontFamily} disabled={!editable || busy || isProcessing} onChange={event => setSubtitleFontFamily(event.target.value as typeof subtitleFontFamily)}>
          <option value="sans">Sans serif</option><option value="serif">Serif</option><option value="mono">Monospace</option>
        </select>
      </label>
      <label>Weight
        <select value={subtitleFontWeight} disabled={!editable || busy || isProcessing} onChange={event => setSubtitleFontWeight(event.target.value as typeof subtitleFontWeight)}>
          <option value="normal">Regular</option><option value="bold">Bold</option>
        </select>
      </label>
      <label>Alignment
        <select value={subtitleAlignment} disabled={!editable || busy || isProcessing} onChange={event => setSubtitleAlignment(event.target.value as typeof subtitleAlignment)}>
          <option value="left">Left</option><option value="center">Center</option><option value="right">Right</option>
        </select>
      </label>
      <label>Outline width
        <input type="number" min="0" max="8" value={subtitleOutlineWidth} disabled={!editable || busy || isProcessing} onChange={event => setSubtitleOutlineWidth(Math.max(0, Math.min(8, Number(event.target.value))))} />
      </label>
      <label>Box opacity
        <input type="range" min="0" max="1" step="0.05" value={subtitleBoxOpacity} disabled={!editable || busy || isProcessing} onChange={event => setSubtitleBoxOpacity(Number(event.target.value))} />
        <small>{Math.round(subtitleBoxOpacity * 100)}%</small>
      </label>
      <label>Text colour
        <input type="color" value={subtitleTextColor} disabled={!editable || busy || isProcessing} onChange={event => setSubtitleTextColor(event.target.value)} />
      </label>
    </div>
    <div className="final-cut-render-actions">
      <button type="button" className="primary-button"
        disabled={!editable || itemCount === 0 || busy || isProcessing}
        onClick={() => void renderFinalCut()}>
        {busy || isProcessing ? <LoaderCircle size={14} className="spin" /> : <Film size={14} />}
        {isProcessing ? "Rendering film…" : activeJob?.status === "completed" ? "Render new master" : "Render Final Cut"}
      </button>
      <button type="button" className="secondary-button" disabled={busy} onClick={() => void refresh()}>
        <RefreshCw size={13} /> Refresh
      </button>
    </div>
    {activeJob && <div className="final-cut-render-result">
      <div className="final-cut-render-result-heading">
        <strong>{sequenceName} · revision {activeJob.sequence_revision}</strong>
        <span className={`render-status render-status-${activeJob.status}`}>{activeJob.status}</span>
      </div>
      {activeJob.status === "completed" && <>
        <video controls preload="metadata" src={activeJob.preview_url || undefined} />
        <p>{activeJob.width}×{activeJob.height} · {((activeJob.duration_ms || 0) / 1000).toFixed(1)} s · {((activeJob.output_size_bytes || 0) / 1024 / 1024).toFixed(1)} MiB</p>
        <div className="final-cut-qc-actions">
          <button type="button" className="secondary-button" disabled={qcBusy} onClick={() => void runQualityControl()}>
            {qcBusy ? <LoaderCircle size={13} className="spin" /> : <ShieldCheck size={13} />}
            {qcBusy ? "Inspecting master…" : qualityReport ? "Run QC again" : "Run final quality control"}
          </button>
          {qualityReport && <span className={`final-cut-qc-status final-cut-qc-${qualityReport.status}`}>
            {qualityReport.status === "passed" ? <CheckCircle2 size={14} /> : qualityReport.status === "review" ? <AlertTriangle size={14} /> : <XCircle size={14} />}
            {qualityReport.status === "passed" ? "QC passed" : qualityReport.status === "review" ? "Review required" : "QC failed"}
          </span>}
        </div>
        {qualityReport && <div className="final-cut-qc-report">
          <div className="final-cut-qc-summary">
            <span>{qualityReport.summary?.passed ?? 0} passed</span>
            <span>{qualityReport.summary?.warnings ?? 0} warnings</span>
            <span>{qualityReport.summary?.failed ?? 0} failed</span>
          </div>
          {qualityReport.checks.map(check => <div className={`final-cut-qc-check final-cut-qc-check-${check.status}`} key={check.key}>
            {check.status === "pass" ? <CheckCircle2 size={14} /> : check.status === "warning" ? <AlertTriangle size={14} /> : <XCircle size={14} />}
            <div><strong>{check.label}</strong><p>{check.detail}</p></div>
          </div>)}
          <p className="muted-note">QC is an automated technical review. Inspect flagged black/frozen sections and confirm creative intent before publication.</p>
        </div>}
        {qualityReport && <div className="final-cut-manual-review">
          <strong>Pre-publication review</strong>
          {manualReviewItems.map(item => <label key={item}>
            <input type="checkbox" checked={manualReview.includes(item)} onChange={event => {
              const next = event.target.checked ? [...manualReview, item] : manualReview.filter(value => value !== item);
              setManualReview(next);
              localStorage.setItem(`storyforge-final-qc:${activeJob.id}`, JSON.stringify(next));
            }} />
            <span>{item}</span>
          </label>)}
          <p className={qualityReport.status === "failed" ? "production-error" : "muted-note"}>
            {qualityReport.status === "failed"
              ? "Publication review blocked: resolve failed technical checks and run QC again."
              : manualReviewItems.every(item => manualReview.includes(item))
                ? "Manual review checklist complete. Confirm all QC warnings are resolved or intentionally accepted before publication."
                : `${manualReviewItems.length - manualReviewItems.filter(item => manualReview.includes(item)).length} manual review item(s) remaining.`}
          </p>
        </div>}
        {activeJob.download_url && <a className="secondary-button" href={activeJob.download_url}>
          <Download size={13} /> Download MP4 master
        </a>}
      </>}
      {activeJob.status === "failed" && <p className="production-error">{activeJob.error_message || "Final Cut rendering failed."}</p>}
      {(activeJob.status === "queued" || activeJob.status === "running") && <p className="muted-note">FFmpeg is assembling the final master on the server. This can take a while for long films or high-resolution footage.</p>}
    </div>}
    {jobs.length > 1 && <label className="production-select-label">Render history
      <select value={activeJobId} onChange={event => setActiveJobId(event.target.value)}>
        {jobs.map(job => <option key={job.id} value={job.id}>Revision {job.sequence_revision} · {job.status} · {new Date(job.created_at).toLocaleString()}</option>)}
      </select>
    </label>}
    <p className="muted-note">Professional finishing applies an EBU-style integrated loudness pass with a −1.5 dBTP ceiling, profile-aware H.264 quality settings, and bounded per-clip grading controls (brightness, contrast, saturation, gamma, temperature, tint, sharpen and vignette). Each render is an immutable master tied to this exact edit revision; previous exports remain available.</p>
  </section>;
}
