import { FormEvent, useEffect, useState } from "react";

type CreatorProfile = {
  creator_name: string; public_slug: string; bio: string; avatar_url: string | null;
  website_url: string | null; visibility: "private" | "public"; public_url: string | null;
};

export default function CreatorProfileSettings() {
  const [profile, setProfile] = useState<CreatorProfile | null>(null);
  const [bio, setBio] = useState("");
  const [avatarUrl, setAvatarUrl] = useState("");
  const [websiteUrl, setWebsiteUrl] = useState("");
  const [visibility, setVisibility] = useState<"private" | "public">("private");
  const [busy, setBusy] = useState(false);
  const [message, setMessage] = useState("");
  const [error, setError] = useState("");

  async function load() {
    const response = await fetch("/api/me/creator-profile");
    if (!response.ok) throw new Error("Could not load creator profile.");
    const value = await response.json() as CreatorProfile;
    setProfile(value); setBio(value.bio); setAvatarUrl(value.avatar_url || "");
    setWebsiteUrl(value.website_url || ""); setVisibility(value.visibility);
  }
  useEffect(() => { load().catch(reason => setError(reason instanceof Error ? reason.message : "Could not load profile.")); }, []);

  async function save(event: FormEvent) {
    event.preventDefault(); setBusy(true); setError(""); setMessage("");
    try {
      const response = await fetch("/api/me/creator-profile", {
        method: "PUT", headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ bio, avatar_url: avatarUrl.trim() || null, website_url: websiteUrl.trim() || null, visibility }),
      });
      const value = await response.json();
      if (!response.ok) throw new Error(value.detail || "Could not save creator profile.");
      setProfile(value); setMessage("Creator profile saved.");
    } catch (reason) { setError(reason instanceof Error ? reason.message : "Could not save profile."); }
    finally { setBusy(false); }
  }

  return <main style={{ minHeight: "100vh", background: "#101114", color: "#f5f3ef", padding: "clamp(24px,6vw,80px)", boxSizing: "border-box", fontFamily: "Inter,ui-sans-serif,system-ui,sans-serif" }}>
    <div style={{ maxWidth: 760, margin: "0 auto" }}>
      <header style={{ display: "flex", justifyContent: "space-between", marginBottom: 44 }}>
        <a href="/" style={{ color: "#e8c99b", textDecoration: "none", letterSpacing: ".16em", fontWeight: 700 }}>STORYFORGE</a>
        <a href="/discover" style={{ color: "#aaa69f", textDecoration: "none" }}>Discover ↗</a>
      </header>
      <div style={{ color: "#c9a77b", fontSize: 12, letterSpacing: ".18em" }}>YOUR PUBLIC IDENTITY</div>
      <h1 style={{ fontSize: "clamp(34px,6vw,58px)", margin: "12px 0" }}>Creator profile</h1>
      {profile && <p style={{ color: "#aaa69f" }}>Your permanent profile address is <strong>/creators/{profile.public_slug}</strong>.</p>}
      <form onSubmit={save} style={{ display: "grid", gap: 16, padding: 22, background: "#17171c", border: "1px solid #303037", borderRadius: 12 }}>
        <label>Biography<textarea rows={6} maxLength={2400} value={bio} onChange={event => setBio(event.target.value)} placeholder="Introduce yourself, your creative interests and the kinds of stories you make." /></label>
        <label>Avatar image URL<input type="url" maxLength={500} value={avatarUrl} onChange={event => setAvatarUrl(event.target.value)} placeholder="https://…" /></label>
        <label>Website or portfolio URL<input type="url" maxLength={500} value={websiteUrl} onChange={event => setWebsiteUrl(event.target.value)} placeholder="https://…" /></label>
        <label>Profile visibility<select value={visibility} onChange={event => setVisibility(event.target.value as "private" | "public")}><option value="private">Private — not listed publicly</option><option value="public">Public — show my creator page</option></select></label>
        <p style={{ color: "#99958e", fontSize: 13, lineHeight: 1.6, margin: 0 }}>A public creator page lists only your public project ideas and public finished releases. Private and unlisted work is never included.</p>
        {error && <p role="alert" style={{ color: "#e49a8e" }}>{error}</p>}
        {message && <p role="status" style={{ color: "#b7d6b0" }}>{message}</p>}
        <button type="submit" disabled={busy || !profile}>{busy ? "Saving…" : "Save creator profile"}</button>
      </form>
      {profile?.public_url && <p style={{ marginTop: 18 }}><a href={profile.public_url} style={{ color: "#e8c99b" }}>View your public creator page ↗</a></p>}
    </div>
  </main>;
}
