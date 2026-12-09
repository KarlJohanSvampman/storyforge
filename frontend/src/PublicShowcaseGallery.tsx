import { FormEvent, useEffect, useState } from "react";

type DiscoveryFacets = { genres: string[]; creators: { slug: string; name: string; url: string }[] };

type ProjectCard = {
  slug: string; title: string; tagline: string; synopsis: string; genre: string;
  category: string; format: string; creator_name: string; profile_url: string;
  trailer_count: number; screenshot_count: number; cover_image_url: string | null;
  idea_rating_count: number; idea_average_score: number | null; creator_profile_url: string | null;
};

const PAGE_SIZE = 12;

export default function PublicShowcaseGallery() {
  const [projects, setProjects] = useState<ProjectCard[]>([]);
  const [facets, setFacets] = useState<DiscoveryFacets>({ genres: [], creators: [] });
  const [query, setQuery] = useState("");
  const [genre, setGenre] = useState("");
  const [creator, setCreator] = useState("");
  const [category, setCategory] = useState("");
  const [format, setFormat] = useState("");
  const [sort, setSort] = useState("recent");
  const [offset, setOffset] = useState(0);
  const [hasMore, setHasMore] = useState(false);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState("");

  function buildParams(start: number) {
    const params = new URLSearchParams({ limit: String(PAGE_SIZE), offset: String(start), sort });
    if (query.trim()) params.set("q", query.trim());
    if (genre.trim()) params.set("genre", genre.trim());
    if (creator.trim()) params.set("creator", creator.trim());
    if (category) params.set("category", category);
    if (format) params.set("format", format);
    return params;
  }

  async function search(event?: FormEvent) {
    event?.preventDefault();
    setLoading(true); setError(""); setOffset(0);
    try {
      const response = await fetch(`/api/public/projects?${buildParams(0)}`);
      if (!response.ok) throw new Error("Could not load public project ideas.");
      const result = await response.json() as ProjectCard[];
      setProjects(result);
      setHasMore(result.length === PAGE_SIZE);
    } catch (reason) { setError(reason instanceof Error ? reason.message : "Could not load public project ideas."); }
    finally { setLoading(false); }
  }

  async function loadMore() {
    if (loading || !hasMore) return;
    const nextOffset = offset + PAGE_SIZE;
    setLoading(true); setError("");
    try {
      const response = await fetch(`/api/public/projects?${buildParams(nextOffset)}`);
      if (!response.ok) throw new Error("Could not load more public project ideas.");
      const result = await response.json() as ProjectCard[];
      setProjects(current => [...current, ...result]);
      setOffset(nextOffset);
      setHasMore(result.length === PAGE_SIZE);
    } catch (reason) { setError(reason instanceof Error ? reason.message : "Could not load more public project ideas."); }
    finally { setLoading(false); }
  }

  useEffect(() => {
    search();
    fetch("/api/public/discovery/facets").then(response => response.ok ? response.json() : null).then(value => { if (value) setFacets(value); }).catch(() => undefined);
  }, []);

  return <section style={{ margin: "34px 0 52px" }}>
    <div style={{ color: "#c9a77b", fontSize: 12, letterSpacing: ".18em" }}>IDEAS IN DEVELOPMENT</div>
    <h2 style={{ fontSize: "clamp(28px, 4vw, 42px)", margin: "10px 0" }}>Discover the next great story.</h2>
    <p style={{ color: "#aaa69f", maxWidth: 700, lineHeight: 1.7 }}>Explore concepts at every stage. A project can be showcased long before a finished film exists, with optional cinematic trailers to bring the idea to life.</p>
    <form onSubmit={search} style={{ display: "grid", gridTemplateColumns: "repeat(auto-fit, minmax(150px, 1fr))", gap: 10, padding: 16, background: "#17171c", borderRadius: 10, margin: "22px 0" }}>
      <label>Search ideas<input value={query} onChange={event => setQuery(event.target.value)} placeholder="Title, logline or synopsis" /></label>
      <label>Genre<select value={genre} onChange={event => setGenre(event.target.value)}><option value="">All genres</option>{facets.genres.map(item => <option key={item} value={item}>{item}</option>)}</select></label>
      <label>Creator<select value={creator} onChange={event => setCreator(event.target.value)}><option value="">All creators</option>{facets.creators.map(item => <option key={item.slug} value={item.name}>{item.name}</option>)}</select></label>
      <label>Category<select value={category} onChange={event => setCategory(event.target.value)}><option value="">All categories</option><option value="fiction">Fiction</option><option value="documentary">Documentary</option></select></label>
      <label>Format<select value={format} onChange={event => setFormat(event.target.value)}><option value="">All formats</option><option value="movie">Film</option><option value="tv_series">TV series</option></select></label>
      <label>Sort by<select value={sort} onChange={event => setSort(event.target.value)}><option value="recent">Recently updated</option><option value="popular">Most rated</option><option value="top_rated">Highest rated</option></select></label>
      <button type="submit" disabled={loading}>{loading ? "Searching…" : "Find ideas"}</button>
    </form>
    {error && <p role="alert" style={{ color: "#e49a8e" }}>{error}</p>}
    <div style={{ display: "flex", justifyContent: "space-between", color: "#99958e", fontSize: 13, marginBottom: 16 }}><span>{projects.length} ideas loaded</span><span>Public profiles only</span></div>
    {projects.length === 0 && !loading && !error ? <p style={{ color: "#99958e" }}>No public project ideas match those filters.</p> :
      <div style={{ display: "grid", gridTemplateColumns: "repeat(auto-fill, minmax(250px, 1fr))", gap: 14, marginTop: 22 }}>
        {projects.map(project => <article key={project.slug} style={{ display: "block", padding: 16, border: "1px solid #343438", borderRadius: 9, background: "#17171c", color: "#f5f3ef" }}>
          {project.cover_image_url ? <img src={project.cover_image_url} alt="" loading="lazy" style={{ width: "100%", aspectRatio: "16 / 9", objectFit: "cover", borderRadius: 6, marginBottom: 14 }} /> : <div style={{ width: "100%", aspectRatio: "16 / 9", display: "grid", placeItems: "center", background: "#24242b", borderRadius: 6, color: "#c9a77b", marginBottom: 14 }}>STORYFORGE</div>}
          <div style={{ color: "#c9a77b", fontSize: 11, letterSpacing: ".12em", textTransform: "uppercase" }}>{project.genre || project.category} · {project.format === "tv_series" ? "Series" : "Film"}</div>
          <h3 style={{ fontSize: 22, margin: "10px 0" }}><a href={project.profile_url} style={{ color: "inherit", textDecoration: "none" }}>{project.title}</a></h3>
          {project.tagline && <p style={{ color: "#d0cdc7", lineHeight: 1.5 }}>{project.tagline}</p>}
          <p style={{ color: "#99958e", fontSize: 13, lineHeight: 1.6 }}>{project.synopsis.slice(0, 180)}{project.synopsis.length > 180 ? "…" : ""}</p>
          <div style={{ color: "#99958e", fontSize: 12, marginTop: 14 }}>{project.creator_profile_url ? <a href={project.creator_profile_url} onClick={event => event.stopPropagation()} style={{ color: "#d8c19d" }}>{project.creator_name}</a> : project.creator_name} · {project.trailer_count} trailer{project.trailer_count === 1 ? "" : "s"} · {project.screenshot_count} frame{project.screenshot_count === 1 ? "" : "s"}</div>
          <div style={{ color: "#e8c99b", fontSize: 13, marginTop: 8 }}>Idea score: {project.idea_average_score?.toFixed(1) ?? "—"} / 10 · {project.idea_rating_count} ratings</div>
          <span style={{ display: "inline-block", color: "#e8c99b", marginTop: 14, fontSize: 13 }}>Explore project →</span>
        </article>)}
      </div>}
    {hasMore && <div style={{ textAlign: "center", marginTop: 26 }}><button type="button" onClick={loadMore} disabled={loading}>{loading ? "Loading…" : "Load more ideas"}</button></div>}
  </section>;
}
