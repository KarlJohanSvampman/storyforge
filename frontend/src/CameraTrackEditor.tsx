import { useEffect, useState } from "react";
import { Camera, Plus, RotateCcw, Save, Trash2 } from "lucide-react";
import {
  focalLengthFromFov, sampleCameraTrack, sortCameraKeyframes,
  type CameraKeyframe,
} from "./cameraTrack";

type CameraTrackRead = {
  take_id: string;
  revision: number;
  keyframes: CameraKeyframe[];
  created_by_user_id: string | null;
  created_at: string | null;
};

type Props = {
  projectId: string;
  takeId: string;
  durationMs: number;
  playheadMs: number;
  editable: boolean;
  onSeek: (timestampMs: number) => void;
  onTrackChange: (keyframes: CameraKeyframe[]) => void;
};

async function api<T>(path: string, init?: RequestInit): Promise<T> {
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

const root = (projectId: string, takeId: string) =>
  `/api/projects/${projectId}/takes/${takeId}/camera-track`;

export default function CameraTrackEditor({
  projectId, takeId, durationMs, playheadMs, editable, onSeek, onTrackChange,
}: Props) {
  const [revision, setRevision] = useState(0);
  const [keyframes, setKeyframes] = useState<CameraKeyframe[]>([]);
  const [selectedIndex, setSelectedIndex] = useState(0);
  const [dirty, setDirty] = useState(false);
  const [loading, setLoading] = useState(true);
  const [saving, setSaving] = useState(false);
  const [error, setError] = useState("");
  const [notice, setNotice] = useState("");
  const selected = keyframes[selectedIndex] || null;

  async function loadTrack(alive?: () => boolean) {
    setLoading(true);
    setError("");
    try {
      const result = await api<CameraTrackRead>(root(projectId, takeId));
      if (alive && !alive()) return;
      const normalized = sortCameraKeyframes(result.keyframes);
      setRevision(result.revision);
      setKeyframes(normalized);
      setSelectedIndex(0);
      setDirty(false);
      onTrackChange(normalized);
    } catch (err) {
      if (!alive || alive()) setError(err instanceof Error ? err.message : "Could not load camera track.");
    } finally {
      if (!alive || alive()) setLoading(false);
    }
  }

  useEffect(() => {
    let active = true;
    setKeyframes([]);
    setRevision(0);
    setDirty(false);
    void loadTrack(() => active);
    return () => { active = false; };
  }, [projectId, takeId]);

  function applyDraft(next: CameraKeyframe[], nextSelectedIndex = selectedIndex) {
    setKeyframes(next);
    setSelectedIndex(Math.max(0, Math.min(nextSelectedIndex, next.length - 1)));
    setDirty(true);
    setNotice("");
    onTrackChange(next);
  }

  function addAtPlayhead() {
    const timestamp = Math.max(0, Math.min(durationMs, Math.round(playheadMs)));
    let uniqueTimestamp = timestamp;
    while (keyframes.some(frame => frame.timestamp_ms === uniqueTimestamp) && uniqueTimestamp < durationMs) {
      uniqueTimestamp += 1;
    }
    if (keyframes.some(frame => frame.timestamp_ms === uniqueTimestamp)) {
      setError("There is already a keyframe at every available millisecond around this playhead.");
      return;
    }
    const sampled = sampleCameraTrack(keyframes, playheadMs);
    const frame: CameraKeyframe = sampled ? {
      ...sampled,
      timestamp_ms: uniqueTimestamp,
    } : {
      timestamp_ms: uniqueTimestamp,
      position: [8, 7, 11],
      target: [0, 1, 0],
      rotation_euler: [0, 0, 0],
      fov_degrees: 44,
      focus_distance_m: Math.sqrt(8 * 8 + 6 * 6 + 11 * 11),
      focal_length_mm: focalLengthFromFov(44),
    };
    const next = sortCameraKeyframes([...keyframes, frame]);
    applyDraft(next, next.findIndex(item => item.timestamp_ms === uniqueTimestamp));
    onSeek(uniqueTimestamp);
    setError("");
  }

  function removeSelected() {
    if (!selected) return;
    const next = keyframes.filter((_, index) => index !== selectedIndex);
    applyDraft(next, Math.min(selectedIndex, next.length - 1));
  }

  function updateTimestamp(value: number) {
    if (!selected || !Number.isFinite(value)) return;
    const timestamp = Math.max(0, Math.min(durationMs, Math.round(value)));
    if (keyframes.some((frame, index) => index !== selectedIndex && frame.timestamp_ms === timestamp)) {
      setError("Another keyframe already uses that timestamp.");
      return;
    }
    const next = keyframes.map((frame, index) => index === selectedIndex
      ? { ...frame, timestamp_ms: timestamp }
      : frame);
    const sorted = sortCameraKeyframes(next);
    const nextIndex = sorted.findIndex(frame => frame.timestamp_ms === timestamp);
    applyDraft(sorted, nextIndex);
    onSeek(timestamp);
    setError("");
  }

  function updateVector(field: "position" | "target" | "rotation_euler", axis: number, value: number) {
    if (!selected || !Number.isFinite(value)) return;
    const vector = [...selected[field]] as [number, number, number];
    vector[axis] = value;
    const next: CameraKeyframe[] = keyframes.map((frame, index) => {
      if (index !== selectedIndex) return frame;
      if (field === "position") return { ...frame, position: vector };
      if (field === "target") return { ...frame, target: vector };
      return { ...frame, rotation_euler: vector };
    });
    applyDraft(next);
  }

  function updateOptic(field: "fov_degrees" | "focus_distance_m", value: number) {
    if (!selected || !Number.isFinite(value)) return;
    if (field === "fov_degrees" && (value <= 0 || value >= 179)) {
      setError("Field of view must be between 0 and 179 degrees.");
      return;
    }
    if (field === "focus_distance_m" && value < 0) {
      setError("Focus distance cannot be negative.");
      return;
    }
    const next: CameraKeyframe[] = keyframes.map((frame, index) => {
      if (index !== selectedIndex) return frame;
      return field === "fov_degrees"
        ? { ...frame, fov_degrees: value, focal_length_mm: focalLengthFromFov(value) }
        : { ...frame, focus_distance_m: value };
    });
    applyDraft(next);
    setError("");
  }

  async function saveTrack() {
    setSaving(true);
    setError("");
    setNotice("");
    try {
      const sorted = sortCameraKeyframes(keyframes);
      const result = await api<CameraTrackRead>(root(projectId, takeId), {
        method: "PUT",
        body: JSON.stringify({ expected_revision: revision, keyframes: sorted }),
      });
      const normalized = sortCameraKeyframes(result.keyframes);
      setRevision(result.revision);
      setKeyframes(normalized);
      setSelectedIndex(current => Math.max(0, Math.min(current, normalized.length - 1)));
      setDirty(false);
      onTrackChange(normalized);
      setNotice(`Camera track revision ${result.revision} saved. The original take remains unchanged.`);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Could not save camera track.");
    } finally {
      setSaving(false);
    }
  }

  return <section className="camera-track-editor">
    <div className="camera-track-editor-heading">
      <div><div className="section-kicker">M3.2 · NON-DESTRUCTIVE CAMERA EDITING</div><h4><Camera size={14} /> Camera track · Rev {revision}</h4></div>
      <span>{keyframes.length} keyframes</span>
    </div>
    <p className="muted-note">Edit this take's camera path independently of actor performances. Changes preview in the live-set viewport and save as a new immutable camera-track revision.</p>
    {error && <div className="casting-alert error">{error}</div>}
    {notice && <div className="casting-alert success">{notice}</div>}
    {loading ? <p className="muted-note">Loading camera track…</p> : <>
      <div className="camera-track-keyframe-strip">
        {keyframes.map((frame, index) => <button
          key={`${frame.timestamp_ms}-${index}`}
          type="button"
          className={index === selectedIndex ? "selected" : ""}
          onClick={() => { setSelectedIndex(index); onSeek(frame.timestamp_ms); }}
        ><small>KEY {String(index + 1).padStart(2, "0")}</small><strong>{frame.timestamp_ms} ms</strong></button>)}
        {!keyframes.length && <span className="muted-note">No camera keyframes yet. Add one at the current playhead.</span>}
      </div>
      {selected && <div className="camera-track-keyframe-fields">
        <label>Time (ms)<input type="number" min="0" max={durationMs} step="1" value={selected.timestamp_ms} disabled={!editable} onChange={event => updateTimestamp(Number(event.target.value))}/></label>
        {([
          ["Position (m)", "position"],
          ["Look-at target (m)", "target"],
          ["Rotation (rad)", "rotation_euler"],
        ] as const).map(([label, field]) => <fieldset key={field}>
          <legend>{label}</legend>
          {(["X", "Y", "Z"] as const).map((axis, index) => <label key={axis}>{axis}<input type="number" step="0.01" value={selected[field][index]} disabled={!editable} onChange={event => updateVector(field, index, Number(event.target.value))}/></label>)}
        </fieldset>)}
        <label>Vertical FOV (°)<input type="number" min="0.1" max="178.9" step="0.1" value={selected.fov_degrees} disabled={!editable} onChange={event => updateOptic("fov_degrees", Number(event.target.value))}/></label>
        <label>Focus distance (m)<input type="number" min="0" step="0.01" value={selected.focus_distance_m} disabled={!editable} onChange={event => updateOptic("focus_distance_m", Number(event.target.value))}/></label>
        <label>Focal length (mm)<input type="number" value={selected.focal_length_mm.toFixed(2)} readOnly/></label>
      </div>}
      {editable && <div className="camera-track-editor-actions">
        <button type="button" className="secondary-button" disabled={saving} onClick={addAtPlayhead}><Plus size={12}/> Add at playhead</button>
        <button type="button" className="quiet-button" disabled={saving || !selected} onClick={removeSelected}><Trash2 size={12}/> Remove selected</button>
        <button type="button" className="quiet-button" disabled={saving} onClick={() => void loadTrack()}><RotateCcw size={12}/> Reload</button>
        <button type="button" className="primary-button" disabled={saving || !dirty} onClick={saveTrack}><Save size={12}/> Save revision</button>
      </div>}
      {!editable && <p className="muted-note">This camera track is read-only for your current project permissions.</p>}
    </>}
  </section>;
}
