import { useEffect, useMemo, useState, type MouseEvent } from "react";
import { GLTFLoader } from "three/examples/jsm/loaders/GLTFLoader.js";
import type { SceneProductionAsset } from "./productionScene";
import { detectHumanoidRigProfile } from "./humanoidRigProfiles";
import { discoverLocomotionClips } from "./locomotionClipLibrary";
import {
  resolveLocomotionAt,
  type LocomotionGait,
  type LocomotionPlan,
  type LocomotionProfile,
} from "./locomotion";

type Props = {
  initialPlan: Record<string, unknown>;
  canEdit: boolean;
  onSave: (plan: LocomotionPlan) => Promise<void>;
  castMembers: Array<{ id: string; character_id?: string; character_name_snapshot: string }>;
  productionAssets: SceneProductionAsset[];
};

const makeId = (prefix: string) => `${prefix}-${Date.now().toString(36)}-${Math.random().toString(36).slice(2, 7)}`;
const defaultPlan = (): LocomotionPlan => ({
  schema: "storyforge.locomotion-plan",
  version: 1,
  path: {
    id: makeId("path"),
    name: "Movement path",
    coordinateSpace: "environment-local-meters",
    points: [{ x: 0, z: 0 }, { x: 8, z: 0 }],
  },
  initialProfileId: "walk",
  profiles: [
    { id: "walk", name: "Walk", gait: "walk", animationClipId: null, travelSpeedMps: 1.4, playbackRate: 1, strideScale: 1, style: "relaxed" },
    { id: "run", name: "Run", gait: "run", animationClipId: null, travelSpeedMps: 4.8, playbackRate: 1.2, strideScale: 1.1, style: "urgent" },
  ],
  events: [],
});

function parsePlan(value: Record<string, unknown>): LocomotionPlan | null {
  try {
    if (value.schema !== "storyforge.locomotion-plan" || value.version !== 1) return null;
    const plan = value as unknown as LocomotionPlan;
    if (!Array.isArray(plan.profiles) || !Array.isArray(plan.events) || !Array.isArray(plan.path?.points)) return null;
    return plan;
  } catch {
    return null;
  }
}

export default function LocomotionEditor({ initialPlan, canEdit, onSave, castMembers, productionAssets }: Props) {
  const [plan, setPlan] = useState<LocomotionPlan>(() => parsePlan(initialPlan) || defaultPlan());
  const [selectedProfileId, setSelectedProfileId] = useState(plan.initialProfileId);
  const [drawMode, setDrawMode] = useState(false);
  const [eventTime, setEventTime] = useState("5000");
  const [transitionMs, setTransitionMs] = useState("1000");
  const [eventProfileId, setEventProfileId] = useState(plan.profiles[1]?.id || plan.initialProfileId);
  const [saving, setSaving] = useState(false);
  const [message, setMessage] = useState("");
  const [error, setError] = useState("");
  const [clipOptions, setClipOptions] = useState<Array<{ memberId: string; memberName: string; clips: Array<{ id: string; name: string }> }>>([]);
  const [clipsLoading, setClipsLoading] = useState(false);

  useEffect(() => {
    const next = parsePlan(initialPlan);
    if (next) {
      setPlan(next);
      setSelectedProfileId(next.initialProfileId);
      setEventProfileId(next.profiles[1]?.id || next.initialProfileId);
    }
  }, [initialPlan]);

  useEffect(() => {
    let alive = true;
    const assets = productionAssets.filter(asset => asset.target_type === "character" &&
      castMembers.some(member => member.character_id && member.character_id === asset.target_id));
    if (!assets.length) { setClipOptions([]); return; }
    setClipsLoading(true);
    const loader = new GLTFLoader();
    Promise.all(assets.map(async asset => {
      const member = castMembers.find(item => item.character_id === asset.target_id);
      if (!member) return null;
      try {
        const gltf = await loader.loadAsync(asset.download_url || asset.render_url);
        const detection = detectHumanoidRigProfile(gltf.scene);
        const discovered = discoverLocomotionClips(asset.asset_id, gltf.animations, detection.profile);
        return { memberId: member.id, memberName: member.character_name_snapshot || "Character",
          clips: discovered.clips.map(clip => ({ id: clip.id, name: clip.sourceClipName })) };
      } catch { return { memberId: member.id, memberName: member.character_name_snapshot || "Character", clips: [] }; }
    })).then(results => {
      if (alive) setClipOptions(results.filter((item): item is NonNullable<typeof item> => item !== null));
    }).finally(() => { if (alive) setClipsLoading(false); });
    return () => { alive = false; };
  }, [castMembers, productionAssets]);

  const selectedProfile = plan.profiles.find(profile => profile.id === selectedProfileId) || plan.profiles[0];
  const preview = useMemo(() => {
    try { return resolveLocomotionAt(plan, Math.max(0, Number(eventTime) || 0)); }
    catch { return null; }
  }, [plan, eventTime]);

  const updateProfile = (patch: Partial<LocomotionProfile>) => {
    if (!selectedProfile) return;
    setPlan(current => ({
      ...current,
      profiles: current.profiles.map(profile => profile.id === selectedProfile.id ? { ...profile, ...patch } : profile),
    }));
  };

  const addProfile = () => {
    const id = makeId("profile");
    const profile: LocomotionProfile = {
      id, name: "New gait", gait: "jog", animationClipId: null,
      travelSpeedMps: 2.8, playbackRate: 1, strideScale: 1, style: "",
    };
    setPlan(current => ({ ...current, profiles: [...current.profiles, profile] }));
    setSelectedProfileId(id);
    setEventProfileId(id);
  };

  const addEvent = () => {
    const timeMs = Number(eventTime), transition = Number(transitionMs);
    if (!Number.isInteger(timeMs) || timeMs < 0 || !Number.isInteger(transition) || transition < 0) {
      setError("Enter non-negative whole milliseconds for the timeline event.");
      return;
    }
    const event = { id: makeId("event"), timeMs, profileId: eventProfileId, transitionMs: transition };
    setPlan(current => ({ ...current, events: [...current.events, event].sort((a, b) => a.timeMs - b.timeMs) }));
    setError("");
  };

  const addPathPoint = (event: MouseEvent<SVGSVGElement>) => {
    if (!drawMode) return;
    const rect = event.currentTarget.getBoundingClientRect();
    const x = Math.max(0, Math.min(100, (event.clientX - rect.left) / rect.width * 100));
    const z = Math.max(0, Math.min(70, (event.clientY - rect.top) / rect.height * 70));
    setPlan(current => ({ ...current, path: { ...current.path, points: [...current.path.points, { x, z }] } }));
  };

  const save = async () => {
    setSaving(true); setError(""); setMessage("");
    try {
      await onSave(plan);
      setMessage("Locomotion plan saved to this scene run.");
    } catch (reason) {
      setError(reason instanceof Error ? reason.message : "Could not save locomotion plan.");
    } finally {
      setSaving(false);
    }
  };

  const path = plan.path.points;
  const pathString = path.map(point => `${point.x * 10},${point.z * 10}`).join(" ");
  return <section className="production-panel locomotion-editor">
    <style>{`.locomotion-editor{display:grid;gap:14px}.locomotion-editor-grid{display:grid;grid-template-columns:minmax(0,1.3fr) minmax(250px,1fr);gap:14px}.locomotion-path-canvas{width:100%;display:block;border:1px solid var(--border,#555);border-radius:9px;background:var(--surface-2,#17191d);touch-action:manipulation}.locomotion-path-canvas.draw{cursor:crosshair}.locomotion-editor-fields{display:grid;grid-template-columns:repeat(2,minmax(0,1fr));gap:9px}.locomotion-editor-fields label{display:grid;gap:4px;font-size:12px}.locomotion-editor-fields input,.locomotion-editor-fields select{min-width:0;width:100%;padding:7px;border:1px solid var(--border,#555);border-radius:6px;background:transparent;color:inherit}.locomotion-editor-actions{display:flex;gap:7px;flex-wrap:wrap;align-items:center}.locomotion-event-row{display:flex;justify-content:space-between;gap:8px;align-items:center;padding:8px 0;border-bottom:1px solid var(--border,#555)}.locomotion-muted{color:var(--muted,#888);font-size:12px}.locomotion-clip-assignments{display:grid;gap:7px;margin-top:12px}.locomotion-clip-row{display:grid;grid-template-columns:minmax(90px,1fr) minmax(0,2fr);gap:8px;align-items:center;font-size:12px}.locomotion-clip-row select{min-width:0;padding:7px;border:1px solid var(--border,#555);border-radius:6px;background:transparent;color:inherit}.locomotion-editor button{cursor:pointer}.locomotion-editor button:disabled{opacity:.5;cursor:not-allowed}@media(max-width:720px){.locomotion-editor-grid{grid-template-columns:1fr}} `}</style>
    <div className="casting-panel-heading">
      <div><div className="section-kicker">PROCEDURAL LOCOMOTION</div><h3>Character movement path and gait</h3></div>
      <span className="locomotion-muted">{plan.path.points.length} path points · {plan.events.length} timeline changes</span>
    </div>
    <p className="muted-note">Draw the character's ground path, define reusable gait profiles, then schedule profile changes. Recorded face and upper-body acting remains untouched.</p>
    <div className="locomotion-editor-grid">
      <div>
        <div className="locomotion-editor-actions">
          <button type="button" className={drawMode ? "primary-button" : "secondary-button"} disabled={!canEdit} onClick={() => setDrawMode(value => !value)}>{drawMode ? "Finish path" : "Add path points"}</button>
          <button type="button" className="quiet-button" disabled={!canEdit || path.length <= 2} onClick={() => setPlan(current => ({ ...current, path: { ...current.path, points: current.path.points.slice(0, -1) } }))}>Undo point</button>
          <span className="locomotion-muted">Click the map to add points in order.</span>
        </div>
        <svg viewBox="0 0 1000 700" role="img" aria-label="Locomotion ground path editor" className={drawMode ? "locomotion-path-canvas draw" : "locomotion-path-canvas"} onClick={addPathPoint}>
          <defs><pattern id="locomotion-grid" width="50" height="50" patternUnits="userSpaceOnUse"><path d="M50 0H0V50" fill="none" stroke="currentColor" opacity=".14"/></pattern></defs>
          <rect width="1000" height="700" fill="url(#locomotion-grid)"/>
          {path.length > 1 && <polyline points={pathString} fill="none" stroke="var(--accent,#8daeff)" strokeWidth="7" strokeLinecap="round" strokeLinejoin="round"/>}
          {path.map((point, index) => <g key={index}><circle cx={point.x * 10} cy={point.z * 10} r="12" fill="var(--surface-3,#454b55)" stroke="var(--accent,#8daeff)" strokeWidth="4"/><text x={point.x * 10} y={point.z * 10 - 18} textAnchor="middle" fill="currentColor" fontSize="18">{index + 1}</text></g>)}
        </svg>
        <div className="locomotion-muted">Coordinates are relative to the scene environment. Path length is approximately {path.length > 1 ? path.slice(1).reduce((sum, point, index) => sum + Math.hypot(point.x - path[index].x, point.z - path[index].z), 0).toFixed(1) : "0.0"} layout units.</div>
      </div>
      <div>
        <div className="locomotion-editor-actions"><strong>Locomotion profiles</strong><button type="button" className="secondary-button" disabled={!canEdit || plan.profiles.length >= 100} onClick={addProfile}>+ Add profile</button></div>
        <div className="locomotion-editor-fields">
          <label>Profile<select value={selectedProfile?.id || ""} onChange={event => setSelectedProfileId(event.target.value)}>{plan.profiles.map(profile => <option key={profile.id} value={profile.id}>{profile.name}</option>)}</select></label>
          <label>Name<input value={selectedProfile?.name || ""} disabled={!canEdit} onChange={event => updateProfile({ name: event.target.value })}/></label>
          <label>Gait<select value={selectedProfile?.gait || "walk"} disabled={!canEdit} onChange={event => { const gait = event.target.value as LocomotionGait; updateProfile({ gait, travelSpeedMps: gait === "idle" ? 0 : selectedProfile?.travelSpeedMps || 1.4 }); }}>{["idle","walk","jog","run","custom"].map(gait => <option key={gait}>{gait}</option>)}</select></label>
          <label>Travel speed (m/s)<input type="number" min="0" max="20" step="0.1" value={selectedProfile?.travelSpeedMps ?? 0} disabled={!canEdit} onChange={event => updateProfile({ travelSpeedMps: Number(event.target.value) })}/></label>
          <label>Playback rate<input type="number" min="0.1" max="3" step="0.05" value={selectedProfile?.playbackRate ?? 1} disabled={!canEdit} onChange={event => updateProfile({ playbackRate: Number(event.target.value) })}/></label>
          <label>Stride scale<input type="number" min="0.25" max="3" step="0.05" value={selectedProfile?.strideScale ?? 1} disabled={!canEdit} onChange={event => updateProfile({ strideScale: Number(event.target.value) })}/></label>
          <label>Style<input value={selectedProfile?.style || ""} disabled={!canEdit} onChange={event => updateProfile({ style: event.target.value })}/></label>
        </div>
        <div className="locomotion-clip-assignments">
          <strong>Animation clips by character</strong>
          <p className="locomotion-muted">Choose the matching imported lower-body animation for this profile. Each character keeps its own asset-specific clip ID.</p>
          {clipsLoading && <p className="locomotion-muted">Discovering clips in character assets…</p>}
          {!clipsLoading && clipOptions.length === 0 && <p className="locomotion-muted">No character animation assets are available for this cast.</p>}
          {clipOptions.map(option => <label key={option.memberId} className="locomotion-clip-row">{option.memberName}
            <select disabled={!canEdit || option.clips.length === 0} value={selectedProfile?.animationClipIdsByMember?.[option.memberId] ?? ""}
              onChange={event => updateProfile({ animationClipIdsByMember: { ...(selectedProfile?.animationClipIdsByMember || {}), [option.memberId]: event.target.value || null } })}>
              <option value="">No clip assigned</option>
              {option.clips.map(clip => <option key={clip.id} value={clip.id}>{clip.name}</option>)}
            </select>
            {option.clips.length === 0 && <small className="locomotion-muted">No lower-body clips found</small>}
          </label>)}
        </div>
        <div className="locomotion-editor-actions" style={{marginTop:10}}>
          <label className="locomotion-muted">Initial gait <select disabled={!canEdit} value={plan.initialProfileId} onChange={event => setPlan(current => ({...current,initialProfileId:event.target.value}))}>{plan.profiles.map(profile => <option key={profile.id} value={profile.id}>{profile.name}</option>)}</select></label>
        </div>
      </div>
    </div>
    <section>
      <strong>Timeline profile changes</strong>
      <div className="locomotion-editor-fields" style={{marginTop:8}}>
        <label>At time (ms)<input type="number" min="0" step="100" value={eventTime} disabled={!canEdit} onChange={event => setEventTime(event.target.value)}/></label>
        <label>Switch to<select value={eventProfileId} disabled={!canEdit} onChange={event => setEventProfileId(event.target.value)}>{plan.profiles.map(profile => <option key={profile.id} value={profile.id}>{profile.name}</option>)}</select></label>
        <label>Blend duration (ms)<input type="number" min="0" step="100" value={transitionMs} disabled={!canEdit} onChange={event => setTransitionMs(event.target.value)}/></label>
      </div>
      <div className="locomotion-editor-actions" style={{marginTop:8}}><button type="button" className="secondary-button" disabled={!canEdit} onClick={addEvent}>+ Add timeline change</button>{preview && <span className="locomotion-muted">At {eventTime} ms: {preview.from.name} → {preview.to.name}, {preview.travelSpeedMps.toFixed(2)} m/s</span>}</div>
      {plan.events.length ? plan.events.map(event => <div className="locomotion-event-row" key={event.id}><span><strong>{event.timeMs} ms</strong> · {plan.profiles.find(profile => profile.id === event.profileId)?.name || event.profileId}<small className="locomotion-muted"> · {event.transitionMs} ms blend</small></span><button type="button" className="quiet-button" disabled={!canEdit} onClick={() => setPlan(current => ({...current,events:current.events.filter(item => item.id !== event.id)}))}>Remove</button></div>) : <p className="locomotion-muted">No gait changes scheduled. The initial profile stays active throughout the scene.</p>}
    </section>
    {error && <div className="casting-alert error">{error}</div>}
    {message && <div className="casting-alert success">{message}</div>}
    <div className="locomotion-editor-actions"><button type="button" className="primary-button" disabled={!canEdit || saving} onClick={save}>{saving ? "Saving…" : "Save locomotion plan"}</button>{!canEdit && <span className="locomotion-muted">Plans can only be edited before the scene run starts.</span>}</div>
  </section>;
}
