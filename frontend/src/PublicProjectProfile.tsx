import { FormEvent, useEffect, useState } from "react";

type Trailer = { id: string; title: string; duration_ms: number; width: number; height: number; video_url: string };
type Credit = { category: string; role_label: string; public_name: string };
type Screenshot = { index: number; caption: string; image_url: string };
type Review = { id: string; body: string; author_name: string; created_at: string | null };
type Feedback = { rating_count: number; average_score: number | null; reviews: Review[] };
type Profile = {
  slug: string; title: string; tagline: string; synopsis: string; logline: string;
  genre: string; category: string; format: string; creator_name: string;
  credits: Credit[]; trailers: Trailer[]; screenshots: Screenshot[]; hero_image_url: string | null;
  idea_feedback: Feedback;
};

async function jsonRequest<T>(url: string, init?: RequestInit): Promise<T> {
  const response = await fetch(url, { ...init, headers: { "Content-Type": "application/json", ...(init?.headers || {}) } });
  const body = await response.json().catch(() => null);
  if (!response.ok) throw new Error(body?.detail || "Request could not be completed.");
  return body as T;
}

function AudienceFeedback({ slug, subjectType, trailerId, title }: {
  slug: string; subjectType: "idea" | "trailer"; trailerId?: string; title: string;
}) {
  const [feedback, setFeedback] = useState<Feedback | null>(null);
  const [score, setScore] = useState("8");
  const [body, setBody] = useState("");
  const [notice, setNotice] = useState("");
  const [busy, setBusy] = useState(false);

  async function refresh() {
    const params = new URLSearchParams({ subject_type: subjectType });
    if (trailerId) params.set("trailer_asset_id", trailerId);
    setFeedback(await jsonRequest<Feedback>(`/api/public/projects/${encodeURIComponent(slug)}/feedback?${params}`));
  }
  useEffect(() => { refresh().catch(error => setNotice(error.message)); }, [slug, subjectType, trailerId]);

  async function submitRating(event: FormEvent) {
    event.preventDefault(); setBusy(true); setNotice("");
    try {
      await jsonRequest(`/api/public/projects/${encodeURIComponent(slug)}/rating`, {
        method: "PUT", body: JSON.stringify({ subject_type: subjectType, trailer_asset_id: trailerId || null, score: Number(score) }),
      });
      await refresh(); setNotice("Your score has been saved separately from written reviews.");
    } catch (error) { setNotice(error instanceof Error ? error.message : "Could not save score."); }
    finally { setBusy(false); }
  }

  async function submitReview(event: FormEvent) {
    event.preventDefault(); setBusy(true); setNotice("");
    try {
      await jsonRequest(`/api/public/projects/${encodeURIComponent(slug)}/review`, {
        method: "PUT", body: JSON.stringify({ subject_type: subjectType, trailer_asset_id: trailerId || null, body }),
      });
      setBody(""); await refresh(); setNotice("Your written review has been saved.");
    } catch (error) { setNotice(error instanceof Error ? error.message : "Could not save review."); }
    finally { setBusy(false); }
  }

  async function reportReview(reviewId: string) {
    setBusy(true); setNotice("");
    try {
      await jsonRequest(`/api/public/projects/${encodeURIComponent(slug)}/reviews/${reviewId}/reports`, {
        method: "POST", body: JSON.stringify({ reason: "Inappropriate, abusive or misleading content" }),
      });
      await refresh(); setNotice("Thanks. Your report has been recorded for the project owner to review.");
    } catch (error) { setNotice(error instanceof Error ? error.message : "Could not report this review."); }
    finally { setBusy(false); }
  }

  return <section style={{ marginTop: 28, padding: 22, background: "#17171c", borderRadius: 10 }}>
    <div style={{ color: "#c9a77b", fontSize: 11, letterSpacing: ".16em" }}>AUDIENCE FEEDBACK</div>
    <h3 style={{ margin: "8px 0" }}>{title}</h3>
    <div style={{ display: "flex", gap: 12, alignItems: "baseline", marginBottom: 16 }}>
      <strong style={{ fontSize: 30 }}>{feedback?.average_score?.toFixed(1) ?? "—"}</strong>
      <span style={{ color: "#99958e", fontSize: 13 }}>out of 10 · {feedback?.rating_count ?? 0} scores</span>
    </div>
    <form onSubmit={submitRating} style={{ display: "flex", flexWrap: "wrap", alignItems: "end", gap: 10, maxWidth: 680 }}>
      <label>Score<select value={score} onChange={event => setScore(event.target.value)}>{Array.from({ length: 10 }, (_, i) => i + 1).map(value => <option key={value} value={value}>{value} / 10</option>)}</select></label>
      <button type="submit" disabled={busy}>{busy ? "Saving…" : "Save score"}</button>
    </form>
    <form onSubmit={submitReview} style={{ display: "grid", gap: 10, maxWidth: 680, marginTop: 12 }}>
      <label>Written review<textarea rows={3} maxLength={10000} required value={body} onChange={event => setBody(event.target.value)} placeholder={subjectType === "idea" ? "What do you think of the concept, premise and potential?" : "What do you think of this trailer as a presentation of the idea?"} /></label>
      <button type="submit" disabled={busy || !body.trim()}>{busy ? "Saving…" : "Publish review"}</button>
    </form>
    {notice && <p role="status" style={{ color: "#c9a77b", fontSize: 13 }}>{notice}</p>}
    <div style={{ display: "grid", gap: 12, marginTop: 18 }}>
      {feedback?.reviews.map(review => <article key={review.id} style={{ borderTop: "1px solid #343438", paddingTop: 12 }}>
        <div style={{ display: "flex", justifyContent: "space-between", color: "#99958e", fontSize: 12 }}>
          <strong>{review.author_name}</strong><span>{review.created_at ? new Date(review.created_at).toLocaleDateString() : ""}</span>
        </div>
        <p style={{ lineHeight: 1.65, whiteSpace: "pre-wrap" }}>{review.body}</p>
        <button type="button" disabled={busy} onClick={() => reportReview(review.id)} style={{ border: 0, background: "transparent", color: "#a9a6a0", padding: 0, fontSize: 12, cursor: "pointer" }}>Report review</button>
      </article>)}
      {feedback && feedback.reviews.length === 0 && <p style={{ color: "#99958e", fontSize: 13 }}>No reviews yet.</p>}
    </div>
  </section>;
}

export default function PublicProjectProfile({ slug }: { slug: string }) {
  const [profile, setProfile] = useState<Profile | null>(null);
  const [trailerId, setTrailerId] = useState("");
  const [error, setError] = useState("");
  useEffect(() => {
    let active = true;
    jsonRequest<Profile>(`/api/public/projects/${encodeURIComponent(slug)}`)
      .then(data => { if (active) { setProfile(data); setTrailerId(data.trailers[0]?.id || ""); } })
      .catch(reason => { if (active) setError(reason instanceof Error ? reason.message : "Project profile unavailable."); });
    return () => { active = false; };
  }, [slug]);

  const shell = { minHeight: "100vh", background: "#101114", color: "#f5f3ef", padding: "clamp(24px, 6vw, 80px)", boxSizing: "border-box" as const, fontFamily: "Inter, ui-sans-serif, system-ui, sans-serif" };
  const content = { maxWidth: 1100, margin: "0 auto" };
  if (error) return <main style={shell}><div style={content}><a href="/discover" style={{ color: "#c9a77b" }}>← Discover ideas</a><h1>Project unavailable</h1><p>{error}</p></div></main>;
  if (!profile) return <main style={shell}><div style={content}>Loading project…</div></main>;
  const activeTrailer = profile.trailers.find(item => item.id === trailerId) || profile.trailers[0];

  return <main style={shell}><div style={content}>
    <header style={{ display: "flex", justifyContent: "space-between", marginBottom: 48 }}>
      <a href="/" style={{ color: "#e8c99b", textDecoration: "none", letterSpacing: ".16em", fontWeight: 700 }}>STORYFORGE</a>
      <a href="/discover" style={{ color: "#a9a6a0", textDecoration: "none" }}>Discover ideas ↗</a>
    </header>
    <div style={{ color: "#c9a77b", fontSize: 12, letterSpacing: ".18em", textTransform: "uppercase" }}>{profile.genre || profile.category} · {profile.format === "tv_series" ? "TV series" : "Film idea"}</div>
    <h1 style={{ fontSize: "clamp(42px, 8vw, 82px)", lineHeight: 1.02, margin: "14px 0" }}>{profile.title}</h1>
    {profile.hero_image_url && <img src={profile.hero_image_url} alt="" fetchPriority="high" style={{ width: "100%", maxHeight: 560, objectFit: "cover", aspectRatio: "16 / 9", borderRadius: 10, margin: "24px 0" }} />}
    {profile.tagline && <p style={{ fontSize: 22, color: "#d0cdc7", maxWidth: 800, lineHeight: 1.5 }}>{profile.tagline}</p>}
    <p style={{ color: "#99958e", fontSize: 13 }}>Created by {profile.creator_name}</p>
    {profile.logline && <p style={{ fontSize: 19, color: "#d0cdc7", maxWidth: 820, lineHeight: 1.7 }}>{profile.logline}</p>}
    {profile.synopsis && <section style={{ maxWidth: 850, marginTop: 38 }}><h2>About the idea</h2><p style={{ whiteSpace: "pre-wrap", lineHeight: 1.8, color: "#c7c3bc" }}>{profile.synopsis}</p></section>}

    {profile.trailers.length > 0 && <section style={{ marginTop: 44 }}>
      <h2>Trailers</h2>
      <p style={{ color: "#99958e" }}>Different trailer cuts can present the same idea in different ways.</p>
      <div style={{ display: "flex", flexWrap: "wrap", gap: 8, margin: "16px 0" }}>
        {profile.trailers.map(trailer => <button key={trailer.id} type="button" onClick={() => setTrailerId(trailer.id)} aria-pressed={trailer.id === activeTrailer?.id} style={{ padding: "9px 14px", borderRadius: 6, border: "1px solid #45434a", background: trailer.id === activeTrailer?.id ? "#3a3025" : "#17171c", color: "#f5f3ef", cursor: "pointer" }}>{trailer.title}</button>)}
      </div>
      {activeTrailer && <><video key={activeTrailer.id} controls playsInline preload="metadata" style={{ width: "100%", maxHeight: "68vh", background: "#050505", borderRadius: 8 }}><source src={activeTrailer.video_url} type="video/mp4" /></video><AudienceFeedback slug={slug} subjectType="trailer" trailerId={activeTrailer.id} title={`Review this trailer: ${activeTrailer.title}`} /></>}
    </section>}

    {profile.screenshots.length > 0 && <section style={{ marginTop: 46 }}>
      <h2>Selected frames</h2>
      <div style={{ display: "grid", gridTemplateColumns: "repeat(auto-fit, minmax(230px, 1fr))", gap: 12 }}>
        {profile.screenshots.map(shot => <figure key={shot.index} style={{ margin: 0 }}><img src={shot.image_url} alt={shot.caption || "Selected frame from the project"} loading="lazy" style={{ width: "100%", aspectRatio: "16 / 9", objectFit: "cover", borderRadius: 7 }} />{shot.caption && <figcaption style={{ color: "#99958e", fontSize: 13, marginTop: 6 }}>{shot.caption}</figcaption>}</figure>)}
      </div>
    </section>}

    {profile.credits.length > 0 && <section style={{ marginTop: 46 }}>
      <h2>Project credits</h2>
      <div style={{ display: "grid", gridTemplateColumns: "repeat(auto-fit, minmax(200px, 1fr))", gap: 12 }}>
        {profile.credits.map((credit, index) => <div key={index} style={{ borderTop: "1px solid #343438", paddingTop: 10 }}><strong>{credit.public_name}</strong><p style={{ margin: "5px 0", color: "#99958e", fontSize: 13 }}>{credit.role_label}</p></div>)}
      </div>
    </section>}
    <AudienceFeedback slug={slug} subjectType="idea" title="Review the idea" />
    <footer style={{ borderTop: "1px solid #343438", marginTop: 60, paddingTop: 20, color: "#85827d", fontSize: 12 }}>A project idea on StoryForge · {profile.slug}</footer>
  </div></main>;
}
