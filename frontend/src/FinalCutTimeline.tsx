import { useEffect, useMemo, useRef, useState } from "react";
import { Pause, Play, SkipBack, SkipForward, Film } from "lucide-react";

type EditItem = {
  id: string;
  ai_production_job_id?: string | null;
  production_video_asset_id?: string | null;
  scene_rendered_asset_id?: string | null;
  item_order: number;
  in_ms: number;
  out_ms: number;
  transition: string;
  title_overlay: string;
};
type VideoSource = {
  id: string;
  source_type: "ai_generated_video" | "production_video_asset" | "scene_rendered_master";
  title: string;
  duration_ms: number | null;
  width: number | null;
  height: number | null;
  download_url: string;
  preview_url: string;
};
type PositionedClip = {
  item: EditItem;
  source: VideoSource | null;
  start_ms: number;
  end_ms: number;
  duration_ms: number;
  overlap_ms: number;
};

type SubtitleCue = { id: string; start_ms: number; end_ms: number; speaker: string; text: string };
type TitleCard = { id: string; start_ms: number; end_ms: number; kind: string; title: string; subtitle: string; style: string; background_color: string; text_color: string };
type Props = {
  projectId: string;
  sequenceId: string;
  items: EditItem[];
  sources: VideoSource[];
};

function formatTime(ms: number): string {
  const value = Math.max(0, Math.floor(ms));
  const minutes = Math.floor(value / 60000);
  const seconds = Math.floor((value % 60000) / 1000);
  const millis = value % 1000;
  return `${String(minutes).padStart(2, "0")}:${String(seconds).padStart(2, "0")}.${String(millis).padStart(3, "0")}`;
}

function ClipThumbnail({ url, inMs, outMs }: { url: string; inMs: number; outMs: number }) {
  const [thumbnail, setThumbnail] = useState("");
  useEffect(() => {
    let alive = true;
    const video = document.createElement("video");
    video.muted = true;
    video.preload = "auto";
    video.playsInline = true;
    const capture = () => {
      if (!alive || !video.videoWidth || !video.videoHeight) return;
      const canvas = document.createElement("canvas");
      canvas.width = 320;
      canvas.height = 180;
      const context = canvas.getContext("2d");
      if (!context) return;
      const scale = Math.max(canvas.width / video.videoWidth, canvas.height / video.videoHeight);
      const width = video.videoWidth * scale;
      const height = video.videoHeight * scale;
      context.drawImage(video, (canvas.width - width) / 2, (canvas.height - height) / 2, width, height);
      try { setThumbnail(canvas.toDataURL("image/jpeg", 0.72)); } catch { /* same-origin media should be canvas readable */ }
      video.pause();
      video.removeAttribute("src");
      video.load();
    };
    const seek = () => {
      if (!Number.isFinite(video.duration) || video.duration <= 0) return;
      const midpoint = Math.max(0, Math.min(video.duration - 0.05, ((inMs + outMs) / 2) / 1000));
      if (midpoint < 0.01) capture();
      else {
        video.addEventListener("seeked", capture, { once: true });
        video.currentTime = midpoint;
      }
    };
    video.addEventListener("loadedmetadata", seek, { once: true });
    video.addEventListener("error", () => { if (alive) setThumbnail(""); }, { once: true });
    video.src = url;
    video.load();
    return () => {
      alive = false;
      video.pause();
      video.removeAttribute("src");
      video.load();
    };
  }, [url, inMs, outMs]);
  return thumbnail
    ? <img className="final-cut-clip-thumbnail" src={thumbnail} alt="" />
    : <span className="final-cut-clip-thumbnail-placeholder"><Film size={20} /></span>;
}

export default function FinalCutTimeline({ projectId, sequenceId, items, sources }: Props) {
  const videoRef = useRef<HTMLVideoElement | null>(null);
  const [playheadMs, setPlayheadMs] = useState(0);
  const [isPlaying, setIsPlaying] = useState(false);
  const [selectedClipId, setSelectedClipId] = useState("");
  const [subtitles, setSubtitles] = useState<SubtitleCue[]>([]);
  const [titleCards, setTitleCards] = useState<TitleCard[]>([]);
  const activeTitleCard = titleCards.find(card => playheadMs >= card.start_ms && playheadMs < card.end_ms) || null;
  const orderedItems = useMemo(() => [...items].sort((a, b) => a.item_order - b.item_order), [items]);
  const positioned = useMemo<PositionedClip[]>(() => {
    let cursor = 0;
    let previousDuration = 0;
    return orderedItems.map((item, index) => {
      const duration = Math.max(0, item.out_ms - item.in_ms);
      const sourceId = item.scene_rendered_asset_id || item.ai_production_job_id || item.production_video_asset_id || "";
      const source = sources.find(row => row.id === sourceId && row.source_type === (item.scene_rendered_asset_id ? "scene_rendered_master" : item.ai_production_job_id ? "ai_generated_video" : "production_video_asset")) || null;
      const overlap = index > 0 && ["fade", "dissolve", "wipeleft", "wiperight", "slideleft", "slideright", "smoothleft", "smoothright", "circleopen", "circleclose", "fadeblack", "fadewhite", "pixelize"].includes(item.transition)
        ? Math.min(500, Math.floor(previousDuration / 3), Math.floor(duration / 3)) : 0;
      const start = Math.max(0, cursor - overlap);
      const end = start + duration;
      cursor = end;
      previousDuration = duration;
      return { item, source, start_ms: start, end_ms: end, duration_ms: duration, overlap_ms: overlap };
    });
  }, [orderedItems, sources]);
  const durationMs = positioned.length ? positioned[positioned.length - 1].end_ms : 0;
  const activeSubtitle = subtitles.find(cue => playheadMs >= cue.start_ms && playheadMs < cue.end_ms) || null;

  useEffect(() => {
    let alive = true;
    const loadSubtitles = async () => {
      try {
        const response = await fetch(`/api/projects/${projectId}/edit-sequences/${sequenceId}/subtitles`, { credentials: "same-origin" });
        if (!response.ok) throw new Error("Could not load subtitle preview.");
        const rows = await response.json() as SubtitleCue[];
        if (alive) setSubtitles(rows);
      } catch {
        if (alive) setSubtitles([]);
      }
    };
    const handleSubtitleUpdate = (event: Event) => {
      const detail = (event as CustomEvent<{ sequenceId: string }>).detail;
      if (detail?.sequenceId === sequenceId) void loadSubtitles();
    };
    setSubtitles([]);
    void loadSubtitles();
    window.addEventListener("storyforge:subtitles-updated", handleSubtitleUpdate);
    return () => {
      alive = false;
      window.removeEventListener("storyforge:subtitles-updated", handleSubtitleUpdate);
    };
  }, [projectId, sequenceId]);
  const activeIndex = positioned.findIndex((clip, index) => playheadMs >= clip.start_ms && (playheadMs < clip.end_ms || index === positioned.length - 1));
  const safeIndex = activeIndex < 0 ? Math.max(0, positioned.findIndex(clip => clip.start_ms >= playheadMs)) : activeIndex;
  const activeClip = positioned.find(clip =>
    clip.item.id === selectedClipId && playheadMs >= clip.start_ms && playheadMs < clip.end_ms,
  ) || positioned[safeIndex] || null;

  useEffect(() => {
    let alive = true;
    const loadTitleCards = async () => {
      try {
        const response = await fetch(`/api/projects/${projectId}/edit-sequences/${sequenceId}/title-cards`, { credentials: "same-origin" });
        if (!response.ok) throw new Error("Could not load title cards.");
        const rows = await response.json() as TitleCard[];
        if (alive) setTitleCards(rows);
      } catch {
        if (alive) setTitleCards([]);
      }
    };
    const handleTitleUpdate = (event: Event) => {
      const detail = (event as CustomEvent<{ sequenceId: string }>).detail;
      if (detail?.sequenceId === sequenceId) void loadTitleCards();
    };
    setTitleCards([]);
    void loadTitleCards();
    window.addEventListener("storyforge:title-cards-updated", handleTitleUpdate);
    return () => {
      alive = false;
      window.removeEventListener("storyforge:title-cards-updated", handleTitleUpdate);
    };
  }, [projectId, sequenceId]);

  useEffect(() => {
    setIsPlaying(false);
    setSelectedClipId("");
    setPlayheadMs(0);
  }, [items.map(item => item.id + ":" + item.in_ms + ":" + item.out_ms + ":" + item.transition).join("|")]);

  useEffect(() => {
    const video = videoRef.current;
    if (!video || !activeClip?.source?.preview_url) {
      if (video) { video.pause(); video.removeAttribute("src"); video.load(); }
      return;
    }
    const sourceUrl = activeClip.source.preview_url;
    if (video.dataset.sourceUrl !== sourceUrl) {
      video.pause();
      video.dataset.sourceUrl = sourceUrl;
      video.src = sourceUrl;
      video.load();
    }
    const seekAndPlay = () => {
      const sourceTime = (activeClip.item.in_ms + Math.max(0, playheadMs - activeClip.start_ms)) / 1000;
      if (!isPlaying && Math.abs(video.currentTime - sourceTime) > 0.25) video.currentTime = sourceTime;
      if (isPlaying && video.paused) void video.play().catch(() => setIsPlaying(false));
    };
    if (video.readyState >= 1) seekAndPlay();
    else video.addEventListener("loadedmetadata", seekAndPlay, { once: true });
    return () => video.removeEventListener("loadedmetadata", seekAndPlay);
  }, [activeClip?.item.id, activeClip?.source?.preview_url, activeClip?.start_ms, activeClip?.item.in_ms, playheadMs, isPlaying]);

  function seekTo(value: number) {
    const next = Math.max(0, Math.min(durationMs, value));
    setSelectedClipId("");
    setPlayheadMs(next);
    const clip = positioned.find(row => next >= row.start_ms && next < row.end_ms) || positioned[positioned.length - 1];
    const video = videoRef.current;
    if (clip && video && video.dataset.sourceUrl === clip.source?.preview_url && video.readyState >= 1) {
      video.currentTime = (clip.item.in_ms + Math.max(0, next - clip.start_ms)) / 1000;
    }
  }

  function onTimeUpdate() {
    const video = videoRef.current;
    if (!video || !activeClip) return;
    const sourceTimeMs = video.currentTime * 1000;
    if (sourceTimeMs >= activeClip.item.out_ms - 20) {
      video.pause();
      onEnded();
      return;
    }
    const next = activeClip.start_ms + Math.max(0, sourceTimeMs - activeClip.item.in_ms);
    setPlayheadMs(Math.min(durationMs, next));
  }

  function onEnded() {
    if (!activeClip) return;
    const activePositionIndex = positioned.findIndex(clip => clip.item.id === activeClip.item.id);
    const next = positioned[activePositionIndex + 1];
    if (next) setPlayheadMs(activeClip.end_ms);
    else { setIsPlaying(false); setPlayheadMs(durationMs); }
  }

  function togglePlayback() {
    if (!activeClip?.source?.preview_url || durationMs <= 0) return;
    if (isPlaying) {
      videoRef.current?.pause();
      setIsPlaying(false);
      return;
    }
    if (playheadMs >= durationMs) seekTo(0);
    setIsPlaying(true);
  }

  return <section className="final-cut-timeline">
    <div className="audio-timeline-heading">
      <div><div className="section-kicker">M5 · EDITORIAL MONITOR</div><h4>Final Cut timeline</h4></div>
      <Film size={18} />
    </div>
    <div className="final-cut-monitor">
      {activeClip?.source ? <video
        ref={videoRef}
        controls={false}
        playsInline
        preload="metadata"
        onTimeUpdate={onTimeUpdate}
        onEnded={onEnded}
        onPause={() => { if (isPlaying && videoRef.current?.ended) setIsPlaying(false); }}
      /> : <div className="final-cut-monitor-empty"><Film size={28} /><span>Select a rendered clip to preview it.</span></div>}
      {activeSubtitle && <div className="final-cut-live-subtitle">
        {activeSubtitle.speaker && <strong>{activeSubtitle.speaker}</strong>}
        <span>{activeSubtitle.text}</span>
      </div>}
      {activeTitleCard && <div className={`final-cut-live-title-card style-${activeTitleCard.style}`}
        style={{ background: activeTitleCard.background_color, color: activeTitleCard.text_color }}>
        <strong>{activeTitleCard.title}</strong>
        {activeTitleCard.subtitle && <span>{activeTitleCard.subtitle}</span>}
      </div>}
      <div className="final-cut-monitor-caption">
        <strong>{activeClip?.source?.title || "No clip selected"}</strong>
        <span>{activeClip ? `Source ${formatTime(activeClip.item.in_ms)} → ${formatTime(activeClip.item.out_ms)}` : "Add rendered footage to begin"}</span>
      </div>
    </div>
    <div className="final-cut-transport">
      <button type="button" className="secondary-button" disabled={!activeClip?.source} onClick={() => seekTo(0)}><SkipBack size={13} /> Start</button>
      <button type="button" className="primary-button" disabled={!activeClip?.source} onClick={togglePlayback}>{isPlaying ? <Pause size={13} /> : <Play size={13} />}{isPlaying ? "Pause" : "Play"}</button>
      <button type="button" className="secondary-button" disabled={!activeClip} onClick={() => seekTo(Math.min(durationMs, playheadMs + 5000))}><SkipForward size={13} /> +5 sec</button>
      <strong>{formatTime(playheadMs)} / {formatTime(durationMs)}</strong>
    </div>
    <input className="final-cut-playhead" aria-label="Final Cut playhead" type="range" min="0" max={Math.max(1, durationMs)} step="10" value={Math.min(playheadMs, durationMs)} onChange={event => { setIsPlaying(false); videoRef.current?.pause(); seekTo(Number(event.target.value)); }} />
    <div className="final-cut-clip-track">
      <div className="final-cut-playhead-line" style={{ left: `${durationMs ? playheadMs / durationMs * 100 : 0}%` }} />
      {positioned.map((clip, index) => <button
        type="button"
        key={clip.item.id}
        className={`final-cut-clip-block ${activeClip?.item.id === clip.item.id ? "active" : ""}`}
        style={{ left: `${durationMs ? clip.start_ms / durationMs * 100 : 0}%`, width: `${durationMs ? clip.duration_ms / durationMs * 100 : 0}%` }}
        title={`Clip ${index + 1}: ${clip.source?.title || "Source unavailable"} · ${formatTime(clip.duration_ms)}`}
        onClick={() => {
          setIsPlaying(false);
          videoRef.current?.pause();
          setSelectedClipId(clip.item.id);
          setPlayheadMs(clip.start_ms);
        }}
      >
        {clip.source && <ClipThumbnail url={clip.source.preview_url} inMs={clip.item.in_ms} outMs={clip.item.out_ms} />}
        <span> {index + 1}. {clip.source?.title || "Missing source"} </span>
      </button>)}
      {!positioned.length && <p className="muted-note">The timeline is empty.</p>}
    </div>
    <p className="muted-note">Preview plays the selected source clip at its timeline position. Transitions, titles and image effects are applied in the finished master render.</p>
  </section>;
}
