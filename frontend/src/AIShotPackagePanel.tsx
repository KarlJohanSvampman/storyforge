import { useEffect, useState } from "react";
import { AlertTriangle, Download, Film, PackagePlus, RefreshCw } from "lucide-react";

type CastMember = { id: string; character_id?: string; character_name_snapshot: string };
type Reference = { id: string; label: string; reference_role: string; version: number; sha256: string };
type VideoAsset = { id: string; title: string; duration_ms: number; sha256: string };
type ProductionAsset = { id: string; name: string; asset_kind: string; version: number };
type AudioAsset = { id: string; title: string; duration_ms: number | null; content_type: string };
type ShotPackage = {
  id: string; shot_key: string; shot_order: number; revision: number; title: string;
  duration_ms: number; manifest_sha256: string; manifest_json: Record<string, any>;
  created_at: string; status?: string;
};
type AIJob = {
  id: string; package_id: string; status: string; progress: number; attempt: number;
  provider_name?: string | null; model_name?: string | null; error_message?: string;
  output?: { filename: string; content_type: string; size_bytes: number; sha256: string; duration_ms: number; width: number; height: number; download_url: string } | null;
};
type AIProfile = {
  worker_id: string; worker_name: string; profile_id: string; name: string;
  model_name: string; default_parameters: Record<string, unknown>; is_default: boolean;
  available: boolean; last_seen_at: string;
};
type Props = { projectId: string; sceneRunId: string; castMembers: CastMember[]; editable: boolean };

async function request<T>(path: string, init?: RequestInit): Promise<T> {
  const response = await fetch(path, {
    ...init,
    headers: { "Content-Type": "application/json", ...(init?.headers || {}) },
  });
  if (!response.ok) {
    const body = await response.json().catch(() => null);
    throw new Error(body?.detail || `Request failed (${response.status})`);
  }
  return response.json() as Promise<T>;
}

export default function AIShotPackagePanel({ projectId, sceneRunId, castMembers, editable }: Props) {
  const root = `/api/projects/${projectId}`;
  const [packages, setPackages] = useState<ShotPackage[]>([]);
  const [jobs, setJobs] = useState<AIJob[]>([]);
  const [references, setReferences] = useState<Reference[]>([]);
  const [videos, setVideos] = useState<VideoAsset[]>([]);
  const [productionAssets, setProductionAssets] = useState<ProductionAsset[]>([]);
  const [audioAssets, setAudioAssets] = useState<AudioAsset[]>([]);
  const [shotKey, setShotKey] = useState("shot-01");
  const [shotOrder, setShotOrder] = useState("1");
  const [title, setTitle] = useState("Opening shot");
  const [duration, setDuration] = useState("4000");
  const [intent, setIntent] = useState("");
  const [prompt, setPrompt] = useState("");
  const [camera, setCamera] = useState('{"lens_mm":35,"framing":"medium-wide","movement":"slow push-in"}');
  const [constraints, setConstraints] = useState('{"aspect_ratio":"16:9","frame_rate":24,"preserve_character_identity":true}');
  const [profileId, setProfileId] = useState("");
  const [availableProfiles, setAvailableProfiles] = useState<AIProfile[]>([]);
  const [resolution, setResolution] = useState("480x272");
  const [frameCount, setFrameCount] = useState("33");
  const [seed, setSeed] = useState("0");
  const [selectedReferences, setSelectedReferences] = useState<string[]>([]);
  const [selectedVideos, setSelectedVideos] = useState<string[]>([]);
  const [selectedProductionAssets, setSelectedProductionAssets] = useState<string[]>([]);
  const [selectedAudioAssets, setSelectedAudioAssets] = useState<string[]>([]);
  const [selectedPackage, setSelectedPackage] = useState<ShotPackage | null>(null);
  const [loading, setLoading] = useState(false);
  const [saving, setSaving] = useState(false);
  const [error, setError] = useState("");
  const [notice, setNotice] = useState("");

  async function refresh() {
    const [rows, jobRows] = await Promise.all([
      request<ShotPackage[]>(`${root}/scene-runs/${sceneRunId}/ai-shots`),
      request<AIJob[]>(`${root}/ai-production/jobs`),
    ]);
    setPackages(rows);
    setJobs(jobRows);
    if (selectedPackage) {
      const current = rows.find(row => row.id === selectedPackage.id);
      if (current) setSelectedPackage(current);
    }
  }

  useEffect(() => {
    let alive = true;
    const pollProfiles = () => {
      request<{ profiles: AIProfile[] }>('/api/ai-production/profiles').then(catalog => {
        if (!alive) return;
        const deduplicated = Array.from(catalog.profiles.reduce((map, profile) => {
          const previous = map.get(profile.profile_id);
          if (!previous || (profile.available && !previous.available)) map.set(profile.profile_id, profile);
          return map;
        }, new Map<string, AIProfile>()).values());
        setAvailableProfiles(deduplicated);
        const preferred = deduplicated.find(profile => profile.is_default && profile.available)
          || deduplicated.find(profile => profile.available)
          || deduplicated.find(profile => profile.is_default)
          || deduplicated[0];
        setProfileId(current => current && deduplicated.some(profile => profile.profile_id === current) ? current : (preferred?.profile_id || ""));
      }).catch(() => undefined);
    };
    pollProfiles();
    const profileTimer = window.setInterval(pollProfiles, 30000);
    setLoading(true); setError(''); setSelectedPackage(null);
    Promise.all([
      request<ShotPackage[]>(`${root}/scene-runs/${sceneRunId}/ai-shots`),
      request<AIJob[]>(`${root}/ai-production/jobs`),
      Promise.all(castMembers.filter(member => member.character_id).map(member =>
        request<Reference[]>(`${root}/characters/${member.character_id}/references`)
      )),
      request<VideoAsset[]>(`${root}/production/videos`),
      request<ProductionAsset[]>(`${root}/production-assets`),
      request<AudioAsset[]>(`${root}/production/media`),
      request<{ profiles: AIProfile[] }>(`/api/ai-production/profiles`).catch(() => ({ profiles: [] })),
    ]).then(([rows, jobRows, refGroups, videoRows, assetRows, audioRows, profileCatalog]) => {
      if (!alive) return;
      setPackages(rows);
      setJobs(jobRows);
      setReferences(refGroups.flat());
      setVideos(videoRows);
      setProductionAssets(assetRows);
      setAudioAssets(audioRows);
      const deduplicatedProfiles = Array.from(profileCatalog.profiles.reduce((map, profile) => {
        const previous = map.get(profile.profile_id);
        if (!previous || (profile.available && !previous.available)) map.set(profile.profile_id, profile);
        return map;
      }, new Map<string, AIProfile>()).values());
      setAvailableProfiles(deduplicatedProfiles);
      const preferred = deduplicatedProfiles.find(profile => profile.is_default && profile.available)
        || deduplicatedProfiles.find(profile => profile.available)
        || deduplicatedProfiles.find(profile => profile.is_default)
        || deduplicatedProfiles[0];
      setProfileId(current => current && deduplicatedProfiles.some(profile => profile.profile_id === current) ? current : (preferred?.profile_id || ""));
    }).catch(err => {
      if (alive) setError(err instanceof Error ? err.message : "Could not load AI production sources.");
    }).finally(() => { if (alive) setLoading(false); });
    return () => { alive = false; window.clearInterval(profileTimer); };
  }, [projectId, sceneRunId, castMembers.map(member => member.character_id || member.id).join(",")]);

  async function createPackage() {
    let cameraSpec: Record<string, unknown>;
    let generationConstraints: Record<string, unknown>;
    try {
      cameraSpec = JSON.parse(camera) as Record<string, unknown>;
      generationConstraints = JSON.parse(constraints) as Record<string, unknown>;
      if (!generationConstraints || Array.isArray(generationConstraints) || typeof generationConstraints !== "object") throw new Error("Generation constraints must be an object.");
      const [width, height] = resolution.split("x").map(Number);
      if (!profileId || !availableProfiles.some(profile => profile.profile_id === profileId)) throw new Error("Choose a generation profile advertised by a configured AI worker.");
      generationConstraints = { ...generationConstraints, profile_id: profileId, width, height, frame_count: Number(frameCount), seed: Number(seed) };
      if (![width, height, Number(frameCount), Number(seed)].every(Number.isSafeInteger) || Number(seed) < 0 || Number(frameCount) < 1 || Number(frameCount) > 241) throw new Error("Resolution, frame count and seed must be valid whole numbers.");
    } catch (err) {
      setError(err instanceof Error ? err.message : "Camera and generation constraints must be valid JSON objects.");
      return;
    }
    setSaving(true); setError(""); setNotice("");
    try {
      const created = await request<ShotPackage>(`${root}/scene-runs/${sceneRunId}/ai-shots`, {
        method: "POST",
        body: JSON.stringify({
          shot_key: shotKey, shot_order: Number(shotOrder), title,
          duration_ms: Number(duration), shot_intent: intent, prompt,
          camera_spec: cameraSpec, generation_constraints: generationConstraints,
          continuity_reference_asset_ids: selectedReferences,
          previs_video_asset_ids: selectedVideos,
          production_asset_ids: selectedProductionAssets,
          audio_reference_asset_ids: selectedAudioAssets,
        }),
      });
      setPackages(current => [...current.filter(item => item.shot_key !== created.shot_key), created].sort((a, b) => a.shot_order - b.shot_order));
      setSelectedPackage(created);
      setNotice(`Shot package revision ${created.revision} prepared. Its inputs are now pinned and checksummed.`);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Could not prepare AI shot package.");
    } finally { setSaving(false); }
  }


  async function queueSelectedPackage() {
    if (!selectedPackage) return;
    setSaving(true); setError(""); setNotice("");
    try {
      const job = await request<AIJob>(`${root}/ai-production/jobs`, {
        method: "POST",
        body: JSON.stringify({
          package_id: selectedPackage.id,
          idempotency_key: `shot-${selectedPackage.id}-${crypto.randomUUID()}`,
        }),
      });
      setJobs(current => [job, ...current.filter(item => item.id !== job.id)]);
      setNotice("Shot queued for the standalone AI generation worker.");
    } catch (err) {
      setError(err instanceof Error ? err.message : "Could not queue this shot.");
    } finally { setSaving(false); }
  }

  async function reviewJob(job: AIJob, decision: "approved" | "rejected") {
    setSaving(true); setError(""); setNotice("");
    try {
      const updated = await request<AIJob>(`${root}/ai-production/jobs/${job.id}/review`, {
        method: "POST", body: JSON.stringify({ decision, notes: "" }),
      });
      setJobs(current => current.map(item => item.id === updated.id ? updated : item));
      setNotice(decision === "approved" ? "Generated footage approved and added to character continuity references." : "Generated footage rejected.");
    } catch (err) {
      setError(err instanceof Error ? err.message : "Could not review generated footage.");
    } finally { setSaving(false); }
  }

  function downloadManifest() {
    if (!selectedPackage) return;
    const blob = new Blob([JSON.stringify(selectedPackage.manifest_json, null, 2)], { type: "application/json" });
    const url = URL.createObjectURL(blob);
    const anchor = document.createElement("a");
    anchor.href = url;
    anchor.download = `${selectedPackage.shot_key}-r${selectedPackage.revision}.storyforge-shot.json`;
    anchor.click();
    URL.revokeObjectURL(url);
  }

  const readiness = selectedPackage?.manifest_json.readiness as { ready_for_generation?: boolean; warnings?: string[] } | undefined;

  return <section className="production-panel ai-shot-package-panel">
    <div className="casting-panel-heading">
      <div><div className="section-kicker">M2.4.2 · AI PRODUCTION BRIDGE</div><h3>Prepare AI-generated shot</h3></div>
      <PackagePlus size={17} />
    </div>
    <p className="muted-note">Create a versioned shot brief that snapshots the screenplay, character identity revisions, reference assets, 3D assets, performances, camera and continuity inputs. The 3D previs remains a guide; the external AI server will generate the photorealistic footage.</p>
    {loading && <p className="muted-note">Loading shot packages and available references…</p>}
    {editable && <div className="ai-shot-form">
      <div className="ai-shot-fields">
        <label>Shot key<input value={shotKey} onChange={event => setShotKey(event.target.value)} placeholder="scene-01-shot-01" /></label>
        <label>Shot order<input type="number" min="1" value={shotOrder} onChange={event => setShotOrder(event.target.value)} /></label>
        <label>Title<input value={title} onChange={event => setTitle(event.target.value)} /></label>
        <label>Duration (ms)<input type="number" min="1" value={duration} onChange={event => setDuration(event.target.value)} /></label>
      </div>
      <label>Director's shot intent<textarea rows={2} value={intent} onChange={event => setIntent(event.target.value)} placeholder="What should the audience feel or notice?" /></label>
      <label>Generation prompt<textarea rows={3} value={prompt} onChange={event => setPrompt(event.target.value)} placeholder="Describe the photorealistic shot, action, environment and atmosphere…" /></label>
      <div className="ai-shot-fields">
        <label>Camera specification (JSON)<textarea rows={4} value={camera} onChange={event => setCamera(event.target.value)} /></label>
        <label>Additional generation constraints (JSON)<textarea rows={4} value={constraints} onChange={event => setConstraints(event.target.value)} /></label>
      </div>
      <div className="ai-shot-fields ai-shot-render-controls">
        <label>Generation profile<select value={profileId} onChange={event => setProfileId(event.target.value)}>
          {availableProfiles.length === 0 && <option value="">No worker profiles registered</option>}
          {availableProfiles.map(profile => <option key={profile.profile_id} value={profile.profile_id}>
            {profile.name} · {profile.model_name}{profile.available ? "" : " (worker offline)"}
          </option>)}
        </select></label>
        <label>Render resolution<select value={resolution} onChange={event => setResolution(event.target.value)}><option value="480x272">480 × 272 · low VRAM</option><option value="640x360">640 × 360 · medium</option><option value="832x480">832 × 480 · higher detail</option></select></label>
        <label>Frame count<select value={frameCount} onChange={event => setFrameCount(event.target.value)}><option value="33">33 · short test</option><option value="49">49 · short shot</option><option value="81">81 · longer shot</option><option value="121">121 · extended shot</option></select></label>
        <label>Seed<input type="number" min="0" value={seed} onChange={event => setSeed(event.target.value)} /></label>
      </div>
      <p className="muted-note">
        {availableProfiles.length
          ? "Profiles are reported by configured AI workers. The selected profile ID and render settings are pinned into the immutable shot package; workflow paths remain private to the worker."
          : "No AI worker has registered a generation profile yet. Configure and start the AI worker; you can still inspect existing shot packages."}
      </p>
      <div className="ai-shot-reference-selects">
        <label>Continuity references
          <select multiple value={selectedReferences} onChange={event => setSelectedReferences(Array.from(event.target.selectedOptions, option => option.value))}>
            {references.filter(reference => ["approved_render", "previous_shot"].includes(reference.reference_role)).map(reference =>
              <option key={reference.id} value={reference.id}>{reference.label} · v{reference.version}</option>
            )}
          </select>
        </label>
        <label>Previs video guides
          <select multiple value={selectedVideos} onChange={event => setSelectedVideos(Array.from(event.target.selectedOptions, option => option.value))}>
            {videos.map(video => <option key={video.id} value={video.id}>{video.title} · {Math.round(video.duration_ms / 1000)}s</option>)}
          </select>
        </label>
        <label>Props and extra 3D assets
          <select multiple value={selectedProductionAssets} onChange={event => setSelectedProductionAssets(Array.from(event.target.selectedOptions, option => option.value))}>
            {productionAssets.filter(asset => asset.asset_kind === "prop").map(asset => <option key={asset.id} value={asset.id}>{asset.name} · v{asset.version}</option>)}
          </select>
        </label>
        <label>Dialogue, ambience, music and SFX
          <select multiple value={selectedAudioAssets} onChange={event => setSelectedAudioAssets(Array.from(event.target.selectedOptions, option => option.value))}>
            {audioAssets.map(asset => <option key={asset.id} value={asset.id}>{asset.title} · {asset.content_type}</option>)}
          </select>
        </label>
      </div>
      <button type="button" className="primary-button" disabled={saving || !profileId || !availableProfiles.some(profile => profile.profile_id === profileId) || !shotKey.trim() || !title.trim() || Number(duration) <= 0 || Number(shotOrder) < 1} onClick={createPackage}>
        <PackagePlus size={13} /> {saving ? "Preparing package…" : "Create immutable shot package"}
      </button>
    </div>}
    {error && <p className="form-error">{error}</p>}
    {notice && <p className="form-success">{notice}</p>}
    <div className="ai-shot-package-list">
      <div className="ai-shot-list-heading"><strong>Prepared shots</strong><button type="button" className="quiet-button" onClick={() => refresh().catch(err => setError(err.message))}><RefreshCw size={12} /> Refresh</button></div>
      {packages.length === 0 && <p className="muted-note">No AI shot packages prepared for this scene run yet.</p>}
      {packages.map(item => <button key={item.id} type="button" className={`ai-shot-row ${selectedPackage?.id === item.id ? "selected" : ""}`} onClick={() => setSelectedPackage(item)}>
        <span><strong>{item.shot_order.toString().padStart(2, "0")} · {item.title}</strong><small>{item.shot_key} · revision {item.revision} · {item.duration_ms} ms</small></span>
        <span className="production-status">{item.manifest_json.readiness?.ready_for_generation ? "ready" : "needs inputs"}</span>
      </button>)}
    </div>
    {selectedPackage && <>
      <div className="ai-shot-package-summary">
        <div><strong>{selectedPackage.title}</strong><small>SHA-256 · {selectedPackage.manifest_sha256}</small></div>
        <button type="button" className="secondary-button" onClick={downloadManifest}><Download size={12} /> Export package JSON</button>
      </div>
      {readiness?.warnings?.length ? <div className="ai-shot-warnings"><strong><AlertTriangle size={13} /> Inputs to improve before generation</strong><ul>{readiness.warnings.map((warning, index) => <li key={index}>{warning}</li>)}</ul></div> : <p className="form-success">All currently tracked production inputs are present.</p>}

      {editable && <button type="button" className="primary-button ai-shot-queue-button" disabled={saving} onClick={queueSelectedPackage}>
        <Film size={13} /> {saving ? "Queueing…" : "Send shot to AI generation queue"}
      </button>}
      <div className="ai-shot-jobs">
        <div className="ai-shot-list-heading"><strong>Generation attempts</strong><button type="button" className="quiet-button" onClick={() => refresh().catch(err => setError(err.message))}><RefreshCw size={12} /> Refresh</button></div>
        {jobs.filter(job => job.package_id === selectedPackage.id).length === 0 && <p className="muted-note">This shot has not been submitted to the AI server yet.</p>}
        {jobs.filter(job => job.package_id === selectedPackage.id).map(job => <div className="ai-shot-job-card" key={job.id}>
          <div className="ai-shot-job-heading"><strong>Attempt {job.attempt}</strong><span className={`production-status status-${job.status}`}>{job.status.replace(/_/g, " ")}</span></div>
          <div className="ai-shot-job-progress"><span style={{ width: `${job.progress}%` }} /></div>
          <small>{job.progress}%{job.provider_name ? ` · ${job.provider_name}` : ""}{job.model_name ? ` / ${job.model_name}` : ""}</small>
          {job.error_message && <p className="form-error">{job.error_message}</p>}
          {job.output && <>
            <video className="ai-shot-generated-video" controls preload="metadata" src={`${root}/ai-production/jobs/${job.id}/output`} />
            <small>{job.output.filename} · {job.output.width}×{job.output.height} · {Math.round(job.output.duration_ms / 1000)}s · {(job.output.size_bytes / (1024 * 1024)).toFixed(1)} MiB</small>
            {job.status === "review" && editable && <div className="ai-shot-review-actions">
              <button type="button" className="primary-button" disabled={saving} onClick={() => reviewJob(job, "approved")}>Approve footage</button>
              <button type="button" className="secondary-button" disabled={saving} onClick={() => reviewJob(job, "rejected")}>Reject</button>
            </div>}
            {job.status === "approved" && <p className="form-success">Approved footage is now available as a character continuity reference.</p>}
          </>}
        </div>)}
      </div>
      <details className="ai-shot-manifest-preview"><summary><Film size={13} /> Inspect complete shot manifest</summary><pre>{JSON.stringify(selectedPackage.manifest_json, null, 2)}</pre></details>
    </>}
  </section>;
}
