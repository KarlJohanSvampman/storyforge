import { FormEvent, useEffect, useState } from "react";
import { Clapperboard, Plus, Save, Trash2 } from "lucide-react";

type TitleCard = {
  id: string; sequence_id: string; start_ms: number; end_ms: number;
  kind: "opening" | "intertitle" | "closing"; title: string; subtitle: string;
  style: "cinematic" | "minimal" | "credits"; background_color: string; text_color: string;
};
type Draft = Omit<TitleCard, "id" | "sequence_id">;
type Props = { projectId: string; sequenceId: string; editable: boolean };

async function api<T>(path: string, init?: RequestInit): Promise<T> {
  const response = await fetch(path, {
    ...init, credentials: "same-origin",
    headers: { "Content-Type": "application/json", ...(init?.headers || {}) },
  });
  if (!response.ok) {
    const body = await response.json().catch(() => null);
    throw new Error(body?.detail || `Title card request failed (${response.status})`);
  }
  if (response.status === 204) return undefined as T;
  return response.json() as Promise<T>;
}
const emptyDraft: Draft = {
  start_ms: 0, end_ms: 5000, kind: "intertitle", title: "", subtitle: "",
  style: "cinematic", background_color: "#08090d", text_color: "#ffffff",
};

export default function TitleCardTimeline({ projectId, sequenceId, editable }: Props) {
  const [cards, setCards] = useState<TitleCard[]>([]);
  const [drafts, setDrafts] = useState<Record<string, Draft>>({});
  const [draft, setDraft] = useState<Draft>(emptyDraft);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const [notice, setNotice] = useState("");
  const path = `/api/projects/${projectId}/edit-sequences/${sequenceId}/title-cards`;

  async function refresh() {
    const rows = await api<TitleCard[]>(path);
    setCards(rows);
    setDrafts(Object.fromEntries(rows.map(row => [row.id, {
      start_ms: row.start_ms, end_ms: row.end_ms, kind: row.kind, title: row.title,
      subtitle: row.subtitle, style: row.style, background_color: row.background_color,
      text_color: row.text_color,
    }])));
    window.dispatchEvent(new CustomEvent("storyforge:title-cards-updated", { detail: { sequenceId } }));
  }
  useEffect(() => {
    let alive = true;
    setCards([]); setDrafts({}); setError(""); setNotice("");
    api<TitleCard[]>(path).then(rows => {
      if (!alive) return;
      setCards(rows);
      setDrafts(Object.fromEntries(rows.map(row => [row.id, {
        start_ms: row.start_ms, end_ms: row.end_ms, kind: row.kind, title: row.title,
        subtitle: row.subtitle, style: row.style, background_color: row.background_color,
        text_color: row.text_color,
      }])));
    }).catch(err => { if (alive) setError(err instanceof Error ? err.message : "Could not load title cards."); });
    return () => { alive = false; };
  }, [projectId, sequenceId]);

  async function addCard(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    if (!draft.title.trim()) return;
    setBusy(true); setError(""); setNotice("");
    try {
      await api<TitleCard>(path, { method: "POST", body: JSON.stringify(draft) });
      await refresh();
      setDraft({ ...emptyDraft, start_ms: draft.end_ms, end_ms: draft.end_ms + 5000, kind: "intertitle" });
      setNotice("Title card added to the Final Cut.");
    } catch (err) { setError(err instanceof Error ? err.message : "Could not add title card."); }
    finally { setBusy(false); }
  }
  async function saveCard(card: TitleCard) {
    const value = drafts[card.id];
    if (!value) return;
    setBusy(true); setError(""); setNotice("");
    try {
      await api<TitleCard>(`${path}/${card.id}`, { method: "PATCH", body: JSON.stringify(value) });
      await refresh();
      setNotice("Title card updated.");
    } catch (err) { setError(err instanceof Error ? err.message : "Could not update title card."); }
    finally { setBusy(false); }
  }
  async function deleteCard(card: TitleCard) {
    setBusy(true); setError(""); setNotice("");
    try {
      await api<void>(`${path}/${card.id}`, { method: "DELETE" });
      await refresh();
      setNotice("Title card removed.");
    } catch (err) { setError(err instanceof Error ? err.message : "Could not remove title card."); }
    finally { setBusy(false); }
  }
  const updateDraft = (id: string, key: keyof Draft, value: string | number) =>
    setDrafts(rows => ({ ...rows, [id]: { ...rows[id], [key]: value } }));

  return <section className="title-card-timeline">
    <div className="audio-timeline-heading">
      <div><div className="section-kicker">M5 · TITLES & CREDITS</div><h4>Title cards and credits</h4></div>
      <Clapperboard size={18} />
    </div>
    <p className="muted-note">Add independent full-frame title cards anywhere on the Final Cut timeline. Opening titles, intertitles and closing credits are rendered over the footage timeline without changing source clips.</p>
    {error && <p className="production-error">{error}</p>}
    {notice && <p className="production-notice">{notice}</p>}
    {editable && <form className="title-card-form" onSubmit={addCard}>
      <label>Start ms<input type="number" min="0" value={draft.start_ms} onChange={e => setDraft(v => ({ ...v, start_ms: Number(e.target.value) }))} /></label>
      <label>End ms<input type="number" min="1" value={draft.end_ms} onChange={e => setDraft(v => ({ ...v, end_ms: Number(e.target.value) }))} /></label>
      <label>Card type<select value={draft.kind} onChange={e => setDraft(v => ({ ...v, kind: e.target.value as Draft["kind"] }))}>
        <option value="opening">Opening title</option><option value="intertitle">Intertitle</option><option value="closing">Closing credits</option>
      </select></label>
      <label>Style<select value={draft.style} onChange={e => setDraft(v => ({ ...v, style: e.target.value as Draft["style"] }))}>
        <option value="cinematic">Cinematic</option><option value="minimal">Minimal</option><option value="credits">Credits</option>
      </select></label>
      <label className="title-card-wide">Title<input maxLength={240} value={draft.title} onChange={e => setDraft(v => ({ ...v, title: e.target.value }))} placeholder="Film title or credit heading" /></label>
      <label className="title-card-wide">Subtitle / credit line<input maxLength={500} value={draft.subtitle} onChange={e => setDraft(v => ({ ...v, subtitle: e.target.value }))} placeholder="Optional second line" /></label>
      <label>Background<input type="color" value={draft.background_color} onChange={e => setDraft(v => ({ ...v, background_color: e.target.value }))} /></label>
      <label>Text colour<input type="color" value={draft.text_color} onChange={e => setDraft(v => ({ ...v, text_color: e.target.value }))} /></label>
      <button className="secondary-button" disabled={busy || !draft.title.trim()}><Plus size={13} /> Add title card</button>
    </form>}
    <div className="title-card-list">
      {cards.map(card => {
        const value = drafts[card.id] || card;
        return <article className="title-card-row" key={card.id}>
          <div className="title-card-preview" style={{ background: value.background_color, color: value.text_color }}>
            <strong>{value.title || "Untitled"}</strong>{value.subtitle && <span>{value.subtitle}</span>}
          </div>
          {editable ? <div className="title-card-fields">
            <label>Start ms<input type="number" min="0" value={value.start_ms} onChange={e => updateDraft(card.id, "start_ms", Number(e.target.value))} /></label>
            <label>End ms<input type="number" min="1" value={value.end_ms} onChange={e => updateDraft(card.id, "end_ms", Number(e.target.value))} /></label>
            <label>Type<select value={value.kind} onChange={e => updateDraft(card.id, "kind", e.target.value)}><option value="opening">Opening</option><option value="intertitle">Intertitle</option><option value="closing">Closing</option></select></label>
            <label>Style<select value={value.style} onChange={e => updateDraft(card.id, "style", e.target.value)}><option value="cinematic">Cinematic</option><option value="minimal">Minimal</option><option value="credits">Credits</option></select></label>
            <label className="title-card-wide">Title<input maxLength={240} value={value.title} onChange={e => updateDraft(card.id, "title", e.target.value)} /></label>
            <label className="title-card-wide">Subtitle<input maxLength={500} value={value.subtitle} onChange={e => updateDraft(card.id, "subtitle", e.target.value)} /></label>
            <label>Background<input type="color" value={value.background_color} onChange={e => updateDraft(card.id, "background_color", e.target.value)} /></label>
            <label>Text colour<input type="color" value={value.text_color} onChange={e => updateDraft(card.id, "text_color", e.target.value)} /></label>
            <div className="title-card-actions">
              <button type="button" className="secondary-button" disabled={busy} onClick={() => void saveCard(card)}><Save size={13} /> Save</button>
              <button type="button" className="quiet-button" disabled={busy} onClick={() => void deleteCard(card)}><Trash2 size={13} /> Remove</button>
            </div>
          </div> : <div><strong>{card.title}</strong><p>{card.start_ms}–{card.end_ms} ms · {card.kind}</p></div>}
        </article>;
      })}
      {!cards.length && <p className="muted-note">No title cards yet.</p>}
    </div>
  </section>;
}
