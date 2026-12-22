import { FormEvent, useEffect, useRef, useState } from "react";
import { Camera, Check, ChevronDown, ChevronUp, Clapperboard, Download, Film, Lock, Pause, Play, Plus, Radio, Save, Square, UserRound, Video } from "lucide-react";
import ThreeSceneViewport from "./ThreeSceneViewport";
import type { SceneProductionAsset } from "./productionScene";
import AudioTimeline from "./AudioTimeline";
import ProductionVideoExport from "./ProductionVideoExport";
import FinalCutRenderer from "./FinalCutRenderer";
import FinalCutTimeline from "./FinalCutTimeline";
import SubtitleTimeline from "./SubtitleTimeline";
import TitleCardTimeline from "./TitleCardTimeline";
import MotionCaptureSetup from "./MotionCaptureSetup";
import CombinedPerformanceCapture from "./CombinedPerformanceCapture";
import LocomotionEditor from "./LocomotionEditor";
import FaceCapturePanel from "./FaceCapturePanel";
import BodyMotionTestPanel from "./BodyMotionTestPanel";
import PerformanceComposer from "./PerformanceComposer";
import SceneTakePerformanceReview from "./SceneTakePerformanceReview";
import AIShotPackagePanel from "./AIShotPackagePanel";
import type { CameraKeyframe, CameraPoseSnapshot } from "./cameraTrack";
import CameraTrackEditor from "./CameraTrackEditor";

type SceneOption = { id: string; title: string };
type Member = { id: string; user_id: string | null; display_name: string | null; email: string | null; role: string; status: string };
type ControllerType = "user" | "ai_agent" | "script_engine" | "system";
type ControlMode = "direct" | "command" | "assisted" | "autonomous" | "scripted";
type CastMember = {
  id: string; character_name_snapshot: string; role_label_snapshot: string;
  character_id?: string;
  controller_type: ControllerType; controller_user_id: string | null; control_mode: ControlMode;
  authority_epoch: number; instance_status: string;
};
type PeopleMarker = { reusable_extra_id?: string; id: string; type: "person" | "crowd" | "group"; label: string; x: number; y: number; count: number; activity: string; behavior: string; movement: string };
type ProjectExtra = { id: string; name: string; description: string; visual_description: string; behavior_notes: string };
type SceneRun = {
  id: string; scene_id: string; scene_title: string; location_id: string | null; status: "prepared" | "running" | "paused" | "completed" | "aborted";
  authority_epoch: number; cast_members: CastMember[]; people_markers: PeopleMarker[]; environment_layout_snapshot: { elements?: Array<{ id: string; name: string; x: number; y: number; width: number; height: number; rotation: number }> }; locomotion_plan_snapshot: Record<string, unknown>; created_at: string; started_at: string | null; ended_at: string | null;
};
type TakeEvent = { id: string; sequence_number: number; timestamp_ms: number; event_type: string; cast_member_instance_id: string | null; authority_epoch: number | null; payload: Record<string, unknown> };
type PerformanceAnnotation = { id: string; timestamp_ms: number; category: string; content: string; status: "open" | "resolved"; author_display_name: string };
type ReplayData = { duration_ms: number; events: TakeEvent[]; annotations: PerformanceAnnotation[]; playback_capabilities: Record<string, unknown> };
type Take = {
  id: string; scene_run_id: string; cast_member_instance_id: string | null; take_number: number;
  title: string; status: "recording" | "finalized" | "selected" | "discarded";
  duration_ms: number | null; camera_snapshot: Record<string, unknown>; state_snapshot: Record<string, unknown>;
  events: TakeEvent[];
};
type EditItem = { id: string; take_id: string | null; ai_production_job_id?: string | null; production_video_asset_id?: string | null; scene_rendered_asset_id?: string | null; scene_id: string | null; item_order: number; in_ms: number; out_ms: number; transition: string; title_overlay: string; effects: Record<string, unknown>; audio_cue: string };
type RenderedVideoSource = { id: string; source_type: "ai_generated_video" | "production_video_asset" | "scene_rendered_master"; package_id?: string; shot_key?: string; title: string; filename: string; duration_ms: number | null; width: number | null; height: number | null; provider_name: string | null; model_name: string | null; download_url: string; preview_url: string };
type EditItemDraft = { in_ms: string; out_ms: string; transition: "cut" | "fade" | "dissolve" | "wipeleft" | "wiperight" | "slideleft" | "slideright" | "smoothleft" | "smoothright" | "circleopen" | "circleclose" | "fadeblack" | "fadewhite" | "pixelize"; title_overlay: string; effects: string; audio_cue: string };
type EditSequence = { id: string; name: string; sequence_type: "production" | "final_cut"; status: string; revision_number: number; items: EditItem[] };
type Lease = { id: string; lease_token: string; expires_at: string; authority_epoch: number };
type Props = { projectId: string; phase: string; scenes: SceneOption[]; members: Member[]; currentUserId: string | null; canManage: boolean; onPhaseChanged: () => Promise<void>; mode?: "studio" | "post" };

async function api<T>(path: string, init?: RequestInit): Promise<T> {
  const response = await fetch(path, { ...init, headers: { "Content-Type": "application/json", ...(init?.headers || {}) } });
  if (!response.ok) {
    const body = await response.json().catch(() => null);
    throw new Error(body?.detail || `Request failed (${response.status})`);
  }
  return response.json() as Promise<T>;
}

const root = (projectId: string) => `/api/projects/${projectId}`;
const controllerLabels: Record<ControllerType, string> = { user: "Human", ai_agent: "AI agent", script_engine: "Script engine", system: "System" };
const modeLabels: Record<ControlMode, string> = { direct: "Direct", command: "Command", assisted: "Assisted", autonomous: "Autonomous", scripted: "Scripted" };
type CameraPreset = "wide" | "close" | "overhead" | "reverse";

export default function ProductionStudio({ projectId, phase, scenes, members, currentUserId, canManage, onPhaseChanged, mode = "studio" }: Props) {
  const [runs, setRuns] = useState<SceneRun[]>([]);
  const [productionAssets, setProductionAssets] = useState<SceneProductionAsset[]>([]);
  const [takes, setTakes] = useState<Take[]>([]);
  const [sequences, setSequences] = useState<EditSequence[]>([]);
  const [renderedVideoSources, setRenderedVideoSources] = useState<RenderedVideoSource[]>([]);
  const [selectedRunId, setSelectedRunId] = useState("");
  const [studioTab, setStudioTab] = useState<"Set" | "Performance" | "AI generation" | "Edit">(mode === "post" ? "Edit" : "Set");
  const [performanceCharacterId, setPerformanceCharacterId] = useState("");
  const [performanceRefresh, setPerformanceRefresh] = useState(0);
  const [selectedTakeId, setSelectedTakeId] = useState("");
  const [selectedSequenceId, setSelectedSequenceId] = useState("");
  const [sceneId, setSceneId] = useState("");
  const [sequenceName, setSequenceName] = useState("Assembly 01");
  const [sequenceType, setSequenceType] = useState<"production" | "final_cut">("production");
  const [takeTitle, setTakeTitle] = useState("Take");
  const [eventType, setEventType] = useState<"transform" | "gesture" | "expression" | "voice_marker" | "camera" | "cue">("cue");
  const [eventTimestamp, setEventTimestamp] = useState("0");
  const [eventPayload, setEventPayload] = useState('{"note":"Blocking marker"}');
  const [eventInstanceId, setEventInstanceId] = useState("");
  const [durationInput, setDurationInput] = useState("30000");
  const [cameraPreset, setCameraPreset] = useState<CameraPreset>("wide");
  const cameraSnapshotRef = useRef<CameraPoseSnapshot | null>(null);
  const cameraSnapshotReadyRef = useRef(false);
  const cameraClockAnchorRef = useRef<{ runId: string; sourceTimestampMs: number; sceneTimestampMs: number } | null>(null);
  const [cameraSnapshotReady, setCameraSnapshotReady] = useState(false);
  const [cameraTrackOverride, setCameraTrackOverride] = useState<{ takeId: string; keyframes: CameraKeyframe[] } | null>(null);
  const [replayData, setReplayData] = useState<ReplayData | null>(null);
  const [playheadMs, setPlayheadMs] = useState(0);
  const [isPlaying, setIsPlaying] = useState(false);
  const [replayEventFilter, setReplayEventFilter] = useState("all");
  const [annotationDraft, setAnnotationDraft] = useState("");
  const [controllerDrafts, setControllerDrafts] = useState<Record<string, { controller_type: ControllerType; controller_user_id: string; control_mode: ControlMode }>>({});
  const [leases, setLeases] = useState<Record<string, Lease>>({});
  const [itemDrafts, setItemDrafts] = useState<Record<string, EditItemDraft>>({});
  const [exportManifest, setExportManifest] = useState<Record<string, any> | null>(null);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const [notice, setNotice] = useState("");
  const [markerDrafts, setMarkerDrafts] = useState<Record<string, PeopleMarker[]>>({});
  const markerDragRef = useRef<string | null>(null);
  const [extras, setExtras] = useState<ProjectExtra[]>([]);

  async function refresh() {
    const [runRows, takeRows, sequenceRows, aiVideoRows] = await Promise.all([
      api<SceneRun[]>(`${root(projectId)}/scene-runs`),
      api<Take[]>(`${root(projectId)}/takes`),
      api<EditSequence[]>(`${root(projectId)}/edit-sequences`),
      api<RenderedVideoSource[]>(`${root(projectId)}/ai-production/editorial-sources`),
    ]);
    setRuns(runRows);
    try { setExtras(await api<ProjectExtra[]>(`${root(projectId)}/extras`)); } catch { setExtras([]); }
    setTakes(takeRows); setSequences(sequenceRows); setRenderedVideoSources(aiVideoRows);
    if (!selectedRunId && runRows.length) setSelectedRunId(runRows[0].id);
    if (!selectedTakeId && takeRows.length) setSelectedTakeId(takeRows[0].id);
    if (!selectedSequenceId && sequenceRows.length) setSelectedSequenceId(sequenceRows[0].id);
  }

  useEffect(() => {
    let alive = true;
    api<any[]>(root(projectId) + "/production-assets/bindings")
      .then(rows => {
        if (!alive) return;
        setProductionAssets(rows.map(row => ({
          asset_id: row.asset.id,
          target_type: row.target_type,
          target_id: row.target_id,
          version: row.asset.version,
          sha256: row.asset.sha256,
          file_format: row.asset.file_format,
          render_url: row.asset.download_url,
          download_url: row.asset.download_url,
          transform: row.transform_json || { position: [0, 0, 0], rotation: [0, 0, 0], scale: [1, 1, 1] },
        })));
      })
      .catch(() => { if (alive) setProductionAssets([]); });
    return () => { alive = false; };
  }, [projectId]);

  useEffect(() => {
    let alive = true;
    Promise.all([
      api<SceneRun[]>(`${root(projectId)}/scene-runs`),
      api<Take[]>(`${root(projectId)}/takes`),
      api<EditSequence[]>(`${root(projectId)}/edit-sequences`),
      api<RenderedVideoSource[]>(`${root(projectId)}/ai-production/editorial-sources`),
    ]).then(([runRows, takeRows, sequenceRows, aiVideoRows]) => {
      if (!alive) return;
      setRuns(runRows); setTakes(takeRows); setSequences(sequenceRows); setRenderedVideoSources(aiVideoRows);
      if (runRows.length) setSelectedRunId(runRows[0].id);
      if (takeRows.length) setSelectedTakeId(takeRows[0].id);
      if (sequenceRows.length) setSelectedSequenceId(sequenceRows[0].id);
    }).catch(err => { if (alive) setError(err instanceof Error ? err.message : "Could not load production studio."); });
    return () => { alive = false; };
  }, [projectId]);

  const selectedRun = runs.find(item => item.id === selectedRunId) || null;
  const performanceCharacter = selectedRun?.cast_members.find(member => member.id === performanceCharacterId) || selectedRun?.cast_members[0] || null;
  useEffect(() => { setPerformanceCharacterId(current => selectedRun?.cast_members.some(member => member.id === current) ? current : selectedRun?.cast_members[0]?.id || ""); }, [selectedRunId, selectedRun?.cast_members]);
  const selectedTake = takes.find(item => item.id === selectedTakeId) || null;
  const takeRun = selectedTake ? runs.find(item => item.id === selectedTake.scene_run_id) || null : null;
  const replayEventTypes = [...new Set(replayData?.events.map(event => event.event_type) ?? [])].sort();
  const visibleReplayEvents = (replayData?.events ?? [])
    .filter(event => replayEventFilter === "all" || event.event_type === replayEventFilter)
    .slice()
    .sort((a, b) => a.timestamp_ms - b.timestamp_ms || a.sequence_number - b.sequence_number);
  const currentReplayEvent = visibleReplayEvents.reduce<TakeEvent | null>((current, event) =>
    event.timestamp_ms <= playheadMs && (!current || event.timestamp_ms > current.timestamp_ms ||
      (event.timestamp_ms === current.timestamp_ms && event.sequence_number > current.sequence_number)) ? event : current, null) || null;
  const replayEventCharacter = currentReplayEvent?.cast_member_instance_id
    ? takeRun?.cast_members.find(member => member.id === currentReplayEvent.cast_member_instance_id)?.character_name_snapshot || "Unknown character"
    : "Scene-level event";
  const selectedSequence = sequences.find(item => item.id === selectedSequenceId) || null;
  const writable = canManage && phase === "production";

  useEffect(() => {
    const sceneTakes = takes.filter(take => take.scene_run_id === selectedRunId);
    if (selectedTake?.scene_run_id === selectedRunId) return;
    setSelectedTakeId(sceneTakes[0]?.id || "");
  }, [selectedRunId, takes, selectedTake?.scene_run_id]);

  useEffect(() => {
    let alive = true;
    setIsPlaying(false); setPlayheadMs(0); setReplayData(null); setReplayEventFilter("all");
    if (!selectedTake || !["finalized", "selected"].includes(selectedTake.status)) return;
    api<ReplayData>(`${root(projectId)}/takes/${selectedTake.id}/replay`)
      .then(data => { if (alive) setReplayData(data); })
      .catch(err => { if (alive) setError(err instanceof Error ? err.message : "Could not load take replay."); });
    return () => { alive = false; };
  }, [projectId, selectedTake?.id, selectedTake?.status]);

  useEffect(() => {
    if (!isPlaying || !replayData) return;
    let frame = 0;
    let previous = 0;
    let currentTime = playheadMs;
    const tick = (now: number) => {
      if (!previous) previous = now;
      const delta = now - previous;
      previous = now;
      currentTime = Math.min(replayData.duration_ms, currentTime + delta);
      setPlayheadMs(currentTime);
      if (currentTime >= replayData.duration_ms) {
        setIsPlaying(false);
        return;
      }
      frame = requestAnimationFrame(tick);
    };
    frame = requestAnimationFrame(tick);
    return () => cancelAnimationFrame(frame);
  }, [isPlaying, replayData]);


  useEffect(() => {
    if (selectedTake) {
      const latest = Math.max(0, ...selectedTake.events.map(item => item.timestamp_ms));
      setEventTimestamp(String(latest + 250));
      setEventInstanceId("");
    }
  }, [selectedTake?.id]);

  useEffect(() => {
    if (!selectedSequence) return;
    setItemDrafts(Object.fromEntries(selectedSequence.items.map(item => [item.id, {
      in_ms: String(item.in_ms), out_ms: String(item.out_ms),
      transition: item.transition as EditItemDraft["transition"],
      title_overlay: item.title_overlay, effects: JSON.stringify(item.effects), audio_cue: item.audio_cue,
    }])));
  }, [selectedSequence?.id, selectedSequence?.revision_number]);

  async function perform(action: () => Promise<void>, success: string) {
    setBusy(true); setError(""); setNotice("");
    try { await action(); setNotice(success); }
    catch (err) { setError(err instanceof Error ? err.message : "The production action failed."); }
    finally { setBusy(false); }
  }

  async function activateProduction() {
    await perform(async () => {
      await api(`${root(projectId)}/production/activate`, { method: "POST", body: JSON.stringify({ reason: "Storyboard and cast approved for production." }) });
      await onPhaseChanged();
      await refresh();
    }, "Project entered production.");
  }


  const activeMarkers = selectedRun ? (markerDrafts[selectedRun.id] ?? selectedRun.people_markers ?? []) : [];
  function addPeopleMarker(type: PeopleMarker["type"]) {
    if (!selectedRun) return;
    const marker: PeopleMarker = { id: "marker-" + Date.now() + "-" + Math.random().toString(36).slice(2, 7), type,
      label: type === "person" ? "Background person" : type === "crowd" ? "Crowd" : "Activity group",
      x: 50, y: 50, count: type === "person" ? 1 : type === "crowd" ? 20 : 5,
      activity: type === "person" ? "Walking / waiting" : type === "crowd" ? "Moving through the area" : "Talking and interacting",
      behavior: "", movement: "Natural, unsynchronised movement" };
    setMarkerDrafts(current => ({ ...current, [selectedRun.id]: [...(current[selectedRun.id] ?? selectedRun.people_markers ?? []), marker] }));
  }
  function updatePeopleMarker(id: string, patch: Partial<PeopleMarker>) {
    if (!selectedRun) return;
    setMarkerDrafts(current => ({ ...current, [selectedRun.id]: activeMarkers.map(item => item.id === id ? { ...item, ...patch } : item) }));
  }
  async function savePeopleMarkers() {
    if (!selectedRun) return;
    await perform(async () => {
      const updated = await api<SceneRun>(root(projectId) + "/scene-runs/" + selectedRun.id + "/people-markers", {
        method: "PATCH", body: JSON.stringify({ people_markers: activeMarkers }),
      });
      setRuns(current => current.map(item => item.id === updated.id ? updated : item));
      setMarkerDrafts(current => { const next = { ...current }; delete next[selectedRun.id]; return next; });
    }, "Scene people and crowd setup saved.");
  }

  async function createRun(event: FormEvent) {
    event.preventDefault();
    if (!sceneId) return;
    await perform(async () => {
      const created = await api<SceneRun>(`${root(projectId)}/scene-runs`, { method: "POST", body: JSON.stringify({ scene_id: sceneId }) });
      await refresh(); setSelectedRunId(created.id);
    }, "Scene run prepared from the current storyboard and cast.");
  }

  async function transitionRun(status: "running" | "paused" | "completed" | "aborted") {
    if (!selectedRun) return;
    await perform(async () => {
      await api(`${root(projectId)}/scene-runs/${selectedRun.id}`, { method: "PATCH", body: JSON.stringify({ status }) });
      await refresh();
    }, `Scene run ${status}.`);
  }

  async function updateController(instance: CastMember) {
    const draft = controllerDrafts[instance.id] || {
      controller_type: instance.controller_type, controller_user_id: instance.controller_user_id || currentUserId || "",
      control_mode: instance.control_mode,
    };
    await perform(async () => {
      await api(`${root(projectId)}/scene-runs/${selectedRun!.id}/cast-members/${instance.id}/controller`, {
        method: "POST", body: JSON.stringify({
          controller_type: draft.controller_type,
          controller_user_id: draft.controller_type === "user" ? draft.controller_user_id : null,
          control_mode: draft.control_mode, reason: "production_studio_assignment",
        }),
      });
      await refresh();
      setControllerDrafts(current => ({ ...current, [instance.id]: draft }));
    }, "Controller handoff recorded with a new authority epoch.");
  }

  async function acquireLease(instance: CastMember) {
    await perform(async () => {
      const lease = await api<Lease>(`${root(projectId)}/scene-runs/${selectedRun!.id}/cast-members/${instance.id}/leases`, {
        method: "POST", body: JSON.stringify({ duration_seconds: 30 }),
      });
      setLeases(current => ({ ...current, [instance.id]: lease }));
      await refresh();
    }, "Direct-control possession acquired for 30 seconds.");
  }

  async function releaseLease(instance: CastMember) {
    const lease = leases[instance.id];
    if (!lease) return;
    await perform(async () => {
      await api(`${root(projectId)}/scene-runs/${selectedRun!.id}/cast-members/${instance.id}/leases/release`, {
        method: "POST", body: JSON.stringify({ lease_token: lease.lease_token }),
      });
      setLeases(current => { const next = { ...current }; delete next[instance.id]; return next; });
      await refresh();
    }, "Possession released and prior controller restored.");
  }

  async function createTake() {
    if (!selectedRun) return;
    await perform(async () => {
      const created = await api<Take>(`${root(projectId)}/scene-runs/${selectedRun.id}/takes`, {
        method: "POST", body: JSON.stringify({
          title: takeTitle, camera_snapshot: { preset: cameraPreset },
          state_snapshot: { characters: selectedRun.cast_members.map(item => ({ instance_id: item.id, name: item.character_name_snapshot })) },
        }),
      });
      await refresh(); setSelectedTakeId(created.id);
    }, "Take recording started.");
  }

  async function appendEvent(type: "transform" | "gesture" | "expression" | "voice_marker" | "camera" | "cue", timestamp: number, payload: Record<string, unknown>, instanceId?: string) {
    if (!selectedTake || !takeRun) return;
    const instance = instanceId ? takeRun.cast_members.find(item => item.id === instanceId) : undefined;
    const next = selectedTake.events.length ? Math.max(...selectedTake.events.map(item => item.sequence_number)) + 1 : 0;
    await api<Take>(`${root(projectId)}/takes/${selectedTake.id}/events`, {
      method: "POST", body: JSON.stringify([{
        sequence_number: next, timestamp_ms: timestamp, event_type: type,
        cast_member_instance_id: instance?.id || null,
        authority_epoch: instance?.authority_epoch || null, payload,
      }]),
    });
    await refresh();
  }

  async function recordEvent(event: FormEvent) {
    event.preventDefault();
    if (!selectedTake || selectedTake.status !== "recording") return;
    await perform(async () => {
      let payload: Record<string, unknown>;
      try { payload = JSON.parse(eventPayload) as Record<string, unknown>; }
      catch { throw new Error("Event payload must be valid JSON."); }
      await appendEvent(eventType, Number(eventTimestamp), payload, eventInstanceId || undefined);
      setEventTimestamp(String(Number(eventTimestamp) + 250));
    }, "Performance event appended to the take.");
  }

  function captureCameraSnapshot(snapshot: CameraPoseSnapshot) {
    cameraSnapshotRef.current = snapshot;
    if (!cameraSnapshotReadyRef.current) {
      cameraSnapshotReadyRef.current = true;
      setCameraSnapshotReady(true);
    }
  }

  function nextSceneClockSample(run: SceneRun, latestTimestampMs: number) {
    const sourceTimestampMs = performance.now();
    let anchor = cameraClockAnchorRef.current;
    if (!anchor || anchor.runId !== run.id) {
      const startedAtMs = run.started_at ? Date.parse(run.started_at) : Number.NaN;
      const sceneTimestampMs = Number.isFinite(startedAtMs) ? Math.max(0, Date.now() - startedAtMs) : 0;
      anchor = { runId: run.id, sourceTimestampMs, sceneTimestampMs };
      cameraClockAnchorRef.current = anchor;
    }
    const mappedSceneTimestampMs = anchor.sceneTimestampMs + (sourceTimestampMs - anchor.sourceTimestampMs);
    return {
      timestamp_ms: Math.max(0, Math.round(mappedSceneTimestampMs), latestTimestampMs + 1),
      source_timestamp_ms: sourceTimestampMs,
      clock_mapping: {
        source: "browser.performance.now",
        anchor_source_timestamp_ms: anchor.sourceTimestampMs,
        anchor_scene_timestamp_ms: anchor.sceneTimestampMs,
      },
    };
  }

  async function recordCameraKeyframe() {
    const snapshot = cameraSnapshotRef.current;
    if (!selectedTake || selectedTake.status !== "recording" || !selectedRun || !snapshot) return;
    await perform(async () => {
      const latest = Math.max(-1, ...selectedTake.events.map(item => item.timestamp_ms));
      const clock = nextSceneClockSample(selectedRun, latest);
      await appendEvent("camera", clock.timestamp_ms, {
        track_version: 1, keyframe: true, ...snapshot,
        source_timestamp_ms: clock.source_timestamp_ms, clock_mapping: clock.clock_mapping,
      });
      setEventTimestamp(String(clock.timestamp_ms + 250));
    }, "Camera keyframe recorded on the SceneRun clock.");
  }

  async function changeCamera(preset: CameraPreset) {
    setCameraPreset(preset);
    if (selectedTake?.status === "recording" && selectedTake.scene_run_id === selectedRun?.id) {
      await perform(async () => {
        const latest = Math.max(-1, ...selectedTake.events.map(item => item.timestamp_ms));
        const clock = nextSceneClockSample(selectedRun!, latest);
        await appendEvent("camera", clock.timestamp_ms, {
          preset, source_timestamp_ms: clock.source_timestamp_ms, clock_mapping: clock.clock_mapping,
        });
        setEventTimestamp(String(clock.timestamp_ms + 250));
      }, "Virtual camera cut recorded.");
    }
  }

  async function finalizeTake() {
    if (!selectedTake) return;
    await perform(async () => {
      const latest = Math.max(0, ...selectedTake.events.map(item => item.timestamp_ms));
      const duration = Math.max(Number(durationInput) || 0, latest);
      await api<Take>(`${root(projectId)}/takes/${selectedTake.id}/finalize`, {
        method: "POST", body: JSON.stringify({ duration_ms: duration }),
      });
      await refresh();
    }, "Take finalized and made immutable.");
  }

  async function chooseTake(take: Take) {
    await perform(async () => {
      await api<Take>(`${root(projectId)}/takes/${take.id}/select`, { method: "POST" });
      await refresh(); setSelectedTakeId(take.id);
    }, "Take selected for editorial use.");
  }

  async function createSequence(event: FormEvent) {
    event.preventDefault();
    await perform(async () => {
      const created = await api<EditSequence>(`${root(projectId)}/edit-sequences`, {
        method: "POST", body: JSON.stringify({ name: sequenceName, sequence_type: sequenceType }),
      });
      await refresh(); setSelectedSequenceId(created.id); setSequenceType("production");
    }, "Edit sequence created.");
  }

  async function addSelectedTake() {
    if (!selectedTake || !selectedSequence || !selectedTake.duration_ms) return;
    await perform(async () => {
      const run = runs.find(item => item.id === selectedTake.scene_run_id);
      if (!run) throw new Error("The selected take's scene run is missing.");
      await api<EditSequence>(`${root(projectId)}/edit-sequences/${selectedSequence.id}/items`, {
        method: "POST", body: JSON.stringify({
          take_id: selectedTake.id, in_ms: 0, out_ms: selectedTake.duration_ms,
          transition: "cut", title_overlay: "", effects: {}, audio_cue: "",
        }),
      });
      await refresh();
    }, "Selected take added to the edit timeline.");
  }

  async function addRenderedVideoSource(source: RenderedVideoSource) {
    if (!selectedSequence || !source.duration_ms) return;
    await perform(async () => {
      await api<EditSequence>(`${root(projectId)}/edit-sequences/${selectedSequence.id}/items`, {
        method: "POST", body: JSON.stringify({
          ...(source.source_type === "ai_generated_video" ? { ai_production_job_id: source.id } : source.source_type === "scene_rendered_master" ? { scene_rendered_asset_id: source.id } : { production_video_asset_id: source.id }),
          in_ms: 0, out_ms: source.duration_ms,
          transition: "cut", title_overlay: "", effects: {}, audio_cue: "",
        }),
      });
      await refresh();
    }, "Rendered footage added to the edit timeline.");
  }

  async function saveEditItem(item: EditItem) {
    if (!selectedSequence) return;
    const draft = itemDrafts[item.id];
    if (!draft) return;
    await perform(async () => {
      let effects: Record<string, unknown>;
      try { effects = JSON.parse(draft.effects) as Record<string, unknown>; }
      catch { throw new Error("Effect settings must be valid JSON."); }
      await api<EditSequence>(`${root(projectId)}/edit-sequences/${selectedSequence.id}/items/${item.id}`, {
        method: "PATCH", body: JSON.stringify({
          in_ms: Number(draft.in_ms), out_ms: Number(draft.out_ms), transition: draft.transition,
          title_overlay: draft.title_overlay, effects, audio_cue: draft.audio_cue,
        }),
      });
      await refresh();
    }, "Clip edit instructions saved as a new sequence revision.");
  }

  async function deleteEditItem(item: EditItem) {
    if (!selectedSequence) return;
    await perform(async () => {
      await api<EditSequence>(`${root(projectId)}/edit-sequences/${selectedSequence.id}/items/${item.id}`, { method: "DELETE" });
      await refresh();
    }, "Clip removed. The source take remains untouched.");
  }

  async function moveItem(item: EditItem, direction: -1 | 1) {
    if (!selectedSequence) return;
    const sorted = [...selectedSequence.items].sort((a,b) => a.item_order - b.item_order);
    const index = sorted.findIndex(row => row.id === item.id);
    const target = index + direction;
    if (target < 0 || target >= sorted.length) return;
    [sorted[index], sorted[target]] = [sorted[target], sorted[index]];
    await perform(async () => {
      await api<EditSequence>(`${root(projectId)}/edit-sequences/${selectedSequence.id}/reorder`, {
        method: "PUT", body: JSON.stringify({ item_ids: sorted.map(row => row.id) }),
      });
      await refresh();
    }, "Timeline order updated.");
  }

  async function exportSequence() {
    if (!selectedSequence) return;
    await perform(async () => {
      const result = await api<{ manifest: Record<string, any> }>(`${root(projectId)}/edit-sequences/${selectedSequence.id}/export`, { method: "POST" });
      setExportManifest(result.manifest);
      const blob = new Blob([JSON.stringify(result.manifest, null, 2)], { type: "application/json" });
      const url = URL.createObjectURL(blob);
      const anchor = document.createElement("a"); anchor.href = url;
      anchor.download = `${selectedSequence.name.replace(/[^a-z0-9-_]+/gi, "-").toLowerCase()}-edit-decision-list.json`;
      anchor.click(); URL.revokeObjectURL(url);
    }, "Immutable edit decision list exported. Video rendering remains a later milestone.");
  }

  if (phase === "storyboard") return <section className="production-studio">
    <div className="section-kicker">M2.1 · PRODUCTION HANDOFF</div><h2>Ready to enter production?</h2>
    <p className="production-studio-intro">The storyboard and cast are the source for runtime instances. Entering production enables the runtime, performance and editorial workspace.</p>
    {canManage && <button className="primary-button" disabled={busy} onClick={activateProduction}><Clapperboard size={14} /> Enter production</button>}
    {!canManage && <p className="muted-note">Only the project owner can activate production.</p>}
  </section>;
  if (phase !== "production") return null;

  return <section className="production-studio">
    <div className="section-heading contribution-heading">
      <div><div className="section-kicker">M2.1 · M2.2 · M3 · VIRTUAL PRODUCTION</div><h2>Production studio</h2></div>
      <span className="step-count">{runs.length} scene runs · {takes.length} takes</span>
    </div>
    <p className="production-studio-intro">Run an isolated storyboard scene, direct character controllers, record immutable takes, then assemble selected takes into a non-destructive edit sequence.</p>
    {error && <div className="casting-alert error">{error}</div>}
    {notice && <div className="casting-alert success">{notice}</div>}

    <div className="studio-subtabs" data-tour="studio-tabs" role="tablist" aria-label={mode === "post" ? "Post-production workspace" : "Studio workspace"}>
      {(mode === "post" ? ["Edit"] as const : ["Set", "Performance", "AI generation"] as const).map(tab => (
        <button key={tab} type="button" role="tab" aria-selected={studioTab === tab}
          className={studioTab === tab ? "studio-subtab active" : "studio-subtab"}
          onClick={() => setStudioTab(tab)}>{tab === "Set" ? "Stage" : tab === "Performance" ? "Capture" : "Generate shots"}</button>
      ))}
    </div>
    {mode === "studio" && <p className="studio-workflow-guidance" data-tour="studio-guidance">
      {studioTab === "Set" && "Build the scene: choose a storyboard scene, arrange the set and place the cast before filming."}
      {studioTab === "Performance" && "Bring the scene to life: test body and facial tracking, record performances and review takes."}
      {studioTab === "AI generation" && "Create replacement or supplementary shots from your scene, cast and approved visual references. Generated footage stays in review until accepted."}
    </p>}
    {(studioTab === "Performance" || studioTab === "AI generation") && (
      <div className="production-panel production-scene-context" data-tour="studio-workspace">
        <label className="production-select-label">
          Current scene
          <select value={selectedRunId} onChange={event => setSelectedRunId(event.target.value)}>
            <option value="">Choose a scene…</option>
            {runs.map(run => <option key={run.id} value={run.id}>{run.scene_title} · {run.status}</option>)}
          </select>
        </label>
        {selectedRun && <p className="muted-note">Working on <strong>{selectedRun.scene_title}</strong> · {selectedRun.status}</p>}
      </div>
    )}
    {studioTab === "Set" && <>
    <div className="production-set-toolbar" data-tour="studio-workspace">
      <label className="production-select-label">
        Current scene
        <select value={selectedRunId} onChange={event => setSelectedRunId(event.target.value)}>
          <option value="">Choose a scene…</option>
          {runs.map(run => <option key={run.id} value={run.id}>{run.scene_title} · {run.status}</option>)}
        </select>
      </label>
      {writable && <form className="production-set-prepare" onSubmit={createRun}>
        <label className="production-select-label">
          Prepare scene
          <select value={sceneId} onChange={event => setSceneId(event.target.value)} aria-label="Choose storyboard scene">
            <option value="">Choose storyboard scene…</option>
            {scenes.map(scene => <option key={scene.id} value={scene.id}>{scene.title}</option>)}
          </select>
        </label>
        <button className="secondary-button" disabled={busy || !sceneId}><Plus size={13} /> Open scene in Studio</button>
      </form>}
      {selectedRun && <span className={`production-status ${selectedRun.status}`}>{selectedRun.status}</span>}
    </div>

    <section className="production-panel production-runtime-panel production-set-viewport">
      <div className="casting-panel-heading"><div><div className="section-kicker">LIVE SET · SCENE VIEWPORT</div><h3>{selectedRun?.scene_title || "Select a scene run"}</h3></div><Camera size={17} /></div>
      {selectedRun ? <>
        <ThreeSceneViewport castMembers={selectedRun.cast_members} productionAssets={productionAssets} sceneLocationId={selectedRun.location_id} sceneTitle={selectedRun.scene_title} cameraPreset={cameraPreset} replayEvents={selectedTake?.scene_run_id === selectedRun.id ? (selectedTake.status === "recording" ? selectedTake.events : replayData?.events || selectedTake.events) : []} playheadMs={playheadMs} onCameraSnapshot={captureCameraSnapshot} cameraTrackOverride={cameraTrackOverride && cameraTrackOverride.takeId === selectedTake?.id ? cameraTrackOverride.keyframes : undefined} locomotionPlan={selectedRun.locomotion_plan_snapshot} />
        <div className="production-set-viewport-tools">
          <label className="production-camera-select">Virtual camera<select value={cameraPreset} disabled={selectedRun.status !== "running"} onChange={event => changeCamera(event.target.value as CameraPreset)}>
            <option value="wide">Wide master</option><option value="close">Close-up</option><option value="overhead">Overhead</option><option value="reverse">Reverse angle</option>
          </select></label>
          {writable && selectedTake?.status === "recording" && selectedTake.scene_run_id === selectedRun.id && <div className="production-camera-track-controls">
            <button type="button" className="secondary-button" disabled={busy || !cameraSnapshotReady} onClick={recordCameraKeyframe}><Camera size={12} /> Record camera keyframe</button>
            <span>{selectedTake.events.filter(event => event.event_type === "camera" && event.payload.track_version === 1).length} camera keyframes · manual marks</span>
          </div>}
          <div className="production-run-controls">
            <span className={`production-status ${selectedRun.status}`}>{selectedRun.status}</span>
            {writable && selectedRun.status === "prepared" && <button className="primary-button" disabled={busy} onClick={() => transitionRun("running")}><Play size={13} /> Start run</button>}
            {writable && selectedRun.status === "running" && <><button className="secondary-button" disabled={busy} onClick={() => transitionRun("paused")}><Pause size={13} /> Pause</button><button className="quiet-button" disabled={busy} onClick={() => transitionRun("completed")}><Square size={12} /> Complete</button></>}
            {writable && selectedRun.status === "paused" && <><button className="primary-button" disabled={busy} onClick={() => transitionRun("running")}><Play size={13} /> Resume</button><button className="quiet-button" disabled={busy} onClick={() => transitionRun("completed")}><Check size={13} /> Complete</button></>}
            {writable && selectedRun.status === "prepared" && <button className="quiet-button" disabled={busy} onClick={() => transitionRun("aborted")}>Abort</button>}
          </div>
        </div>
      </> : <div className="production-viewport-empty"><Clapperboard size={26} /><span>Choose or prepare a scene run to load the set.</span></div>}
    </section>

    <details className="production-tool-disclosure production-run-library">
      <summary><strong>Scene run library</strong><span>{runs.length} prepared or recorded scene runs · switch or revisit a run.</span></summary>
      <div className="production-run-list">
        {runs.length === 0 && <p className="muted-note">No scene runs yet. Prepare a scene to create its cast-member instances.</p>}
        {runs.map(run => <button type="button" className={`production-run-row ${run.id === selectedRunId ? "selected" : ""}`} key={run.id} onClick={() => setSelectedRunId(run.id)}>
          <span><strong>{run.scene_title} · {run.id.slice(0,8)}</strong><small>{run.cast_members.length} cast instances · {new Date(run.created_at).toLocaleString()}</small></span>
          <span className={`production-status ${run.status}`}>{run.status}</span>
        </button>)}
      </div>
    </details>
    </>}
    {studioTab === "Performance" && <>
    {!selectedRun && <div className="production-viewport-empty"><Clapperboard size={24} /><span>Choose a scene run above, or prepare one in Set, to work on performances.</span></div>}
    {selectedRun && <div className="production-performance-workflow">
      <LocomotionEditor
        castMembers={selectedRun.cast_members}
        productionAssets={productionAssets}
        initialPlan={selectedRun.locomotion_plan_snapshot || {}}
        canEdit={writable && selectedRun.status === "prepared"}
        onSave={async plan => {
          await api<SceneRun>(root(projectId) + "/scene-runs/" + selectedRun.id + "/locomotion-plan", {
            method: "PUT", body: JSON.stringify({ plan }),
          });
          await refresh();
        }}
      />
      <section className="production-combined-capture">
        <div className="production-step-heading"><span>01</span><div><strong>Record a combined performance</strong><small>Face and upper body are captured together from one external camera. This is the default recording workflow.</small></div></div>
        <CombinedPerformanceCapture projectId={projectId} sceneRunId={selectedRun.id} castMembers={selectedRun.cast_members} productionAssets={productionAssets} selectedCastMemberId={performanceCharacter?.id || ""} onSelectedCastMemberChange={setPerformanceCharacterId} onSaved={() => setPerformanceRefresh(value => value + 1)} />
      </section>
      <details className="production-tool-disclosure production-capture-tools">
        <summary><strong>Other capture tools</strong><span>Advanced alternatives: Quest full-body capture, independent face-only capture and live tracking tests.</span></summary>
        <div className="production-capture-tools-grid">
          <section><div className="section-kicker">QUEST FULL-BODY PERFORMANCE</div><MotionCaptureSetup projectId={projectId} sceneRunId={selectedRun.id} castMembers={selectedRun.cast_members} productionAssets={productionAssets} selectedCastMemberId={performanceCharacter?.id || ""} onSelectedCastMemberChange={setPerformanceCharacterId} /></section>
          <section><div className="section-kicker">LIVE BODY TEST · NO RECORDING</div><BodyMotionTestPanel castMembers={selectedRun.cast_members} productionAssets={productionAssets} selectedCastMemberId={performanceCharacter?.id || ""} onSelectedCastMemberChange={setPerformanceCharacterId} /></section>
          <section><div className="section-kicker">FACE-ONLY CAPTURE</div><FaceCapturePanel projectId={projectId} sceneRunId={selectedRun.id} castMembers={selectedRun.cast_members} productionAssets={productionAssets} selectedCastMemberId={performanceCharacter?.id || ""} onSelectedCastMemberChange={setPerformanceCharacterId} /></section>
        </div>
      </details>
      <section className="production-performance-compose">
        <div className="production-step-heading"><span>01</span><div><strong>Compose character performance</strong><small>Choose finalized body and face takes, link voice or dialogue, then synchronize them on the scene timeline.</small></div></div>
        <PerformanceComposer key={performanceRefresh} projectId={projectId} sceneRunId={selectedRun.id} castMembers={selectedRun.cast_members} productionAssets={productionAssets} editable={writable} selectedCastMemberId={performanceCharacter?.id || ""} onSelectedCastMemberChange={setPerformanceCharacterId} />
      </section>
    </div>}

    </>}
    {studioTab === "AI generation" && (selectedRun
      ? <AIShotPackagePanel projectId={projectId} sceneRunId={selectedRun.id} castMembers={selectedRun.cast_members} editable={writable} />
      : <div className="production-viewport-empty"><Clapperboard size={24} /><span>Choose a scene run above, or prepare one in Set, before creating AI shot packages.</span></div>)}

    {studioTab === "Set" && selectedRun && <section className="production-panel production-cast-runtime">
      <div className="casting-panel-heading"><div><div className="section-kicker">CAST MEMBER INSTANCES</div><h3>Who is performing each role?</h3></div><UserRound size={17} /></div>

      <details className="production-tool-disclosure"><summary><strong>People & crowd markers</strong><span>Optional scene-specific background activity and blocking.</span></summary>
      <section className="production-panel production-people-markers">
        <div className="casting-panel-heading"><div><div className="section-kicker">SCENE BLOCKING · BACKGROUND ACTIVITY</div><h3>People & crowd markers</h3></div><UserRound size={17} /></div>
        <p className="muted-note">Scene-specific individuals, crowds and activity groups are separate from the main cast and the environment's baseline activity. Setup locks when the run starts.</p>
        {selectedRun.status === "prepared" && writable && <div className="production-inline-form">
          <button type="button" className="secondary-button" onClick={() => addPeopleMarker("person")}>+ Person</button>
          <button type="button" className="secondary-button" onClick={() => addPeopleMarker("crowd")}>+ Crowd</button>
          <button type="button" className="secondary-button" onClick={() => addPeopleMarker("group")}>+ Activity group</button>
        </div>}
        {selectedRun.status === "prepared" && writable && <div className="environment-layout-canvas-wrap">
          <svg viewBox="0 0 1000 700" role="img" aria-label="Scene layout with draggable people markers" className="environment-layout-canvas"
            onPointerMove={event => {
              const id = markerDragRef.current; if (!id) return;
              const rect = event.currentTarget.getBoundingClientRect();
              const x = Math.max(0, Math.min(100, (event.clientX - rect.left) / rect.width * 100));
              const y = Math.max(0, Math.min(100, (event.clientY - rect.top) / rect.height * 100));
              setMarkerDrafts(current => ({ ...current, [selectedRun.id]: activeMarkers.map(item => item.id === id ? { ...item, x, y } : item) }));
            }}
            onPointerUp={() => { markerDragRef.current = null; }} onPointerCancel={() => { markerDragRef.current = null; }}>
            <rect width="1000" height="700" fill="currentColor" opacity=".035" />
            {(selectedRun.environment_layout_snapshot?.elements || []).map(element => <g key={element.id} transform={"translate(" + (element.x * 10) + " " + (element.y * 7) + ") rotate(" + (element.rotation || 0) + ")"}>
              <rect x={-(element.width || 10) * 5} y={-(element.height || 8) * 5} width={(element.width || 10) * 10} height={(element.height || 8) * 10} rx="8" fill="currentColor" opacity=".16" stroke="currentColor" />
              <text textAnchor="middle" y="4" fontSize="16" fill="currentColor">{element.name}</text>
            </g>)}
            {activeMarkers.map(marker => <g key={marker.id} onPointerDown={event => { event.stopPropagation(); event.currentTarget.ownerSVGElement?.setPointerCapture(event.pointerId); markerDragRef.current = marker.id; }} style={{ cursor: "grab" }}>
              <circle cx={marker.x * 10} cy={marker.y * 7} r={marker.type === "person" ? 15 : marker.type === "crowd" ? 29 : 22} fill={marker.type === "person" ? "#4f8fc9" : marker.type === "crowd" ? "#c28b45" : "#7c9a70"} stroke="currentColor" strokeWidth="2" />
              <text x={marker.x * 10} y={marker.y * 7 + 5} textAnchor="middle" fill="#fff" fontSize="14">{marker.type === "person" ? "P" : marker.type === "crowd" ? "C" : "G"}</text>
            </g>)}
          </svg>
          <small className="muted-note">Drag markers over the environment layout. This is a scene-specific blocking snapshot.</small>
        </div>}
        {extras.length > 0 && selectedRun.status === "prepared" && writable && <label>Add reusable extra<select defaultValue="" onChange={event => {
          const extra = extras.find(item => item.id === event.target.value); if (!extra || !selectedRun) return;
          const marker: PeopleMarker = { id: "extra-" + extra.id + "-" + Date.now(), type: "person", label: extra.name, x: 50, y: 50, count: 1, activity: extra.description, behavior: extra.behavior_notes, movement: "Scene-directed movement", reusable_extra_id: extra.id };
          setMarkerDrafts(current => ({ ...current, [selectedRun.id]: [...(current[selectedRun.id] ?? selectedRun.people_markers ?? []), marker] })); event.target.value = "";
        }}><option value="">Choose extra…</option>{extras.map(extra => <option key={extra.id} value={extra.id}>{extra.name}</option>)}</select></label>}
        {activeMarkers.map(marker => <article className="runtime-cast-row" key={marker.id}>
          <div className="runtime-cast-identity"><strong>{marker.label}</strong><span>{marker.type} · {marker.count} people</span></div>
          {selectedRun.status === "prepared" && writable ? <div className="runtime-controller-fields">
            <label>Label<input value={marker.label} onChange={event => updatePeopleMarker(marker.id, { label: event.target.value })} /></label>
            <label>Activity<input value={marker.activity} onChange={event => updatePeopleMarker(marker.id, { activity: event.target.value })} /></label>
            <label>Behavior<input value={marker.behavior} onChange={event => updatePeopleMarker(marker.id, { behavior: event.target.value })} /></label>
            <label>Movement<input value={marker.movement} onChange={event => updatePeopleMarker(marker.id, { movement: event.target.value })} /></label>
            <label>Count<input type="number" min="1" max="500" value={marker.count} onChange={event => updatePeopleMarker(marker.id, { count: Math.max(1, Math.min(500, Number(event.target.value))) })} /></label>
            <label>X position<input type="number" min="0" max="100" value={marker.x} onChange={event => updatePeopleMarker(marker.id, { x: Number(event.target.value) })} /></label>
            <label>Y position<input type="number" min="0" max="100" value={marker.y} onChange={event => updatePeopleMarker(marker.id, { y: Number(event.target.value) })} /></label>
            <button type="button" className="quiet-button" onClick={async () => { const created = await api<ProjectExtra>(root(projectId) + "/extras", { method: "POST", body: JSON.stringify({ name: marker.label, description: marker.activity, visual_description: "", behavior_notes: marker.behavior }) }); setExtras(current => [...current.filter(item => item.id !== created.id), created]); updatePeopleMarker(marker.id, { reusable_extra_id: created.id }); }}>Save as reusable extra</button>
            <button type="button" className="quiet-button danger-button" onClick={() => setMarkerDrafts(current => ({ ...current, [selectedRun.id]: activeMarkers.filter(item => item.id !== marker.id) }))}>Remove</button>
          </div> : <p className="muted-note">{marker.activity}. {marker.behavior} {marker.movement}</p>}
        </article>)}
        {activeMarkers.length === 0 && <p className="muted-note">No additional people placed; environment background activity remains the baseline.</p>}
        {selectedRun.status === "prepared" && writable && <button type="button" className="primary-button" disabled={busy} onClick={savePeopleMarkers}>Save scene markers</button>}
      </section>
      </details>
      <details className="production-tool-disclosure"><summary><strong>Characters in this scene</strong><span>{selectedRun.cast_members.length} {selectedRun.cast_members.length === 1 ? "character" : "characters"} · configure how each character is controlled.</span></summary>
      {selectedRun.cast_members.length === 0 && <p className="muted-note">This scene has no character instances.</p>}
      {selectedRun.cast_members.map(instance => {
        const draft = controllerDrafts[instance.id] || { controller_type: instance.controller_type, controller_user_id: instance.controller_user_id || currentUserId || "", control_mode: instance.control_mode };
        const lease = leases[instance.id];
        const assignedHuman = instance.controller_type === "user" && instance.controller_user_id === currentUserId;
        const directorOverride = members.some(member => member.user_id === currentUserId && (member.role === "owner" || member.role === "editor"));
        const canPossess = selectedRun.status === "running" && !!currentUserId && (assignedHuman || directorOverride);
        return <article className="runtime-cast-row" key={instance.id}>
          <div className="runtime-cast-identity"><strong>{instance.character_name_snapshot}</strong><small>{instance.role_label_snapshot} · Authority epoch {instance.authority_epoch}</small></div>
          <div className="runtime-controller-fields">
            <label>Controller<select disabled={!writable || ["completed","aborted"].includes(selectedRun.status)} value={draft.controller_type} onChange={event => setControllerDrafts(current => ({ ...current, [instance.id]: { ...draft, controller_type: event.target.value as ControllerType } }))}>
              {Object.entries(controllerLabels).map(([value,label]) => <option key={value} value={value}>{label}</option>)}
            </select></label>
            {draft.controller_type === "user" && <label>Member<select disabled={!writable} value={draft.controller_user_id} onChange={event => setControllerDrafts(current => ({ ...current, [instance.id]: { ...draft, controller_user_id: event.target.value } }))}>
              <option value="">Choose member</option>{members.filter(member => member.status === "active" && member.user_id).map(member => <option key={member.id} value={member.user_id || ""}>{member.display_name || member.email || "Member"}</option>)}
            </select></label>}
            <label>Control mode<select disabled={!writable} value={draft.control_mode} onChange={event => setControllerDrafts(current => ({ ...current, [instance.id]: { ...draft, control_mode: event.target.value as ControlMode } }))}>
              {Object.entries(modeLabels).map(([value,label]) => <option key={value} value={value}>{label}</option>)}
            </select></label>
            {writable && <button className="secondary-button" disabled={busy || (draft.controller_type === instance.controller_type && draft.controller_user_id === (instance.controller_user_id || "") && draft.control_mode === instance.control_mode)} onClick={() => updateController(instance)}><Save size={12} /> Handoff</button>}
          </div>
          {canPossess && <div className="runtime-lease-controls">
            {lease ? <><span><Lock size={12} /> Lease active until {new Date(lease.expires_at).toLocaleTimeString()}</span><button className="quiet-button" disabled={busy} onClick={() => releaseLease(instance)}>Release</button></> :
              <button className="quiet-button" disabled={busy} onClick={() => acquireLease(instance)}><Radio size={12} /> Take direct control</button>}
          </div>}
        </article>;
      })}
      </details>
    </section>}

    {studioTab === "Performance" && <div className="production-performance-takes">
      <section className="production-panel">
        <div className="casting-panel-heading"><div><div className="section-kicker">02 · SCENE RECORDINGS</div><h3>Scene takes & playback</h3></div><Video size={17} /></div>
        <div className="take-review-list" aria-label="Scene recordings">
          {takes.filter(take => take.scene_run_id === selectedRunId).length === 0 && <p className="muted-note">No recordings for this scene yet.</p>}
          {takes.filter(take => take.scene_run_id === selectedRunId).map(take => <button type="button" key={take.id} className={selectedTakeId === take.id ? "take-review-row active" : "take-review-row"} aria-pressed={selectedTakeId === take.id} onClick={() => setSelectedTakeId(take.id)}>
            <span className="take-review-row-main"><strong>{take.title || `Take ${take.take_number}`}</strong><small>Take {take.take_number} · {take.events.length} events</small></span>
            <span className="take-review-row-meta"><strong>{take.duration_ms == null ? (take.status === "recording" ? "Recording" : "—") : `${(take.duration_ms / 1000).toFixed(1)} s`}</strong><small className={`take-review-status ${take.status}`}>{take.status}</small></span>
          </button>)}
        </div>
        {selectedRun?.status === "running" && writable && <div className="production-inline-form">
          <input value={takeTitle} onChange={event => setTakeTitle(event.target.value)} aria-label="Take title" placeholder="Take title"/>
          <button className="secondary-button" disabled={busy || !takeTitle.trim()} onClick={createTake}><Plus size={12}/> Start take</button>
        </div>}
        {selectedTake && <>
          <div className="take-review-heading">
            <div><div className="section-kicker">SELECTED RECORDING · TAKE {selectedTake.take_number}</div><h4>{selectedTake.title || `Take ${selectedTake.take_number}`}</h4><p>{takeRun?.cast_members.find(member => member.id === selectedTake.cast_member_instance_id)?.character_name_snapshot || "Scene-level recording"} · {selectedTake.events.length} recorded events</p></div>
            <span className={`take-review-status-pill ${selectedTake.status}`}>{selectedTake.status}</span>
          </div>
          <div className="take-review-actions">
            {writable && selectedTake.status === "recording" && <><label>Duration (ms)<input type="number" min="0" value={durationInput} onChange={event => setDurationInput(event.target.value)} /></label><button type="button" className="primary-button" disabled={busy} onClick={finalizeTake}><Check size={13}/> Finalize take</button></>}
            {writable && selectedTake.status === "finalized" && <button type="button" className="primary-button" disabled={busy} onClick={() => chooseTake(selectedTake)}><Check size={13}/> Select for edit</button>}
            {selectedTake.status === "selected" && <span className="muted-note">Selected for editorial use</span>}
          </div>
          <div className="take-metrics"><div><strong>{selectedTake.events.length}</strong><span>Events</span></div><div><strong>{selectedTake.duration_ms ?? "Recording"}</strong><span>Duration ms</span></div><div><strong>{selectedTake.status}</strong><span>Editorial state</span></div></div>
          {replayData && <>
            <div className="performance-replay-viewport">
              <div className="casting-panel-heading">
                <div><div className="section-kicker">SCENE TAKE PREVIEW</div><h4>{takeRun?.scene_title || selectedTake.title || "Scene playback"}</h4></div>
                <span className="muted-note">Reconstructed from recorded transform and camera events</span>
              </div>
              <ThreeSceneViewport
                castMembers={takeRun?.cast_members ?? []}
                sceneTitle={takeRun?.scene_title || selectedTake.title || "Scene playback"}
                cameraPreset={cameraPreset}
                replayEvents={replayData.events}
                playheadMs={playheadMs}
                productionAssets={productionAssets}
                sceneLocationId={takeRun?.location_id ?? null}
                cameraTrackOverride={cameraTrackOverride?.takeId === selectedTake.id ? cameraTrackOverride.keyframes : undefined}
              />
            </div>
            {takeRun && <SceneTakePerformanceReview
              projectId={projectId}
              sceneRunId={takeRun.id}
              castMembers={takeRun.cast_members}
              productionAssets={productionAssets}
            />}
            <div className="replay-panel">
              <div className="section-kicker">M3.1 · PERFORMANCE PLAYBACK</div>
              <div className="replay-controls">
                <button type="button" className="secondary-button" onClick={() => { setIsPlaying(false); setPlayheadMs(0); }}>⟲ Start</button>
                <button type="button" className="secondary-button" onClick={() => setIsPlaying(value => !value)}>{isPlaying ? "Pause" : "Play"}</button>
                <button type="button" className="secondary-button" onClick={() => { setIsPlaying(false); setPlayheadMs(Math.max(0, [...visibleReplayEvents].filter(event => event.timestamp_ms < playheadMs).sort((a,b) => b.timestamp_ms-a.timestamp_ms || b.sequence_number-a.sequence_number)[0]?.timestamp_ms ?? 0)); }} disabled={!visibleReplayEvents.length}>Previous event</button>
                <button type="button" className="secondary-button" onClick={() => { setIsPlaying(false); setPlayheadMs(visibleReplayEvents.find(event => event.timestamp_ms > playheadMs)?.timestamp_ms ?? replayData.duration_ms); }} disabled={!visibleReplayEvents.length}>Next event</button>
                <label className="replay-event-filter">Show
                  <select value={replayEventFilter} onChange={event => setReplayEventFilter(event.target.value)}>
                    <option value="all">All events ({replayData.events.length})</option>
                    {replayEventTypes.map(type => <option key={type} value={type}>{type.replace(/_/g, " ")} ({replayData.events.filter(item => item.event_type === type).length})</option>)}
                  </select>
                </label>
                <strong>{Math.round(playheadMs)} / {replayData.duration_ms} ms</strong>
              </div>
              <input aria-label="Replay position" className="replay-scrubber" type="range" min="0" max={Math.max(1,replayData.duration_ms)} value={Math.min(playheadMs,replayData.duration_ms)} onChange={event => { setIsPlaying(false); setPlayheadMs(Number(event.target.value)); }} />
              <div className="replay-marker-row">{visibleReplayEvents.map(event => <button key={event.id} type="button" title={`${event.event_type} · ${event.timestamp_ms} ms`} style={{ left: `${replayData.duration_ms ? event.timestamp_ms / replayData.duration_ms * 100 : 0}%` }} onClick={() => { setIsPlaying(false); setPlayheadMs(event.timestamp_ms); }} />)}</div>
              <div className="replay-event-strip">{visibleReplayEvents.map(event => <button key={event.id} type="button" className={event.id === currentReplayEvent?.id ? "active" : playheadMs > event.timestamp_ms ? "passed" : ""} aria-pressed={event.id === currentReplayEvent?.id} onClick={() => { setIsPlaying(false); setPlayheadMs(event.timestamp_ms); }}><small>{event.timestamp_ms} ms</small><strong>{event.event_type.replace(/_/g, " ")}</strong></button>)}</div>
              <section className="replay-event-inspector" aria-live="polite">
                {currentReplayEvent ? <>
                  <div className="replay-event-inspector-heading"><div><span className="section-kicker">EVENT AT PLAYHEAD</span><strong>{currentReplayEvent.event_type.replace(/_/g, " ")}</strong><small>{currentReplayEvent.timestamp_ms} ms · {replayEventCharacter}</small></div><span>#{currentReplayEvent.sequence_number}</span></div>
                  <pre>{JSON.stringify(currentReplayEvent.payload, null, 2)}</pre>
                </> : <p className="muted-note">{replayEventFilter === "all" ? "Move the playhead or select an event to inspect what was recorded at that moment." : "No matching event at this playhead. Move to the next matching event or choose another event filter."}</p>}
              </section>
              <p className="muted-note">Recorded position, rotation, scale and camera preset events are reconstructed where payloads contain supported values. This is event playback, not a deterministic physics or skeletal-animation replay.</p>
            </div>
            {selectedTake && ["finalized", "selected"].includes(selectedTake.status) && <CameraTrackEditor
              projectId={projectId}
              takeId={selectedTake.id}
              durationMs={selectedTake.duration_ms ?? replayData.duration_ms}
              playheadMs={playheadMs}
              editable={writable}
              onSeek={timestamp => { setIsPlaying(false); setPlayheadMs(timestamp); }}
              onTrackChange={keyframes => setCameraTrackOverride({ takeId: selectedTake.id, keyframes })}
            />}
            <div className="replay-annotations">
              <div className="section-kicker">DIRECTOR NOTES</div>
              <form className="production-inline-form" onSubmit={async event => {
                event.preventDefault();
                if (!selectedTake || !annotationDraft.trim()) return;
                await perform(async () => {
                  await api(`${root(projectId)}/takes/${selectedTake.id}/annotations`, { method: "POST", body: JSON.stringify({ timestamp_ms: Math.round(playheadMs), content: annotationDraft, category: "note" }) });
                  const refreshed = await api<ReplayData>(`${root(projectId)}/takes/${selectedTake.id}/replay`);
                  setReplayData(refreshed); setAnnotationDraft("");
                }, "Director note saved at the current playhead.");
              }}>
                <input value={annotationDraft} onChange={event => setAnnotationDraft(event.target.value)} placeholder="Add a note at the current time…" aria-label="Director note" />
                <button className="secondary-button" disabled={busy || !annotationDraft.trim()}>Add note</button>
              </form>
              <div className="replay-note-list">{replayData.annotations.map(note => <article key={note.id}><small>{note.timestamp_ms} ms · {note.category} · {note.author_display_name} · {note.status}</small><p>{note.content}</p>{note.status === "open" && canManage && <button type="button" className="quiet-button" disabled={busy} onClick={() => perform(async () => { await api(`${root(projectId)}/takes/${selectedTake.id}/annotations/${note.id}`, { method: "PATCH", body: JSON.stringify({ status: "resolved" }) }); setReplayData(await api<ReplayData>(`${root(projectId)}/takes/${selectedTake.id}/replay`)); }, "Director note resolved.")}>Resolve</button>}</article>)}</div>
            </div>
          </>}

          <details className="production-tool-disclosure"><summary><strong>Event stream</strong><span>Append manual cues and inspect the recorded event log.</span></summary>
          {writable && selectedTake.status === "recording" && <form className="casting-form" onSubmit={recordEvent}>
            <div className="section-kicker">APPEND EVENT</div>
            <label>Event type<select value={eventType} onChange={event => setEventType(event.target.value as typeof eventType)}>
              <option value="transform">Transform</option><option value="gesture">Gesture</option><option value="expression">Expression</option><option value="voice_marker">Voice marker</option><option value="camera">Camera</option><option value="cue">Cue</option>
            </select></label>
            <label>Timestamp (ms)<input type="number" min="0" value={eventTimestamp} onChange={event => setEventTimestamp(event.target.value)} /></label>
            <label>Cast member<select value={eventInstanceId} onChange={event => setEventInstanceId(event.target.value)}><option value="">Scene-level event</option>{takeRun?.cast_members.map(item => <option key={item.id} value={item.id}>{item.character_name_snapshot}</option>)}</select></label>
            <label>Payload (JSON)<textarea rows={3} value={eventPayload} onChange={event => setEventPayload(event.target.value)} /></label>
            <button className="secondary-button" disabled={busy || !eventType.trim()}><Plus size={12} /> Record event</button>
          </form>}
          <div className="take-event-list">{selectedTake.events.map(item => <div key={item.id}><small>{item.timestamp_ms} ms · #{item.sequence_number}</small><strong>{item.event_type}</strong><code>{JSON.stringify(item.payload)}</code></div>)}</div>
          </details>
        </>}
        {!selectedTake && <p className="muted-note">Start a scene run, then record a take for a character. Append ordered events and finalize the take before selecting it for editing.</p>}
      </section>

    </div>}
    {studioTab === "Edit" && <div className="production-workspace-grid production-lower-grid" data-tour="edit-workspace">
      <section className="production-panel" data-tour="edit-intro">
        <div className="casting-panel-heading"><div><div className="section-kicker">POST-PRODUCTION</div><h3>Build your film</h3></div><Film size={17} /></div>
        <p className="edit-workflow-intro">Arrange selected performances and approved generated shots into a working edit. When a scene is complete and promoted, its scene master can be added to the Final Cut.</p>
        {writable && <form className="production-inline-form" onSubmit={createSequence}>
          <input value={sequenceName} onChange={event => setSequenceName(event.target.value)} aria-label="New edit sequence name" placeholder="Sequence name" />
          <select aria-label="New sequence type" value={sequenceType} onChange={event => setSequenceType(event.target.value as "production" | "final_cut")}>
            <option value="production">Working edit · performances + approved shots</option>
            <option value="final_cut">Final film · completed scene masters only</option>
          </select>
          <button className="secondary-button" disabled={busy || !sequenceName.trim()}><Plus size={12} /> New sequence</button>
        </form>}
        <label className="production-select-label">Choose what you are editing<select value={selectedSequenceId} onChange={event => setSelectedSequenceId(event.target.value)}><option value="">Choose sequence</option>{sequences.map(item => <option key={item.id} value={item.id}>{item.name} · {item.sequence_type === "final_cut" ? "Final Cut" : "Production"} · Rev {item.revision_number}</option>)}</select></label>
        {selectedSequence && <>
          <div className="production-sequence-heading"><strong>{selectedSequence.name} · {selectedSequence.sequence_type === "final_cut" ? "Final Cut" : "Production Edit"}</strong><span>Revision {selectedSequence.revision_number} · {selectedSequence.items.length} clips</span></div>
          {writable && selectedSequence.sequence_type !== "final_cut" && selectedTake?.status === "selected" && !!selectedTake.duration_ms && <button className="secondary-button" disabled={busy || selectedSequence.status !== "draft"} onClick={addSelectedTake}><Plus size={12} /> Add selected take to timeline</button>}
          {writable && selectedSequence.status === "draft" && renderedVideoSources.some(source => selectedSequence.sequence_type === "final_cut" ? source.source_type === "scene_rendered_master" : source.source_type !== "scene_rendered_master") && <div className="approved-ai-sources">
            <strong>{selectedSequence.sequence_type === "final_cut" ? "Eligible scene masters" : "Production edit sources"}</strong>
            {renderedVideoSources.filter(source => selectedSequence.sequence_type === "final_cut" ? source.source_type === "scene_rendered_master" : source.source_type !== "scene_rendered_master").map(source => <div className="approved-ai-source" key={source.source_type + ":" + source.id}>
              <span>{source.source_type === "ai_generated_video" ? "AI shot" : source.source_type === "scene_rendered_master" ? "Completed scene master" : "Legacy rendered video"} · {source.title} · {source.duration_ms ? `${(source.duration_ms / 1000).toFixed(1)} s` : "Duration unknown"}{source.provider_name ? ` · ${source.provider_name}` : ""}</span>
              <button type="button" className="secondary-button" disabled={busy || !source.duration_ms} onClick={() => addRenderedVideoSource(source)}><Plus size={12}/> Add to timeline</button>
            </div>)}
          </div>}
          <div className="edit-timeline">
            {selectedSequence.items.length === 0 && <p className="muted-note">{selectedSequence.sequence_type === "final_cut" ? "Add completed, promoted scene masters only. Raw takes, individual AI shots and legacy rendered videos are not eligible." : "Add a selected take or approved AI-generated shot to this sequence."}</p>}
            {[...selectedSequence.items].sort((a,b) => a.item_order-b.item_order).map(item => {
              const take = item.take_id ? takes.find(row => row.id === item.take_id) : null;
              const renderedSource = item.scene_rendered_asset_id ? renderedVideoSources.find(row => row.source_type === "scene_rendered_master" && row.id === item.scene_rendered_asset_id) : item.ai_production_job_id ? renderedVideoSources.find(row => row.source_type === "ai_generated_video" && row.id === item.ai_production_job_id) : item.production_video_asset_id ? renderedVideoSources.find(row => row.source_type === "production_video_asset" && row.id === item.production_video_asset_id) : null;
              const scene = item.scene_id ? scenes.find(row => row.id === item.scene_id) : null;
              return <article className="edit-timeline-item" key={item.id}>
                <div className="edit-timeline-title"><small>CLIP {item.item_order.toString().padStart(2,"0")} · {item.transition}</small><strong>{renderedSource ? `${renderedSource.source_type === "ai_generated_video" ? "AI" : renderedSource.source_type === "scene_rendered_master" ? "Scene master" : "Rendered"} · ${renderedSource.title}` : `${scene?.title || "Scene"} · Take ${take?.take_number}`}</strong><span>{item.in_ms}–{item.out_ms} ms · {item.out_ms-item.in_ms} ms</span></div>
                <div className="edit-item-order-controls"><button type="button" aria-label="Move clip up" disabled={!writable || item.item_order===1 || busy} onClick={() => moveItem(item,-1)}><ChevronUp size={14}/></button><button type="button" aria-label="Move clip down" disabled={!writable || item.item_order===selectedSequence.items.length || busy} onClick={() => moveItem(item,1)}><ChevronDown size={14}/></button></div>
                {writable && <div className="edit-item-editor">
                  <label>In (ms)<input type="number" min="0" value={itemDrafts[item.id]?.in_ms ?? String(item.in_ms)} onChange={event => setItemDrafts(current => ({ ...current, [item.id]: { ...(current[item.id] || { in_ms: String(item.in_ms), out_ms: String(item.out_ms), transition: item.transition as EditItemDraft["transition"], title_overlay: item.title_overlay, effects: JSON.stringify(item.effects), audio_cue: item.audio_cue }), in_ms: event.target.value } }))}/></label>
                  <label>Out (ms)<input type="number" min="1" value={itemDrafts[item.id]?.out_ms ?? String(item.out_ms)} onChange={event => setItemDrafts(current => ({ ...current, [item.id]: { ...(current[item.id] || { in_ms: String(item.in_ms), out_ms: String(item.out_ms), transition: item.transition as EditItemDraft["transition"], title_overlay: item.title_overlay, effects: JSON.stringify(item.effects), audio_cue: item.audio_cue }), out_ms: event.target.value } }))}/></label>
                  <label>Transition<select value={itemDrafts[item.id]?.transition ?? item.transition} onChange={event => setItemDrafts(current => ({ ...current, [item.id]: { ...(current[item.id] || { in_ms: String(item.in_ms), out_ms: String(item.out_ms), transition: item.transition as EditItemDraft["transition"], title_overlay: item.title_overlay, effects: JSON.stringify(item.effects), audio_cue: item.audio_cue }), transition: event.target.value as EditItemDraft["transition"] } }))}><option value="cut">Cut</option><option value="fade">Fade</option><option value="dissolve">Dissolve</option>{selectedSequence.sequence_type === "final_cut" && <><option value="wipeleft">Wipe left</option><option value="wiperight">Wipe right</option><option value="slideleft">Slide left</option><option value="slideright">Slide right</option><option value="smoothleft">Smooth left</option><option value="smoothright">Smooth right</option><option value="circleopen">Circle open</option><option value="circleclose">Circle close</option><option value="fadeblack">Fade through black</option><option value="fadewhite">Fade through white</option><option value="pixelize">Pixelize</option></>}</select></label>
                  <label>Title overlay<input value={itemDrafts[item.id]?.title_overlay ?? item.title_overlay} onChange={event => setItemDrafts(current => ({ ...current, [item.id]: { ...(current[item.id] || { in_ms: String(item.in_ms), out_ms: String(item.out_ms), transition: item.transition as EditItemDraft["transition"], title_overlay: item.title_overlay, effects: JSON.stringify(item.effects), audio_cue: item.audio_cue }), title_overlay: event.target.value } }))}/></label>
                  <details className="edit-advanced-controls">
                    <summary>Advanced visual effects</summary>
                    <label>Visual effects settings (JSON)<input value={itemDrafts[item.id]?.effects ?? JSON.stringify(item.effects)} onChange={event => setItemDrafts(current => ({ ...current, [item.id]: { ...(current[item.id] || { in_ms: String(item.in_ms), out_ms: String(item.out_ms), transition: item.transition as EditItemDraft["transition"], title_overlay: item.title_overlay, effects: JSON.stringify(item.effects), audio_cue: item.audio_cue }), effects: event.target.value } }))}/></label>
                    <small className="muted-note">For advanced grading: brightness, contrast, saturation, gamma (0.5–2), temperature/tint (−1–1), sharpen (0–2), vignette, blur and grayscale.</small>
                  </details>
                  <label>Audio cue<input value={itemDrafts[item.id]?.audio_cue ?? item.audio_cue} onChange={event => setItemDrafts(current => ({ ...current, [item.id]: { ...(current[item.id] || { in_ms: String(item.in_ms), out_ms: String(item.out_ms), transition: item.transition as EditItemDraft["transition"], title_overlay: item.title_overlay, effects: JSON.stringify(item.effects), audio_cue: item.audio_cue }), audio_cue: event.target.value } }))}/></label>
                  <div className="edit-item-actions"><button type="button" className="secondary-button" disabled={busy} onClick={() => saveEditItem(item)}><Save size={12}/> Save clip</button><button type="button" className="quiet-button" disabled={busy} onClick={() => deleteEditItem(item)}>Remove clip</button></div>
                </div>}
              </article>;
            })}
          </div>
          {writable && selectedSequence.items.length > 0 && <button className="primary-button" disabled={busy} onClick={exportSequence}><Download size={13} /> Download edit plan</button>}
          {exportManifest && <p className="muted-note">Last export: {exportManifest.duration_ms} ms · {exportManifest.clips?.length || 0} clips. Manifest downloaded as JSON.</p>}
          <p className="muted-note">{selectedSequence.sequence_type === "final_cut" ? "Final Cut contains only approved rendered video. Raw takes, 3D previs and unapproved generations cannot enter this sequence." : "The production edit can combine immutable selected takes and approved AI-generated video outputs. Trims never modify source footage or previs."}</p>
          {selectedSequence.sequence_type === "final_cut" && <FinalCutTimeline
            projectId={projectId}
            sequenceId={selectedSequence.id}
            items={selectedSequence.items}
            sources={renderedVideoSources}
          />}
          {selectedSequence.sequence_type === "final_cut" && <TitleCardTimeline
            projectId={projectId}
            sequenceId={selectedSequence.id}
            editable={writable && selectedSequence.status === "draft"}
          />}
          {selectedSequence.sequence_type === "final_cut" && <SubtitleTimeline
            projectId={projectId}
            sequenceId={selectedSequence.id}
            editable={writable && selectedSequence.status === "draft"}
          />}
          <AudioTimeline
            projectId={projectId}
            sequenceId={selectedSequence.id}
            editable={writable && selectedSequence.status === "draft"}
            videoDurationMs={selectedSequence.items.reduce((total, item) => total + item.out_ms - item.in_ms, 0)}
          />
          {selectedSequence.sequence_type === "final_cut" ? <FinalCutRenderer
            projectId={projectId}
            sequenceId={selectedSequence.id}
            sequenceName={selectedSequence.name}
            sequenceRevision={selectedSequence.revision_number}
            itemCount={selectedSequence.items.length}
            editable={writable && selectedSequence.status === "draft"}
            onCompleted={refresh}
          /> : selectedSequence.items.every(item => !!item.take_id) ? <ProductionVideoExport
            projectId={projectId}
            sequenceId={selectedSequence.id}
            sequenceName={selectedSequence.name}
            sequenceRevision={selectedSequence.revision_number}
            items={selectedSequence.items}
            scenes={scenes}
          /> : <div className="final-cut-render-notice">
            <strong>Rendered clips in this edit</strong>
            <p>This production edit contains rendered footage. Use a Final Cut sequence for a rendered-only assembly; the previs renderer is reserved for sequences made entirely from performance takes.</p>
          </div>}
        </>}
      </section>
    </div>}
  </section>;
}
