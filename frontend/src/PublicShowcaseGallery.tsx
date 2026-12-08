import { useEffect, useState } from "react";

type ProjectCard = {
  slug: string; title: string; tagline: string; synopsis: string; genre: string;
  category: string; format: string; profile_url: string; trailer_count: number; screenshot_count: number; cover_image_url: string | null; idea_rating_count: number; idea_average_score: number | null;
};

export default function PublicShowcaseGallery() {
  const [projects, setProjects] = useState<ProjectCard[]>([]);
  const [error, setError] = useState("");
  useEffect(() => {
    fetch("/api/public/projects")
      .then(async response => {
        if (!response.ok) throw new Error("Could not load public project ideas.");
        return response.json() as Promise<ProjectCard[]>;
      })
      .then(setProjects)
      .catch(reason => setError(reason instanceof Error ? reason.message : "Could not load public project ideas."));
  }, []);

  return <section style={{ margin: "34px 0 52px" }}>
    <div style={{ color: "#c9a77b", fontSize: 12, letterSpacing: ".18em" }}>IDEAS IN DEVELOPMENT</div>
    <h2 style={{ fontSize: "clamp(28px, 4vw, 42px)", margin: "10px 0" }}>Discover the next great story.</h2>
    <p style={{ color: "#aaa69f", maxWidth: 700, lineHeight: 1.7 }}>Explore concepts at every stage. A project can be showcased long before a finished film exists, with optional cinematic trailers to bring the idea to life.</p>
    {error && <p role="status" style={{ color: "#e49a8e" }}>{error}</p>}
    {projects.length === 0 && !error ? <p style={{ color: "#99958e" }}>No public project ideas yet. Be the first to share one.</p> :
      <div style={{ display: "grid", gridTemplateColumns: "repeat(auto-fit, minmax(250px, 1fr))", gap: 14, marginTop: 22 }}>
        {projects.map(project => <a key={project.slug} href={project.profile_url} style={{ display: "block", padding: 20, border: "1px solid #343438", borderRadius: 9, background: "#17171c", color: "#f5f3ef", textDecoration: "none" }}>
          {project.cover_image_url && <img src={project.cover_image_url} alt="" loading="lazy" style={{ width: "100%", aspectRatio: "16 / 9", objectFit: "cover", borderRadius: 6, marginBottom: 14 }} />}
          <div style={{ color: "#c9a77b", fontSize: 11, letterSpacing: ".12em", textTransform: "uppercase" }}>{project.genre || project.category} · {project.format === "tv_series" ? "Series" : "Film"}</div>
          <h3 style={{ fontSize: 22, margin: "10px 0" }}>{project.title}</h3>
          {project.tagline && <p style={{ color: "#d0cdc7", lineHeight: 1.5 }}>{project.tagline}</p>}
          <p style={{ color: "#99958e", fontSize: 13, lineHeight: 1.6 }}>{project.synopsis.slice(0, 180)}{project.synopsis.length > 180 ? "…" : ""}</p>
          <div style={{ color: "#99958e", fontSize: 12, marginTop: 14 }}>{project.trailer_count} featured trailer{project.trailer_count === 1 ? "" : "s"} · {project.screenshot_count} selected frame{project.screenshot_count === 1 ? "" : "s"}</div>
          <div style={{ color: "#e8c99b", fontSize: 13, marginTop: 8 }}>Idea score: {project.idea_average_score?.toFixed(1) ?? "—"} / 10 · {project.idea_rating_count} scores</div>
          <span style={{ display: "inline-block", color: "#e8c99b", marginTop: 14, fontSize: 13 }}>Explore project →</span>
        </a>)}
      </div>}
  </section>;
}
