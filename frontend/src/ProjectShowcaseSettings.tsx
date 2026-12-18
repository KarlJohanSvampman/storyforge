import { FormEvent, useEffect, useState } from "react";

type VideoAsset = { id: string; title: string; duration_ms: number; width: number; height: number; status: string };
type Screenshot = { asset_id: string; time_ms: number; caption: string };
type ModeratedReview = { id: string; subject_type: string; subject_key: string; body: string; author_name: string; status: "visible" | "hidden"; reports: Array<{ reason: string; status: string; created_at: string | null }>; moderation_history: Array<{ actor_name: string; previous_status: string; new_status: string; reason: string; created_at: string | null }> };
type ShowcaseAnalytics = { profile_views: number; last_viewed_at: string | null; idea_rating_count: number; idea_average_score: number | null; visible_idea_review_count: number };
type ShowcaseSettings = {
  slug: string; visibility: "private" | "unlisted" | "public"; tagline: string; synopsis: string;
  selected_trailer_ids: string[]; screenshots: Screenshot[]; hero_screenshot_index: number | null; public_url: string | null;
};

async function request<T>(url: string, init?: RequestInit): Promise<T> {
  const response = await fetch(url, { ...init, headers: { "Content-Type": "application/json", ...(init?.headers || {}) } });
  const body = await response.json().catch(() => null);
  if (!response.ok) throw new Error(body?.detail || "Could not update the public project profile.");
  return body as T;
}

export default function ProjectShowcaseSettings({ projectId, canManage }: { projectId: string; canManage: boolean }) {
  const [settings, setSettings] = useState<ShowcaseSettings | null>(null);
  const [videos, setVideos] = useState<VideoAsset[]>([]);
  const [selected, setSelected] = useState<string[]>([]);
  const [visibility, setVisibility] = useState<ShowcaseSettings["visibility"]>("private");
  const [tagline, setTagline] = useState("");
  const [synopsis, setSynopsis] = useState("");
  const [screenshots, setScreenshots] = useState<Screenshot[]>([]);
  const [heroIndex, setHeroIndex] = useState<number | null>(null);
  const [busy, setBusy] = useState(false);
  const [notice, setNotice] = useState("");
  const [moderation, setModeration] = useState<ModeratedReview[]>([]);
  const [analytics, setAnalytics] = useState<ShowcaseAnalytics | null>(null);
  const [moderationBusy, setModerationBusy] = useState(false);

  async function refresh() {
    const [profile, assets, analyticsData] = await Promise.all([
      request<ShowcaseSettings>(`/api/projects/${projectId}/showcase`),
      request<VideoAsset[]>(`/api/projects/${projectId}/production/videos`),
      request<ShowcaseAnalytics>(`/api/projects/${projectId}/showcase/analytics`),
    ]);
    setSettings(profile);
    setAnalytics(analyticsData);
    setVideos(assets.filter(item => item.status === "active"));
    setSelected(profile.selected_trailer_ids);
    setVisibility(profile.visibility);
    setTagline(profile.tagline);
    setSynopsis(profile.synopsis);
    setScreenshots(profile.screenshots || []);
    setHeroIndex(profile.hero_screenshot_index ?? null);
  }
  useEffect(() => { refresh().catch(error => setNotice(error.message)); }, [projectId]);

  async function loadModeration() {
    setModerationBusy(true); setNotice("");
    try {
      const result = await request<{ reviews: ModeratedReview[] }>(`/api/projects/${projectId}/showcase/reports`);
      setModeration(result.reviews);
      if (!result.reviews.length) setNotice("No reported or hidden reviews need attention.");
    } catch (error) { setNotice(error instanceof Error ? error.message : "Could not load review moderation."); }
    finally { setModerationBusy(false); }
  }

  async function setReviewStatus(reviewId: string, status: "visible" | "hidden") {
    setModerationBusy(true); setNotice("");
    try {
      const reason = window.prompt("Optional moderation note (recorded in the audit history):") || "";
      await request(`/api/projects/${projectId}/showcase/reviews/${reviewId}/moderation`, {
        method: "PUT", body: JSON.stringify({ status, reason }),
      });
      await loadModeration();
      setNotice(status === "visible" ? "Review restored. Its open reports were marked resolved." : "Review hidden. Its open reports were marked resolved.");
    } catch (error) { setNotice(error instanceof Error ? error.message : "Could not update review status."); }
    finally { setModerationBusy(false); }
  }

  function toggleTrailer(id: string) {
    setSelected(current => current.includes(id) ? current.filter(item => item !== id) : current.length < 8 ? [...current, id] : current);
  }

  function addScreenshot() {
    const source = videos.find(video => video.id === selected[0]) || videos[0];
    if (!source) return;
    setScreenshots(current => [...current, { asset_id: source.id, time_ms: Math.min(1000, Math.max(0, source.duration_ms - 1)), caption: "" }]);
  }

  function updateScreenshot(index: number, patch: Partial<Screenshot>) {
    setScreenshots(current => current.map((item, i) => i === index ? { ...item, ...patch } : item));
  }

  async function save(event: FormEvent) {
    event.preventDefault();
    setBusy(true); setNotice("");
    try {
      const updated = await request<ShowcaseSettings>(`/api/projects/${projectId}/showcase`, {
        method: "PUT", body: JSON.stringify({
          visibility, tagline, synopsis, selected_trailer_ids: selected, screenshots, hero_screenshot_index: heroIndex,
        }),
      });
      setSettings(updated);
      setHeroIndex(updated.hero_screenshot_index ?? null);
      setNotice(visibility === "public" ? "Public project profile saved and visible in the gallery." :
        visibility === "unlisted" ? "Unlisted profile saved. Anyone with its link can view it." : "Profile saved privately.");
    } catch (error) { setNotice(error instanceof Error ? error.message : "Could not save profile."); }
    finally { setBusy(false); }
  }

  const fieldStyle = { width: "100%", boxSizing: "border-box" as const, padding: "10px 12px", borderRadius: 7, border: "1px solid #393941", background: "#17171c", color: "#f4f1eb" };
  if (!canManage) return null;

  return <section style={{ margin: "30px 0", padding: 22, border: "1px solid #34343b", borderRadius: 12, background: "#151519" }}>
    <div className="section-kicker">PROJECT PRESENCE</div>
    <h2 style={{ margin: "8px 0" }}>Project profile & gallery</h2>
    <p className="muted-note">This is the public-facing page for the project as it develops: its premise, selected trailer previews, screenshots and audience feedback. It can be shared before the film is finished. Publishing a permanent finished-film edition is a separate step below.</p>
    <form onSubmit={save} style={{ display: "grid", gap: 14, maxWidth: 820, marginTop: 18 }}>
      <label>Profile visibility<select style={fieldStyle} value={visibility} onChange={event => setVisibility(event.target.value as ShowcaseSettings["visibility"])}>
        <option value="private">Private — only project members can manage it</option>
        <option value="unlisted">Unlisted — accessible by direct link</option>
        <option value="public">Public — listed in the StoryForge gallery</option>
      </select></label>
      <label>Tagline<input style={fieldStyle} maxLength={300} value={tagline} onChange={event => setTagline(event.target.value)} placeholder="A short hook for the idea" /></label>
      <label>Public synopsis<textarea style={fieldStyle} rows={5} maxLength={20000} value={synopsis} onChange={event => setSynopsis(event.target.value)} placeholder="Describe the idea you want visitors to discover…" /></label>

      <div>
        <h3 style={{ marginBottom: 6 }}>Featured previews</h3>
        <p className="muted-note">Select up to eight completed video renders to feature on the project profile. These are previews; they do not create or replace a permanent finished-film release.</p>
        {videos.length === 0 ? <p className="muted-note">No completed video assets are available yet. You can still publish the idea profile.</p> : videos.map(video =>
          <label key={video.id} style={{ display: "flex", gap: 10, alignItems: "center", padding: "8px 0", borderTop: "1px solid #303037" }}>
            <input type="checkbox" checked={selected.includes(video.id)} onChange={() => toggleTrailer(video.id)} disabled={!selected.includes(video.id) && selected.length >= 8} />
            <span>{video.title} <small style={{ color: "#999" }}>· {Math.round(video.duration_ms / 1000)}s · {video.width}×{video.height}</small></span>
          </label>
        )}
      </div>

      <div>
        <div style={{ display: "flex", justifyContent: "space-between", alignItems: "center", gap: 12 }}>
          <div><h3 style={{ margin: "4px 0" }}>Selected screenshots</h3><p className="muted-note">Choose a source video and a timecode. The profile serves a still frame from that exact moment.</p></div>
          <button type="button" className="quiet-button" onClick={addScreenshot} disabled={!videos.length || screenshots.length >= 20}>Add frame</button>
        </div>
        {screenshots.map((shot, index) => <div key={index} style={{ display: "grid", gridTemplateColumns: "minmax(160px, 1fr) 110px minmax(140px, 1fr) auto", gap: 8, alignItems: "end", padding: "10px 0", borderTop: "1px solid #303037" }}>
          <label>Source<select style={fieldStyle} value={shot.asset_id} onChange={event => updateScreenshot(index, { asset_id: event.target.value })}>{videos.map(video => <option key={video.id} value={video.id}>{video.title}</option>)}</select></label>
          <label>Time (seconds)<input style={fieldStyle} type="number" min="0" step="0.1" value={(shot.time_ms / 1000).toFixed(1)} onChange={event => updateScreenshot(index, { time_ms: Math.max(0, Math.round(Number(event.target.value || 0) * 1000)) })} /></label>
          <label>Caption<input style={fieldStyle} maxLength={240} value={shot.caption} onChange={event => updateScreenshot(index, { caption: event.target.value })} placeholder="Optional caption" /></label>
          <button type="button" className="quiet-button danger-button" onClick={() => { setScreenshots(current => current.filter((_, i) => i !== index)); setHeroIndex(current => current === index ? null : current !== null && current > index ? current - 1 : current); }}>Remove</button>
        </div>)}
        <label style={{ display: "block", marginTop: 14 }}>Profile hero / poster image<select style={fieldStyle} value={heroIndex === null ? "" : String(heroIndex)} onChange={event => setHeroIndex(event.target.value === "" ? null : Number(event.target.value))}><option value="">Automatic — first selected frame</option>{screenshots.map((shot, index) => <option key={index} value={index}>Frame {index + 1}{shot.caption ? ` — ${shot.caption}` : ""} ({(shot.time_ms / 1000).toFixed(1)}s)</option>)}</select><small className="muted-note">Choose one of the selected frames to represent the idea in the gallery and at the top of its public profile.</small></label>
      </div>
      <button className="primary-button" disabled={busy || selected.length > 8 || screenshots.length > 20} type="submit">{busy ? "Saving…" : "Save public profile settings"}</button>
      {notice && <p role="status" className="muted-note">{notice}</p>}
      {settings?.public_url && <p className="muted-note">Profile link: <a href={settings.public_url} target="_blank" rel="noreferrer" style={{ color: "#c9a77b" }}>{window.location.origin}{settings.public_url}</a></p>}
    </form>
    <div style={{ borderTop: "1px solid #303037", marginTop: 24, paddingTop: 18 }}>
      <div style={{ display: "flex", justifyContent: "space-between", alignItems: "center", gap: 12, flexWrap: "wrap" }}>
        <div><h3 style={{ margin: "4px 0" }}>Audience feedback moderation</h3><p className="muted-note">Review audience reports and restore or hide reviews. Three distinct reports automatically hide a review pending your decision.</p></div>
        <button type="button" className="quiet-button" disabled={moderationBusy} onClick={loadModeration}>{moderationBusy ? "Loading…" : "Load reported reviews"}</button>
      </div>
      <div style={{ borderTop: "1px solid #303037", marginTop: 24, paddingTop: 18 }}>
        <h3 style={{ margin: "4px 0" }}>Profile analytics</h3>
        <p className="muted-note">Page loads are counted as views; this is not a unique-visitor estimate and visitor identities are not stored.</p>
        {analytics && <div style={{ display: "grid", gridTemplateColumns: "repeat(auto-fit, minmax(130px, 1fr))", gap: 12 }}>
          <div><strong style={{ fontSize: 24 }}>{analytics.profile_views}</strong><div className="muted-note">Profile views</div></div>
          <div><strong style={{ fontSize: 24 }}>{analytics.idea_rating_count}</strong><div className="muted-note">Idea ratings</div></div>
          <div><strong style={{ fontSize: 24 }}>{analytics.idea_average_score ?? "—"}</strong><div className="muted-note">Average idea score</div></div>
          <div><strong style={{ fontSize: 24 }}>{analytics.visible_idea_review_count}</strong><div className="muted-note">Visible idea reviews</div></div>
        </div>}
        {analytics?.last_viewed_at && <p className="muted-note">Last viewed {new Date(analytics.last_viewed_at).toLocaleString()}</p>}
      </div>
      {moderation.map(review => <article key={review.id} style={{ borderTop: "1px solid #303037", padding: "14px 0", display: "grid", gap: 8 }}>
        <div style={{ display: "flex", justifyContent: "space-between", gap: 10, flexWrap: "wrap" }}>
          <strong>{review.author_name} · {review.subject_type === "idea" ? "Project idea" : "Trailer"}</strong>
          <span className="muted-note">{review.status.toUpperCase()} · {review.reports.length} report(s)</span>
        </div>
        <p style={{ margin: 0, whiteSpace: "pre-wrap" }}>{review.body}</p>
        {review.reports.map((report, index) => <p key={index} className="muted-note" style={{ margin: 0 }}>Report ({report.status}): {report.reason}</p>)}
        {review.moderation_history.length > 0 && <div style={{ marginTop: 6, padding: 10, borderRadius: 8, background: "#1d1d23" }}>
          <strong>Moderation history</strong>
          {review.moderation_history.map((event, index) => <p key={index} className="muted-note" style={{ margin: "6px 0 0" }}>
            {event.actor_name}: {event.previous_status} → {event.new_status}{event.reason ? ` — ${event.reason}` : ""}{event.created_at ? ` · ${new Date(event.created_at).toLocaleString()}` : ""}
          </p>)}
        </div>}
        <div style={{ display: "flex", gap: 8 }}>
          {review.status !== "hidden" && <button type="button" className="quiet-button danger-button" disabled={moderationBusy} onClick={() => setReviewStatus(review.id, "hidden")}>Hide review</button>}
          {review.status !== "visible" && <button type="button" className="quiet-button" disabled={moderationBusy} onClick={() => setReviewStatus(review.id, "visible")}>Restore review</button>}
        </div>
      </article>)}
    </div>
  </section>;
}
