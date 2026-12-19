import { useEffect, useMemo, useState } from "react";
import { AudioLines } from "lucide-react";
import PerformancePlaybackPanel from "./PerformancePlaybackPanel";
import type { SceneCastMember, SceneProductionAsset } from "./productionScene";

type Composition = {
  id: string; revision: number; scene_run_id: string; cast_member_instance_id: string;
  body_take_id: string; facial_take_id: string;
  body_offset_ms: number; facial_offset_ms: number;
  voice_asset_id: string | null; voice_offset_ms: number; voice_duration_ms: number;
  dialogue_text: string | null; label: string;
  timeline_start_ms: number; timeline_end_ms: number; duration_ms: number;
};
type Props = {
  projectId: string; sceneRunId: string;
  castMembers: SceneCastMember[]; productionAssets: SceneProductionAsset[];
};
export default function SceneTakePerformanceReview({ projectId, sceneRunId, castMembers, productionAssets }: Props) {
  const [compositions, setCompositions] = useState<Composition[]>([]);
  const [selectedId, setSelectedId] = useState("");
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState("");
  useEffect(() => {
    let alive = true;
    setLoading(true); setError(""); setCompositions([]); setSelectedId("");
    fetch(`/api/projects/${projectId}/performance-compositions`)
      .then(async response => {
        if (!response.ok) throw new Error(`Could not load synchronized performances (${response.status}).`);
        return response.json() as Promise<Composition[]>;
      })
      .then(rows => {
        if (!alive) return;
        const sceneRows = rows.filter(row => row.scene_run_id === sceneRunId);
        setCompositions(sceneRows);
        setSelectedId(sceneRows[0]?.id || "");
      })
      .catch(reason => { if (alive) setError(reason instanceof Error ? reason.message : "Could not load synchronized performances."); })
      .finally(() => { if (alive) setLoading(false); });
    return () => { alive = false; };
  }, [projectId, sceneRunId]);
  const composition = useMemo(() => compositions.find(item => item.id === selectedId) || null, [compositions, selectedId]);
  const castMember = castMembers.find(member => member.id === composition?.cast_member_instance_id) || null;
  if (loading) return <p className="muted-note">Loading synchronized performances…</p>;
  if (error) return <p className="error-note">{error}</p>;
  if (!compositions.length) return <p className="muted-note">No synchronized body, face and voice compositions have been saved for this scene yet. Create one in the Performance workspace to review the captured performance here.</p>;
  return <section className="scene-take-performance-review">
    <div className="casting-panel-heading">
      <div><div className="section-kicker">CAPTURED PERFORMANCE · BODY / FACE / VOICE</div><h4>Performance review</h4></div>
      <AudioLines size={17} />
    </div>
    <label className="production-select-label">Saved composition
      <select value={selectedId} onChange={event => setSelectedId(event.target.value)}>
        {compositions.map(item => {
          const character = castMembers.find(member => member.id === item.cast_member_instance_id);
          return <option key={item.id} value={item.id}>{[character?.character_name_snapshot || character?.character_name || "Character", character?.role_label_snapshot].filter(Boolean).join(" · ")} · {item.label} · r{item.revision}</option>;
        })}
      </select>
    </label>
    <PerformancePlaybackPanel projectId={projectId} composition={composition} castMember={castMember} productionAssets={productionAssets} />
  </section>;
}
