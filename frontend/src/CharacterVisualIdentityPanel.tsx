import { useEffect, useMemo, useState } from "react";
import { ImagePlus, Save, UserRound, Video } from "lucide-react";

type Character = { id: string; name: string; status: string; visual_description?: string };
type ReferenceRole = "identity_portrait" | "turnaround" | "expression" | "wardrobe" | "movement" | "approved_render" | "previous_shot" | "voice_sample" | "other";
type ReferenceAsset = {
  id: string; label: string; reference_role: ReferenceRole; media_type: "image" | "video" | "audio";
  original_filename: string; version: number; size_bytes: number; sha256: string;
  status: "active" | "archived"; download_url: string;
};
type ProfileReference = { asset: ReferenceAsset; usage_role: ReferenceRole; order_index: number; notes: string };
type VisualProfile = {
  id: string; character_id: string; revision: number;
  appearance_json: Record<string, unknown>; wardrobe_json: Record<string, unknown>;
  voice_json: Record<string, unknown>; performance_json: Record<string, unknown>;
  prompt_guidance: string; references: ProfileReference[];
};
type Props = { projectId: string; characters: Character[]; canManage: boolean };

const roles: { value: ReferenceRole; label: string }[] = [
  { value: "identity_portrait", label: "Master identity portrait" },
  { value: "turnaround", label: "Character turnaround" },
  { value: "expression", label: "Expression reference" },
  { value: "wardrobe", label: "Wardrobe reference" },
  { value: "movement", label: "Movement reference video" },
  { value: "approved_render", label: "Approved generated render" },
  { value: "previous_shot", label: "Previous shot / continuity" },
  { value: "voice_sample", label: "Voice sample" },
  { value: "other", label: "Other reference" },
];

async function api<T>(path: string, init?: RequestInit): Promise<T> {
  const response = await fetch(path, {
    ...init,
    headers: init?.body instanceof FormData
      ? { ...(init?.headers || {}) }
      : { "Content-Type": "application/json", ...(init?.headers || {}) },
  });
  if (!response.ok) {
    const body = await response.json().catch(() => null);
    throw new Error(body?.detail || `Request failed (${response.status})`);
  }
  return response.json() as Promise<T>;
}

function valueOf(source: Record<string, unknown> | undefined, key: string): string {
  const value = source?.[key];
  return typeof value === "string" ? value : "";
}

function linesOf(value: unknown): string {
  return Array.isArray(value) ? value.filter(item => typeof item === "string").join("\n") : "";
}

export default function CharacterVisualIdentityPanel({ projectId, characters, canManage }: Props) {
  const activeCharacters = useMemo(() => characters.filter(character => character.status === "active"), [characters]);
  const [characterId, setCharacterId] = useState("");
  const [profile, setProfile] = useState<VisualProfile | null>(null);
  const [assets, setAssets] = useState<ReferenceAsset[]>([]);
  const [selectedAssetIds, setSelectedAssetIds] = useState<string[]>([]);
  const [appearance, setAppearance] = useState({
    overall_description: "", age_appearance: "", skin: "", hair_colour: "", hair_style: "", eyes: "",
    face: "", body_build: "", height: "", distinguishing_features: "",
  });
  const [wardrobe, setWardrobe] = useState({ default_outfit: "", continuity_rules: "" });
  const [voice, setVoice] = useState({ language: "English", quality: "", accent: "", notes: "" });
  const [performance, setPerformance] = useState({ posture: "", gestures: "", expressions: "", mannerisms: "" });
  const [promptGuidance, setPromptGuidance] = useState("");
  const [referenceLabel, setReferenceLabel] = useState("");
  const [referenceRole, setReferenceRole] = useState<ReferenceRole>("identity_portrait");
  const [file, setFile] = useState<File | null>(null);
  const [loading, setLoading] = useState(false);
  const [saving, setSaving] = useState(false);
  const [error, setError] = useState("");
  const [notice, setNotice] = useState("");

  useEffect(() => {
    if (!characterId && activeCharacters.length) setCharacterId(activeCharacters[0].id);
    if (characterId && !activeCharacters.some(character => character.id === characterId)) setCharacterId(activeCharacters[0]?.id || "");
  }, [activeCharacters, characterId]);

  useEffect(() => {
    if (!characterId) {
      setProfile(null); setAssets([]); setSelectedAssetIds([]);
      return;
    }
    let alive = true;
    setLoading(true); setError("");
    Promise.all([
      api<VisualProfile | null>(`/api/projects/${projectId}/characters/${characterId}/visual-profile`),
      api<ReferenceAsset[]>(`/api/projects/${projectId}/characters/${characterId}/references`),
    ]).then(([saved, references]) => {
      if (!alive) return;
      setProfile(saved); setAssets(references);
      setSelectedAssetIds(saved?.references.map(reference => reference.asset.id) || []);
      const a = saved?.appearance_json || {};
      const w = saved?.wardrobe_json || {};
      const v = saved?.voice_json || {};
      const p = saved?.performance_json || {};
      setAppearance({
        overall_description: valueOf(a, "overall_description") || activeCharacters.find(character => character.id === characterId)?.visual_description || "",
        age_appearance: valueOf(a, "age_appearance"), skin: valueOf(a, "skin"),
        hair_colour: valueOf(a, "hair_colour"), hair_style: valueOf(a, "hair_style"),
        eyes: valueOf(a, "eyes"), face: valueOf(a, "face"), body_build: valueOf(a, "body_build"),
        height: valueOf(a, "height"), distinguishing_features: valueOf(a, "distinguishing_features"),
      });
      setWardrobe({ default_outfit: valueOf(w, "default_outfit"), continuity_rules: linesOf(w.continuity_rules) });
      setVoice({ language: valueOf(v, "language") || "English", quality: valueOf(v, "quality"), accent: valueOf(v, "accent"), notes: valueOf(v, "notes") });
      setPerformance({
        posture: valueOf(p, "posture"), gestures: linesOf(p.gestures),
        expressions: linesOf(p.expressions), mannerisms: linesOf(p.mannerisms),
      });
      setPromptGuidance(saved?.prompt_guidance || "");
    }).catch(err => {
      if (alive) setError(err instanceof Error ? err.message : "Could not load character identity.");
    }).finally(() => { if (alive) setLoading(false); });
    return () => { alive = false; };
  }, [projectId, characterId, activeCharacters]);

  async function uploadReference() {
    if (!characterId || !file || !referenceLabel.trim()) return;
    setSaving(true); setError(""); setNotice("");
    try {
      const form = new FormData();
      form.append("label", referenceLabel.trim());
      form.append("reference_role", referenceRole);
      form.append("file", file);
      const uploaded = await api<ReferenceAsset>(
        `/api/projects/${projectId}/characters/${characterId}/references`,
        { method: "POST", body: form },
      );
      setAssets(current => [...current, uploaded].sort((a, b) => a.label.localeCompare(b.label) || b.version - a.version));
      setSelectedAssetIds(current => [...new Set([...current, uploaded.id])]);
      setReferenceLabel(""); setFile(null);
      setNotice("Reference uploaded and selected for the next profile revision.");
    } catch (err) {
      setError(err instanceof Error ? err.message : "Reference upload failed.");
    } finally { setSaving(false); }
  }

  async function saveProfile() {
    if (!characterId) return;
    setSaving(true); setError(""); setNotice("");
    try {
      const references = assets.filter(asset => selectedAssetIds.includes(asset.id)).map((asset, order_index) => ({
        asset_id: asset.id, usage_role: asset.reference_role, order_index,
      }));
      const saved = await api<VisualProfile>(
        `/api/projects/${projectId}/characters/${characterId}/visual-profile`,
        {
          method: "POST",
          body: JSON.stringify({
            expected_revision: profile?.revision || 0,
            appearance_json: appearance,
            wardrobe_json: { default_outfit: wardrobe.default_outfit, continuity_rules: wardrobe.continuity_rules.split("\n").map(line => line.trim()).filter(Boolean) },
            voice_json: voice,
            performance_json: {
              posture: performance.posture,
              gestures: performance.gestures.split("\n").map(line => line.trim()).filter(Boolean),
              expressions: performance.expressions.split("\n").map(line => line.trim()).filter(Boolean),
              mannerisms: performance.mannerisms.split("\n").map(line => line.trim()).filter(Boolean),
            },
            prompt_guidance: promptGuidance,
            references,
          }),
        },
      );
      setProfile(saved);
      setNotice(`Character identity saved as revision ${saved.revision}. Earlier revisions remain available for continuity.`);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Character identity could not be saved.");
    } finally { setSaving(false); }
  }

  const updateAppearance = (key: keyof typeof appearance, value: string) => setAppearance(current => ({ ...current, [key]: value }));
  const updateWardrobe = (key: keyof typeof wardrobe, value: string) => setWardrobe(current => ({ ...current, [key]: value }));
  const updateVoice = (key: keyof typeof voice, value: string) => setVoice(current => ({ ...current, [key]: value }));
  const updatePerformance = (key: keyof typeof performance, value: string) => setPerformance(current => ({ ...current, [key]: value }));

  return (
    <section className="casting-panel character-identity-panel">
      <div className="casting-panel-heading">
        <div><div className="section-kicker">AI CHARACTER CONSISTENCY</div><h3>Visual identity & reference library</h3></div>
        <UserRound size={17} />
      </div>
      <p className="muted-note">Keep a permanent visual identity for each character. Approved images, previous shots, movement and voice references can be attached to immutable profile revisions.</p>
      <label className="character-identity-select">Character
        <select value={characterId} onChange={event => setCharacterId(event.target.value)} disabled={!activeCharacters.length || loading}>
          {activeCharacters.map(character => <option key={character.id} value={character.id}>{character.name}</option>)}
        </select>
      </label>
      {loading && <p className="muted-note">Loading character profile…</p>}
      {characterId && !loading && <>
        <div className="character-identity-grid">
          <section>
            <h4>Appearance identity</h4>
            <div className="casting-form">
              <label className="character-identity-wide">Overall visual description<textarea rows={3} value={appearance.overall_description} onChange={event => updateAppearance("overall_description", event.target.value)} disabled={!canManage} placeholder="Preserve the existing character design description and refine it here." /></label>
              <label>Age appearance<input value={appearance.age_appearance} onChange={event => updateAppearance("age_appearance", event.target.value)} disabled={!canManage} placeholder="e.g. early thirties" /></label>
              <label>Skin<input value={appearance.skin} onChange={event => updateAppearance("skin", event.target.value)} disabled={!canManage} /></label>
              <label>Hair colour<input value={appearance.hair_colour} onChange={event => updateAppearance("hair_colour", event.target.value)} disabled={!canManage} /></label>
              <label>Hair style<input value={appearance.hair_style} onChange={event => updateAppearance("hair_style", event.target.value)} disabled={!canManage} /></label>
              <label>Eyes<input value={appearance.eyes} onChange={event => updateAppearance("eyes", event.target.value)} disabled={!canManage} /></label>
              <label>Face<input value={appearance.face} onChange={event => updateAppearance("face", event.target.value)} disabled={!canManage} /></label>
              <label>Body build<input value={appearance.body_build} onChange={event => updateAppearance("body_build", event.target.value)} disabled={!canManage} /></label>
              <label>Height<input value={appearance.height} onChange={event => updateAppearance("height", event.target.value)} disabled={!canManage} /></label>
              <label className="character-identity-wide">Distinguishing features<textarea rows={2} value={appearance.distinguishing_features} onChange={event => updateAppearance("distinguishing_features", event.target.value)} disabled={!canManage} /></label>
            </div>
          </section>
          <section>
            <h4>Wardrobe & continuity</h4>
            <div className="casting-form">
              <label>Default outfit<input value={wardrobe.default_outfit} onChange={event => updateWardrobe("default_outfit", event.target.value)} disabled={!canManage} /></label>
              <label>Wardrobe continuity rules<textarea rows={4} value={wardrobe.continuity_rules} onChange={event => updateWardrobe("continuity_rules", event.target.value)} disabled={!canManage} placeholder="One rule per line" /></label>
            </div>
            <h4>Voice identity</h4>
            <div className="casting-form">
              <label>Language<input value={voice.language} onChange={event => updateVoice("language", event.target.value)} disabled={!canManage} /></label>
              <label>Voice quality<input value={voice.quality} onChange={event => updateVoice("quality", event.target.value)} disabled={!canManage} placeholder="e.g. low, warm, slightly breathy" /></label>
              <label>Accent<input value={voice.accent} onChange={event => updateVoice("accent", event.target.value)} disabled={!canManage} /></label>
              <label>Voice notes<textarea rows={2} value={voice.notes} onChange={event => updateVoice("notes", event.target.value)} disabled={!canManage} /></label>
            </div>
            <h4>Performance identity</h4>
            <div className="casting-form">
              <label>Posture<input value={performance.posture} onChange={event => updatePerformance("posture", event.target.value)} disabled={!canManage} /></label>
              <label>Gestures<textarea rows={2} value={performance.gestures} onChange={event => updatePerformance("gestures", event.target.value)} disabled={!canManage} placeholder="One per line" /></label>
              <label>Expressions<textarea rows={2} value={performance.expressions} onChange={event => updatePerformance("expressions", event.target.value)} disabled={!canManage} placeholder="One per line" /></label>
              <label>Mannerisms<textarea rows={2} value={performance.mannerisms} onChange={event => updatePerformance("mannerisms", event.target.value)} disabled={!canManage} placeholder="One per line" /></label>
            </div>
          </section>
        </div>

        <section className="character-reference-library">
          <div className="character-reference-heading"><div><h4>Character reference assets</h4><small>{assets.length} active reference assets · Profile revision {profile?.revision || 0}</small></div><ImagePlus size={16} /></div>
          {assets.map(asset => <label className="character-reference-row" key={asset.id}>
            <input type="checkbox" checked={selectedAssetIds.includes(asset.id)} disabled={!canManage} onChange={event => setSelectedAssetIds(current => event.target.checked ? [...current, asset.id] : current.filter(id => id !== asset.id))} />
            <span className="character-reference-icon">{asset.media_type === "video" ? <Video size={15} /> : <ImagePlus size={15} />}</span>
            <span className="character-reference-meta"><strong>{asset.label} {asset.version > 1 ? `· v${asset.version}` : ""}</strong><small>{asset.reference_role.replace(/_/g, " ")} · {asset.media_type} · {asset.original_filename}</small></span>
            <a href={asset.download_url} target="_blank" rel="noreferrer">Open</a>
          </label>)}
          {!assets.length && <p className="muted-note">No reference assets uploaded yet.</p>}
          {canManage && <div className="character-reference-upload">
            <label>Reference label<input value={referenceLabel} onChange={event => setReferenceLabel(event.target.value)} placeholder="e.g. Master portrait front view" /></label>
            <label>Reference role<select value={referenceRole} onChange={event => setReferenceRole(event.target.value as ReferenceRole)}>{roles.map(role => <option key={role.value} value={role.value}>{role.label}</option>)}</select></label>
            <label>File<input type="file" accept={referenceRole === "voice_sample" ? "audio/*" : referenceRole === "movement" ? "video/*" : "image/*,video/*,audio/*"} onChange={event => setFile(event.target.files?.[0] || null)} /></label>
            <button type="button" className="secondary-button" disabled={saving || !referenceLabel.trim() || !file} onClick={uploadReference}>Upload reference</button>
          </div>}
        </section>

        <label className="character-identity-prompt">AI generation guidance<textarea rows={3} value={promptGuidance} onChange={event => setPromptGuidance(event.target.value)} disabled={!canManage} placeholder="Rules the video model must preserve across every shot…" /></label>
        {canManage && <button type="button" className="secondary-button" disabled={saving} onClick={saveProfile}><Save size={13} /> Save new identity revision</button>}
      </>}
      {error && <p className="form-error">{error}</p>}
      {notice && <p className="form-success">{notice}</p>}
    </section>
  );
}
