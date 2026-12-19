import { useEffect, useMemo, useState } from "react";
import { AudioLines, Link2, RefreshCw, Save } from "lucide-react";
import VoiceBooth from "./VoiceBooth";
import type { SceneCastMember, SceneProductionAsset } from "./productionScene";
import PerformancePlaybackPanel from "./PerformancePlaybackPanel";
import MultiCharacterPerformancePanel from "./MultiCharacterPerformancePanel";
import { calculateTimelineBounds } from "./performanceSync.ts";

type CaptureTake = { id:string; scene_run_id:string; cast_member_instance_id:string|null; take_number?:number; title:string; status:string; duration_ms:number|null; sample_count:number };
type FacialTake = { id:string; scene_run_id:string; cast_member_instance_id:string; title:string; status:string; duration_ms:number|null; sample_count:number };
type VoiceAsset = { id:string; title:string; content_type:string; duration_ms:number|null; status:string };
type DialogueLine = {id:string;element_order:number;content:string;character_id:string|null;character_name_snapshot:string|null;script_revision_number:number};
type Composition = { id:string; revision_id:string; revision:number; scene_run_id:string; cast_member_instance_id:string; body_take_id:string; facial_take_id:string; body_offset_ms:number; facial_offset_ms:number; voice_asset_id:string|null; voice_offset_ms:number; dialogue_element_id:string|null; dialogue_text:string|null; dialogue_character_name:string|null; dialogue_script_revision:number|null; voice_title:string|null; voice_duration_ms:number; label:string; body_duration_ms:number; facial_duration_ms:number; timeline_start_ms:number; timeline_end_ms:number; duration_ms:number; alignment:{clock:string;rule:string} };
type Props={projectId:string;sceneRunId:string;castMembers:SceneCastMember[];productionAssets:SceneProductionAsset[];editable:boolean;selectedCastMemberId?:string;onSelectedCastMemberChange?:(id:string)=>void};
async function request<T>(url:string,init?:RequestInit):Promise<T>{const response=await fetch(url,{...init,headers:{"Content-Type":"application/json",...(init?.headers||{})}});const data=await response.json().catch(()=>null);if(!response.ok)throw new Error(data?.detail?.message||data?.detail||`Request failed (${response.status})`);return data as T}
const root=(projectId:string)=>`/api/projects/${projectId}`;
const ms=(value:number|null|undefined)=>value==null?"—":`${(value/1000).toFixed(2)} s`;

export default function PerformanceComposer({projectId,sceneRunId,castMembers,productionAssets,editable,selectedCastMemberId,onSelectedCastMemberChange}:Props){
 const [bodyTakes,setBodyTakes]=useState<CaptureTake[]>([]),[faceTakes,setFaceTakes]=useState<FacialTake[]>([]),[voiceAssets,setVoiceAssets]=useState<VoiceAsset[]>([]);
 const [compositions,setCompositions]=useState<Composition[]>([]),castId=selectedCastMemberId??castMembers[0]?.id??"";
 const [dialogueLines,setDialogueLines]=useState<DialogueLine[]>([]),[dialogueElementId,setDialogueElementId]=useState("");
 const [bodyId,setBodyId]=useState(""),[faceId,setFaceId]=useState(""),[voiceAssetId,setVoiceAssetId]=useState(""),[bodyOffset,setBodyOffset]=useState("0"),[faceOffset,setFaceOffset]=useState("0"),[voiceOffset,setVoiceOffset]=useState("0");
 const [label,setLabel]=useState("Synchronized performance"),[editing,setEditing]=useState<Composition|null>(null),[playbackId,setPlaybackId]=useState("");
 const [busy,setBusy]=useState(false),[error,setError]=useState(""),[notice,setNotice]=useState("");
 const refresh=async()=>{
  const [b,f,c,v]=await Promise.all([
   request<CaptureTake[]>(`${root(projectId)}/capture-takes`),
   request<FacialTake[]>(`${root(projectId)}/facial-takes`),
   request<Composition[]>(`${root(projectId)}/performance-compositions`),
   request<VoiceAsset[]>(`${root(projectId)}/production/media`)
  ]);
  setBodyTakes(b.filter(t=>t.scene_run_id===sceneRunId&&["finalized","selected"].includes(t.status)));
  setFaceTakes(f.filter(t=>t.scene_run_id===sceneRunId&&t.status==="finalized"));
  setCompositions(c.filter(t=>t.scene_run_id===sceneRunId));
  setVoiceAssets(v.filter(asset=>asset.status==="active"&&asset.content_type.startsWith("audio/")&&asset.duration_ms!==null&&asset.duration_ms>0));
 };
 useEffect(()=>{let alive=true;Promise.all([
  request<CaptureTake[]>(`${root(projectId)}/capture-takes`),
  request<FacialTake[]>(`${root(projectId)}/facial-takes`),
  request<Composition[]>(`${root(projectId)}/performance-compositions`),
  request<VoiceAsset[]>(`${root(projectId)}/production/media`)
 ]).then(([b,f,c,v])=>{if(!alive)return;setBodyTakes(b.filter(t=>t.scene_run_id===sceneRunId&&["finalized","selected"].includes(t.status)));setFaceTakes(f.filter(t=>t.scene_run_id===sceneRunId&&t.status==="finalized"));setCompositions(c.filter(t=>t.scene_run_id===sceneRunId));setVoiceAssets(v.filter(asset=>asset.status==="active"&&asset.content_type.startsWith("audio/")&&asset.duration_ms!==null&&asset.duration_ms>0))}).catch(e=>{if(alive)setError(e instanceof Error?e.message:"Could not load performance takes")});return()=>{alive=false}},[projectId,sceneRunId]);
 useEffect(()=>{let alive=true;Promise.all([
  request<{scene_id:string}>(`${root(projectId)}/scene-runs/${sceneRunId}`),
  request<any>(`${root(projectId)}/storyboard`)
 ]).then(([run,storyboard])=>{if(!alive)return;const scene=storyboard?.scenes?.find((item:any)=>item.id===run.scene_id);const latest=[...(scene?.script_versions||[])].sort((a:any,b:any)=>b.revision_number-a.revision_number)[0];setDialogueLines((latest?.elements||[]).filter((item:any)=>item.element_type==="dialogue").map((item:any)=>({...item,script_revision_number:latest.revision_number}))) }).catch(e=>{if(alive)setError(e instanceof Error?e.message:"Could not load scene dialogue")});return()=>{alive=false}},[projectId,sceneRunId]);

 const bodies=useMemo(()=>bodyTakes.filter(t=>t.cast_member_instance_id===castId),[bodyTakes,castId]);
 const faces=useMemo(()=>faceTakes.filter(t=>t.cast_member_instance_id===castId),[faceTakes,castId]);
 useEffect(()=>{setBodyId(v=>bodies.some(t=>t.id===v)?v:bodies[0]?.id||"");setFaceId(v=>faces.some(t=>t.id===v)?v:faces[0]?.id||"")},[bodies,faces]);
 const selectedBody=bodies.find(t=>t.id===bodyId),selectedFace=faces.find(t=>t.id===faceId),selectedVoice=voiceAssets.find(asset=>asset.id===voiceAssetId);
 const selectedCast=castMembers.find(member=>member.id===castId);
 const characterDialogueLines=dialogueLines.filter(line=>line.character_id===selectedCast?.character_id);
 const playbackComposition=compositions.find(item=>item.id===playbackId)||compositions[0]||null;
 const playbackCast=castMembers.find(item=>item.id===playbackComposition?.cast_member_instance_id)||null;
 useEffect(()=>{setPlaybackId(v=>compositions.some(item=>item.id===v)?v:compositions[0]?.id||"")},[compositions]);
 const bodyOffsetValue=Number(bodyOffset),faceOffsetValue=Number(faceOffset),voiceOffsetValue=Number(voiceOffset);
 const offsetsValid=[bodyOffsetValue,faceOffsetValue,voiceOffsetValue].every(Number.isFinite);
 const bounds=calculateTimelineBounds(selectedBody?.duration_ms||0,selectedFace?.duration_ms||0,{body:offsetsValid?bodyOffsetValue:0,face:offsetsValid?faceOffsetValue:0,...(voiceAssetId?{voice:offsetsValid?voiceOffsetValue:0}:{})},voiceAssetId?(selectedVoice?.duration_ms||0):0),duration=bounds.durationMs;
 async function save(){
  if(!castId||!bodyId||!faceId)return;
  setBusy(true);setError("");setNotice("");
  const payload={body_take_id:bodyId,facial_take_id:faceId,body_offset_ms:Number(bodyOffset),facial_offset_ms:Number(faceOffset),voice_asset_id:voiceAssetId||null,voice_offset_ms:Number(voiceOffset),dialogue_element_id:dialogueElementId||null,label};
  try{
   if(editing)await request(`${root(projectId)}/performance-compositions/${editing.id}/revisions`,{method:"POST",body:JSON.stringify({expected_revision:editing.revision,...payload})});
   else await request(`${root(projectId)}/performance-compositions`,{method:"POST",body:JSON.stringify({scene_run_id:sceneRunId,cast_member_instance_id:castId,...payload})});
   await refresh();setEditing(null);setNotice("A new immutable composition revision has been saved.");
  }catch(e){setError(e instanceof Error?e.message:"Could not save composition")}
  finally{setBusy(false)}
 }
 function edit(item:Composition){setEditing(item);onSelectedCastMemberChange?.(item.cast_member_instance_id);setBodyId(item.body_take_id);setFaceId(item.facial_take_id);setVoiceAssetId(item.voice_asset_id||"");setDialogueElementId(item.dialogue_element_id||"");setBodyOffset(String(item.body_offset_ms));setFaceOffset(String(item.facial_offset_ms));setVoiceOffset(String(item.voice_offset_ms||0));setLabel(item.label)}
 return <section className="production-panel performance-composer">
  <div className="casting-panel-heading"><div><div className="section-kicker">M2.3.15 · PERFORMANCE COMPOSER</div><h3>Synchronize body, face & voice</h3></div><AudioLines size={18}/></div>
  <p className="muted-note">Choose a character and their finalized body and face takes. Add voice or dialogue only when needed; timing controls stay out of the way until you want to fine-tune synchronization.</p>
  <div className="performance-composer-grid performance-composer-primary">
   <label>Character<select value={castId} onChange={e=>{onSelectedCastMemberChange?.(e.target.value);setEditing(null)}}>{castMembers.map(c=><option key={c.id} value={c.id}>{c.character_name_snapshot||c.character_name||"Character"}{c.role_label_snapshot ? ` · ${c.role_label_snapshot}` : ""}</option>)}</select></label>
   <label>Body take<select value={bodyId} onChange={e=>setBodyId(e.target.value)}><option value="">Choose finalized body take…</option>{bodies.map(t=><option key={t.id} value={t.id}>{t.title} · {ms(t.duration_ms)}</option>)}</select></label>
   <label>Facial take<select value={faceId} onChange={e=>setFaceId(e.target.value)}><option value="">Choose finalized facial take…</option>{faces.map(t=><option key={t.id} value={t.id}>{t.title} · {ms(t.duration_ms)}</option>)}</select></label>
  </div>
  <details className="production-tool-disclosure performance-optional-section">
   <summary><strong>Voice & dialogue</strong><span>Add a voice recording or link a line from the current screenplay revision.</span></summary>
   <div className="performance-optional-content">
  <VoiceBooth projectId={projectId} editable={editable} characterLabel={castMembers.find(member=>member.id===castId)?.character_name_snapshot||castMembers.find(member=>member.id===castId)?.character_name||"selected character"} onSaved={asset=>{setVoiceAssets(current=>[asset,...current.filter(item=>item.id!==asset.id)]);setVoiceAssetId(asset.id);setNotice("Voice recording linked. Set its scene offset and save the synchronized composition.");}}/>
    <div className="performance-composer-grid">
   <label>Screenplay dialogue line (optional)<select value={dialogueElementId} onChange={e=>setDialogueElementId(e.target.value)}><option value="">No screenplay line linked</option>{characterDialogueLines.map(line=><option key={line.id} value={line.id}>{line.character_name_snapshot||"Character"} · {line.content.slice(0,90)} · Script r{line.script_revision_number}</option>)}</select></label>
   <label>Voice recording (optional)<select value={voiceAssetId} onChange={e=>setVoiceAssetId(e.target.value)}><option value="">No voice recording linked</option>{voiceAssets.map(asset=><option key={asset.id} value={asset.id}>{asset.title} · {ms(asset.duration_ms)}</option>)}</select></label>
    </div>
   </div>
  </details>
  <details className="production-tool-disclosure performance-optional-section">
   <summary><strong>Timing & alignment</strong><span>Adjust channel offsets or give this composition a descriptive name.</span></summary>
   <div className="performance-optional-content">
    <div className="performance-composer-grid">
   <label>Body offset (ms)<input type="number" step="10" min="-3600000" max="3600000" value={bodyOffset} onChange={e=>setBodyOffset(e.target.value)}/></label>
   <label>Face offset (ms)<input type="number" step="10" min="-3600000" max="3600000" value={faceOffset} onChange={e=>setFaceOffset(e.target.value)}/></label>
   {voiceAssetId&&<label>Voice offset (ms)<input type="number" step="10" min="-3600000" max="3600000" value={voiceOffset} onChange={e=>setVoiceOffset(e.target.value)}/></label>}
   <label>Composition label<input maxLength={160} value={label} onChange={e=>setLabel(e.target.value)}/></label>
    </div>
   </div>
  </details>

  <div className="performance-sync-preview">
   <div className="performance-sync-scale"><span>Scene time · {bounds.startMs} ms</span><span>Combined duration · {ms(duration)}</span></div>
   <div className="performance-sync-track"><span>BODY</span><div className="performance-sync-track-rail"><i style={{left:`${(Number(bodyOffset)-bounds.startMs)/Math.max(1,duration)*100}%`,width:`${Math.max(3,(selectedBody?.duration_ms||0)/Math.max(1,duration)*100)}%`}}/></div><b>{bodyOffset} ms</b></div>
   <div className="performance-sync-track"><span>FACE</span><div className="performance-sync-track-rail facial"><i style={{left:`${(Number(faceOffset)-bounds.startMs)/Math.max(1,duration)*100}%`,width:`${Math.max(3,(selectedFace?.duration_ms||0)/Math.max(1,duration)*100)}%`}}/></div><b>{faceOffset} ms</b></div>
   {voiceAssetId&&<div className="performance-sync-track"><span>VOICE</span><div className="performance-sync-track-rail"><i style={{left:`${(voiceOffsetValue-bounds.startMs)/Math.max(1,duration)*100}%`,width:`${Math.max(3,(selectedVoice?.duration_ms||0)/Math.max(1,duration)*100)}%`}}/></div><b>{voiceOffset} ms</b></div>}
   <p className="muted-note">Scene timestamp = take timestamp + channel offset. Dialogue links to an immutable screenplay line and its exact script revision; audio remains an independent recording.</p>
  </div>
  {editable&&<div className="performance-composer-actions"><button className="primary-button" disabled={busy||!bodyId||!faceId||!castId||!offsetsValid||Math.abs(bodyOffsetValue)>3600000||Math.abs(faceOffsetValue)>3600000||Math.abs(voiceOffsetValue)>3600000||!label.trim()} onClick={()=>void save()}><Save size={13}/>{busy?"Saving…":editing?`Save revision ${editing.revision+1}`:"Save synchronized performance"}</button>{editing&&<button className="quiet-button" onClick={()=>setEditing(null)}>Cancel edit</button>}</div>}
  {error&&<p className="error-note">{error}</p>}{notice&&<p className="muted-note">{notice}</p>}
  <div className="performance-composition-list"><strong>Saved compositions</strong>{compositions.length===0&&<p className="muted-note">No synchronized performances yet. Finalize a body take and a facial take for the same character to compose them here.</p>}
   {compositions.map(item=><article key={item.id} className="performance-composition-item"><div><b>{item.label}</b><span>Revision {item.revision} · {ms(item.duration_ms)} · Body {item.body_offset_ms} ms / Face {item.facial_offset_ms} ms{item.voice_asset_id? ` / Voice ${item.voice_offset_ms} ms` : ""}{item.dialogue_text? ` / ${item.dialogue_character_name}: “${item.dialogue_text.slice(0,64)}”` : ""}</span></div><button type="button" className="secondary-button" disabled={!editable||busy} onClick={()=>edit(item)}><Link2 size={12}/> Adjust alignment</button></article>)}
  </div>
  <div className="performance-playback-select"><label>Composition to preview<select value={playbackComposition?.id||""} onChange={e=>setPlaybackId(e.target.value)}><option value="">Choose saved composition…</option>{compositions.map(item=><option key={item.id} value={item.id}>{item.label} · revision {item.revision}</option>)}</select></label></div>
  <PerformancePlaybackPanel projectId={projectId} composition={playbackComposition} castMember={playbackCast} productionAssets={productionAssets}/>\n  <MultiCharacterPerformancePanel projectId={projectId} sceneRunId={sceneRunId} castMembers={castMembers} productionAssets={productionAssets}/>
  <button type="button" className="quiet-button" disabled={busy} onClick={()=>{setBusy(true);refresh().then(()=>setError("")).catch(e=>setError(e.message)).finally(()=>setBusy(false))}}><RefreshCw size={12}/> Refresh takes</button>
 </section>
}
