import { useMemo, useRef, useState, type PointerEvent } from "react";

type ElementRecord = { id: string; name: string; type: string; description?: string; scale?: string };
type PlacedElement = { id: string; catalog_element_id: string; name: string; x: number; y: number; width: number; height: number; rotation: number };
type Layout = { width?: number; height?: number; units?: string; elements?: PlacedElement[] };
type Props = { elementsJson: string; layoutJson: string; onElementsChange: (value: string) => void; onLayoutChange: (value: string) => void };

function readArray(value: string): ElementRecord[] { try { const parsed = JSON.parse(value || "[]"); return Array.isArray(parsed) ? parsed : []; } catch { return []; } }
function readLayout(value: string): Layout { try { const parsed = JSON.parse(value || "{}"); return parsed && typeof parsed === "object" ? parsed : {}; } catch { return {}; } }
const makeId = () => `env-${Date.now().toString(36)}-${Math.random().toString(36).slice(2, 7)}`;

export default function EnvironmentLayoutEditor({ elementsJson, layoutJson, onElementsChange, onLayoutChange }: Props) {
  const catalog = useMemo(() => readArray(elementsJson), [elementsJson]);
  const layout = useMemo(() => readLayout(layoutJson), [layoutJson]);
  const placed = layout.elements || [];
  const [selectedId, setSelectedId] = useState<string | null>(null);
  const drag = useRef<{ id: string; pointerId: number; startX: number; startY: number; originX: number; originY: number } | null>(null);
  const selected = placed.find(item => item.id === selectedId) || null;
  const updateLayout = (next: Layout) => onLayoutChange(JSON.stringify({ width: 100, height: 70, units: "relative", ...layout, ...next }, null, 2));
  const updatePlaced = (id: string, patch: Partial<PlacedElement>) => updateLayout({ ...layout, elements: placed.map(item => item.id === id ? { ...item, ...patch } : item) });
  const addElement = (type: string) => {
    const id = makeId();
    const name = type === "furniture" ? "Furniture" : type === "building" ? "Building" : type === "sign" ? "Sign" : type === "entrance" ? "Entrance" : "Set piece";
    const record = { id, name, type, description: "", scale: "human" };
    const placement = { id: makeId(), catalog_element_id: id, name, x: 45, y: 40, width: type === "building" ? 22 : 12, height: type === "building" ? 16 : 10, rotation: 0 };
    onElementsChange(JSON.stringify([...catalog, record], null, 2));
    updateLayout({ ...layout, elements: [...placed, placement] });
    setSelectedId(placement.id);
  };
  const renameSelected = (name: string) => {
    if (!selected) return;
    updatePlaced(selected.id, { name });
    onElementsChange(JSON.stringify(catalog.map(item => item.id === selected.catalog_element_id ? { ...item, name } : item), null, 2));
  };
  const removeSelected = () => {
    if (!selected) return;
    updateLayout({ ...layout, elements: placed.filter(item => item.id !== selected.id) });
    onElementsChange(JSON.stringify(catalog.filter(item => item.id !== selected.catalog_element_id), null, 2));
    setSelectedId(null);
  };
  const onPointerMove = (event: PointerEvent<SVGSVGElement>) => {
    if (!drag.current || drag.current.pointerId !== event.pointerId) return;
    const rect = event.currentTarget.getBoundingClientRect();
    const dx = (event.clientX - drag.current.startX) / rect.width * 100;
    const dy = (event.clientY - drag.current.startY) / rect.height * 70;
    updatePlaced(drag.current.id, { x: Math.max(0, Math.min(100, drag.current.originX + dx)), y: Math.max(0, Math.min(70, drag.current.originY + dy)) });
  };
  return <section className="environment-layout-editor">
    <style>{`.environment-layout-editor{display:grid;gap:12px;margin:14px 0}.environment-layout-toolbar{display:flex;justify-content:space-between;gap:12px;align-items:flex-start;flex-wrap:wrap}.environment-layout-toolbar small{display:block;color:var(--muted,#888);margin-top:4px}.environment-layout-add{display:flex;gap:6px;flex-wrap:wrap}.environment-layout-add button{border:1px solid var(--border,#555);border-radius:7px;padding:6px 9px;background:transparent;color:inherit;cursor:pointer;text-transform:capitalize}.environment-layout-canvas-wrap{width:100%;border:1px solid var(--border,#555);border-radius:10px;overflow:hidden;background:var(--surface-2,#17191d);touch-action:none}.environment-layout-canvas{display:block;width:100%;height:auto;max-height:520px;touch-action:none;color:var(--muted,#888)}.environment-layout-shape{fill:var(--surface-3,#454b55);stroke:var(--border,#9aa0aa);stroke-width:2;cursor:grab}.environment-layout-shape.selected{fill:var(--accent-soft,#596a83);stroke:var(--accent,#8daeff);stroke-width:4}.environment-layout-label{font-size:20px;fill:currentColor;pointer-events:none}.environment-layout-properties{display:flex;gap:10px;align-items:end;flex-wrap:wrap;padding:10px;border:1px solid var(--border,#555);border-radius:9px}.environment-layout-properties>strong{align-self:center;margin-right:auto}.environment-layout-properties label{display:grid;gap:4px;font-size:12px}.environment-layout-properties input{width:76px;padding:6px;border:1px solid var(--border,#555);border-radius:6px;background:transparent;color:inherit}.environment-layout-catalog{display:flex;gap:8px;align-items:center;flex-wrap:wrap;font-size:12px}.environment-layout-catalog span{padding:4px 8px;border:1px solid var(--border,#555);border-radius:6px}.environment-layout-catalog small{color:var(--muted,#888)}`}</style>
    <div className="environment-layout-toolbar">
      <div><strong>Top-down environment layout</strong><small>Drag elements to position them. Select an item to edit its size and rotation.</small></div>
      <div className="environment-layout-add">
        {["building", "furniture", "sign", "entrance", "prop"].map(type => <button type="button" key={type} onClick={() => addElement(type)}>+ {type}</button>)}
      </div>
    </div>
    <div className="environment-layout-canvas-wrap">
      <svg viewBox="0 0 1000 700" role="img" aria-label="Interactive top-down environment layout" onPointerMove={onPointerMove} onPointerUp={() => { drag.current = null; }} onPointerCancel={() => { drag.current = null; }} className="environment-layout-canvas">
        <defs><pattern id="environment-grid" width="50" height="50" patternUnits="userSpaceOnUse"><path d="M 50 0 L 0 0 0 50" fill="none" stroke="currentColor" opacity=".12" strokeWidth="1"/></pattern></defs>
        <rect x="0" y="0" width="1000" height="700" fill="url(#environment-grid)" />
        {placed.map(item => <g key={item.id} transform={`translate(${item.x * 10} ${item.y * 10}) rotate(${item.rotation || 0} ${(item.width || 10) * 5} ${(item.height || 8) * 5})`} onPointerDown={event => { event.stopPropagation(); event.currentTarget.ownerSVGElement?.setPointerCapture(event.pointerId); setSelectedId(item.id); drag.current = { id: item.id, pointerId: event.pointerId, startX: event.clientX, startY: event.clientY, originX: item.x, originY: item.y }; }}>
          <rect x="0" y="0" width={(item.width || 10) * 10} height={(item.height || 8) * 10} rx="8" className={selectedId === item.id ? "environment-layout-shape selected" : "environment-layout-shape"} />
          <text x={(item.width || 10) * 5} y={(item.height || 8) * 5 + 5} textAnchor="middle" className="environment-layout-label">{item.name}</text>
        </g>)}
      </svg>
    </div>
    {selected && <div className="environment-layout-properties">
      <label>Name <input type="text" value={selected.name} onChange={event => renameSelected(event.target.value)} /></label>
      <label>Width <input type="number" min="2" max="60" value={selected.width} onChange={event => updatePlaced(selected.id, { width: Number(event.target.value) })} /></label>
      <label>Depth <input type="number" min="2" max="60" value={selected.height} onChange={event => updatePlaced(selected.id, { height: Number(event.target.value) })} /></label>
      <label>Rotation <input type="number" min="-180" max="180" value={selected.rotation || 0} onChange={event => updatePlaced(selected.id, { rotation: Number(event.target.value) })} /></label>
      <button type="button" className="quiet-button danger-button" onClick={removeSelected}>Remove from layout</button>
    </div>}
    <div className="environment-layout-catalog"><strong>Environment catalog</strong>{catalog.length ? catalog.map(item => <span key={item.id}>{item.name} <small>({item.type})</small></span>) : <small>No elements yet. Add one above to begin.</small>}</div>
  </section>;
}
