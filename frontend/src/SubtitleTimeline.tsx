import { FormEvent, useEffect, useState } from "react";
import { Captions, FileUp, Plus, Save, Trash2 } from "lucide-react";

type SubtitleCue = {
  id: string;
  sequence_id: string;
  cue_order: number;
  start_ms: number;
  end_ms: number;
  speaker: string;
  text: string;
};
type CueDraft = { start_ms: string; end_ms: string; speaker: string; text: string };
type Props = { projectId: string; sequenceId: string; editable: boolean };

async function api<T>(path: string, init?: RequestInit): Promise<T> {
  const response = await fetch(path, {
    ...init,
    credentials: "same-origin",
    headers: { "Content-Type": "application/json", ...(init?.headers || {}) },
  });
  if (!response.ok) {
    const body = await response.json().catch(() => null);
    throw new Error(body?.detail || `Subtitle request failed (${response.status})`);
  }
  if (response.status === 204) return undefined as T;
  return response.json() as Promise<T>;
}

function timestampMs(value: string): number {
  const match = value.trim().match(/^(\d{2}):(\d{2}):(\d{2})[,.](\d{3})$/);
  if (!match) throw new Error(`Invalid SRT timestamp: ${value}`);
  return (((Number(match[1]) * 60 + Number(match[2])) * 60 + Number(match[3])) * 1000) + Number(match[4]);
}

function parseSrt(contents: string): Array<{ start_ms: number; end_ms: number; text: string; speaker: string }> {
  return contents.replace(/^\uFEFF/, "").split(/\r?\n\s*\r?\n/).flatMap(block => {
    const lines = block.split(/\r?\n/).map(line => line.trimEnd()).filter(Boolean);
    const timeIndex = lines.findIndex(line => line.includes("-->"));
    if (timeIndex < 0) return [];
    const match = lines[timeIndex].match(/(\d{2}:\d{2}:\d{2}[,.]\d{3})\s+-->\s+(\d{2}:\d{2}:\d{2}[,.]\d{3})/);
    if (!match) return [];
    const start_ms = timestampMs(match[1]);
    const end_ms = timestampMs(match[2]);
    const text = lines.slice(timeIndex + 1).join("\n").trim();
    return text && end_ms > start_ms ? [{ start_ms, end_ms, text, speaker: "" }] : [];
  });
}

export default function SubtitleTimeline({ projectId, sequenceId, editable }: Props) {
  const [cues, setCues] = useState<SubtitleCue[]>([]);
  const [drafts, setDrafts] = useState<Record<string, CueDraft>>({});
  const [startMs, setStartMs] = useState("0");
  const [endMs, setEndMs] = useState("2500");
  const [speaker, setSpeaker] = useState("");
  const [text, setText] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const [notice, setNotice] = useState("");
  const path = `/api/projects/${projectId}/edit-sequences/${sequenceId}/subtitles`;

  async function refresh() {
    const rows = await api<SubtitleCue[]>(path);
    setCues(rows);
    setDrafts(Object.fromEntries(rows.map(cue => [cue.id, {
      start_ms: String(cue.start_ms), end_ms: String(cue.end_ms), speaker: cue.speaker, text: cue.text,
    }])));
    window.dispatchEvent(new CustomEvent("storyforge:subtitles-updated", { detail: { sequenceId } }));
  }

  useEffect(() => {
    let alive = true;
    setCues([]); setDrafts({}); setError(""); setNotice("");
    api<SubtitleCue[]>(path).then(rows => {
      if (!alive) return;
      setCues(rows);
      setDrafts(Object.fromEntries(rows.map(cue => [cue.id, {
        start_ms: String(cue.start_ms), end_ms: String(cue.end_ms), speaker: cue.speaker, text: cue.text,
      }])));
    }).catch(err => { if (alive) setError(err instanceof Error ? err.message : "Could not load subtitles."); });
    return () => { alive = false; };
  }, [projectId, sequenceId]);

  async function addCue(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    if (!text.trim()) return;
    setBusy(true); setError(""); setNotice("");
    try {
      await api<SubtitleCue>(path, { method: "POST", body: JSON.stringify({
        start_ms: Number(startMs), end_ms: Number(endMs), speaker: speaker.trim(), text: text.trim(),
      }) });
      await refresh();
      setText(""); setSpeaker("");
      setNotice("Subtitle cue added to the Final Cut.");
    } catch (err) { setError(err instanceof Error ? err.message : "Could not add subtitle."); }
    finally { setBusy(false); }
  }

  async function saveCue(cue: SubtitleCue) {
    const draft = drafts[cue.id];
    if (!draft) return;
    setBusy(true); setError(""); setNotice("");
    try {
      await api<SubtitleCue>(`${path}/${cue.id}`, { method: "PATCH", body: JSON.stringify({
        start_ms: Number(draft.start_ms), end_ms: Number(draft.end_ms),
        speaker: draft.speaker, text: draft.text,
      }) });
      await refresh();
      setNotice("Subtitle cue updated.");
    } catch (err) { setError(err instanceof Error ? err.message : "Could not update subtitle."); }
    finally { setBusy(false); }
  }

  async function deleteCue(cue: SubtitleCue) {
    setBusy(true); setError(""); setNotice("");
    try {
      await api<void>(`${path}/${cue.id}`, { method: "DELETE" });
      await refresh();
      setNotice("Subtitle cue removed.");
    } catch (err) { setError(err instanceof Error ? err.message : "Could not remove subtitle."); }
    finally { setBusy(false); }
  }

  async function importSrt(event: FormEvent<HTMLInputElement>) {
    const input = event.currentTarget;
    const file = input.files?.[0];
    if (!file) return;
    setBusy(true); setError(""); setNotice("");
    try {
      const parsed = parseSrt(await file.text());
      if (!parsed.length) throw new Error("No valid SRT subtitle cues were found.");
      await api<SubtitleCue[]>(`${path}/import`, { method: "POST", body: JSON.stringify(parsed) });
      await refresh();
      setNotice(`Imported ${parsed.length} subtitle cues from ${file.name}.`);
    } catch (err) { setError(err instanceof Error ? err.message : "SRT import failed."); }
    finally { setBusy(false); input.value = ""; }
  }

  return <section className="subtitle-timeline">
    <div className="audio-timeline-heading">
      <div><div className="section-kicker">M5 · DIALOGUE & CAPTIONS</div><h4>Subtitle track</h4></div>
      <Captions size={18} />
    </div>
    <p className="muted-note">Timed captions are burned into the final MP4. Import an SRT file or add dialogue cues manually. Subtitle timing uses the Final Cut timeline in milliseconds.</p>
    {error && <p className="production-error">{error}</p>}
    {notice && <p className="production-notice">{notice}</p>}
    {editable && <div className="subtitle-import-row">
      <label className="secondary-button"><FileUp size={13} /> Import SRT
        <input type="file" accept=".srt,text/plain" disabled={busy} onChange={event => void importSrt(event)} />
      </label>
    </div>}
    {editable && <form className="subtitle-cue-form" onSubmit={addCue}>
      <label>Start (ms)<input type="number" min="0" value={startMs} onChange={event => setStartMs(event.target.value)} /></label>
      <label>End (ms)<input type="number" min="1" value={endMs} onChange={event => setEndMs(event.target.value)} /></label>
      <label>Speaker (optional)<input value={speaker} onChange={event => setSpeaker(event.target.value)} placeholder="Character name" /></label>
      <label className="subtitle-text-field">Caption<input value={text} onChange={event => setText(event.target.value)} maxLength={2000} placeholder="Dialogue or subtitle text" /></label>
      <button className="secondary-button" disabled={busy || !text.trim()}><Plus size={13} /> Add cue</button>
    </form>}
    <div className="subtitle-cue-list">
      {cues.map(cue => {
        const draft = drafts[cue.id] || { start_ms: String(cue.start_ms), end_ms: String(cue.end_ms), speaker: cue.speaker, text: cue.text };
        return <article className="subtitle-cue-row" key={cue.id}>
          <div className="subtitle-cue-index">{String(cue.cue_order).padStart(2, "0")}</div>
          {editable ? <div className="subtitle-cue-fields">
            <label>Start ms<input type="number" min="0" value={draft.start_ms} onChange={event => setDrafts(rows => ({ ...rows, [cue.id]: { ...draft, start_ms: event.target.value } }))} /></label>
            <label>End ms<input type="number" min="1" value={draft.end_ms} onChange={event => setDrafts(rows => ({ ...rows, [cue.id]: { ...draft, end_ms: event.target.value } }))} /></label>
            <label>Speaker<input value={draft.speaker} onChange={event => setDrafts(rows => ({ ...rows, [cue.id]: { ...draft, speaker: event.target.value } }))} /></label>
            <label className="subtitle-text-field">Caption<input value={draft.text} onChange={event => setDrafts(rows => ({ ...rows, [cue.id]: { ...draft, text: event.target.value } }))} /></label>
            <button type="button" className="secondary-button" disabled={busy} onClick={() => void saveCue(cue)}><Save size={12} /> Save</button>
            <button type="button" className="quiet-button" disabled={busy} aria-label="Delete subtitle cue" onClick={() => void deleteCue(cue)}><Trash2 size={13} /></button>
          </div> : <div><small>{cue.start_ms}–{cue.end_ms} ms</small><p>{cue.speaker && <strong>{cue.speaker}: </strong>}{cue.text}</p></div>}
        </article>;
      })}
      {!cues.length && <p className="muted-note">No subtitle cues yet. Import an SRT file or add the first dialogue caption.</p>}
    </div>
  </section>;
}
