import { useEffect, useMemo, useRef, useState } from "react";
import * as THREE from "three";
import { GLTFLoader } from "three/examples/jsm/loaders/GLTFLoader.js";
import { Pause, Play, RotateCcw } from "lucide-react";
import type { SceneCastMember, SceneProductionAsset } from "./productionScene";
import type { CanonicalSkeleton, Vec3 } from "./canonicalSkeleton";
import type { FacialPerformanceSample } from "./facialPerformance";
import { sampleCombinedPerformance, type BodyPlaybackSample } from "./performancePlayback";
import { buildAmplitudeMouthTrack, buildDialogueVisemeTrack, buildPhonemeVisemeTrack, sampleMouthOpen, sampleVisemeChannels, type MouthMotionSample, type VisemeMotionSample, type TimedPhoneme } from "./audioLipSync";
import { applyFootLocks, detectFootContacts, separateRootMotion, type FootContactFrame } from "./humanoidMotion";
import { HumanoidRetargeter } from "./humanoidRetargeter";
import { detectHumanoidRigProfile } from "./humanoidRigProfiles";
import { applyFacialChannelsToMorphTargets, autoMapFacialTargets, createFacialRigProfile, type FacialRigProfile } from "./facialRetargeter";

type Composition = {
 id:string; revision:number; cast_member_instance_id:string; body_take_id:string; facial_take_id:string;
 body_offset_ms:number; facial_offset_ms:number; voice_asset_id:string|null; voice_offset_ms:number; voice_duration_ms:number; dialogue_text:string|null; label:string; timeline_start_ms:number; timeline_end_ms:number;
 duration_ms:number;
};
type Props={projectId:string;composition:Composition|null;castMember:SceneCastMember|null;productionAssets:SceneProductionAsset[]};
type FacialMesh={mesh:THREE.Mesh;dictionary:Record<string,number>};
type AlignmentJob={id:string;status:"queued"|"processing"|"completed"|"failed";language_code:"en"|"sv";phonemes:TimedPhoneme[];error_message?:string};
type LoadedData={body:BodyPlaybackSample[];bodyContacts:FootContactFrame[];rootOrigin:Vec3;face:FacialPerformanceSample[];voiceMouth:MouthMotionSample[];dialogueVisemes:VisemeMotionSample[]};
const endpoint=(projectId:string)=>`/api/projects/${projectId}`;

async function loadBody(projectId:string,takeId:string):Promise<BodyPlaybackSample[]>{
 const base=`${endpoint(projectId)}/takes/${takeId}/capture-chunks`;
 const listResponse=await fetch(base);
 if(!listResponse.ok)throw new Error(`Body chunk list failed (${listResponse.status}).`);
 const chunks=await listResponse.json();
 if(!Array.isArray(chunks))throw new Error("Could not list body capture chunks.");
 const samples:BodyPlaybackSample[]=[];
 for(const chunk of chunks){
  const response=await fetch(`${base}/${chunk.id}`);
  if(!response.ok)throw new Error(`Body chunk download failed (${response.status}).`);
  const data=await response.json();
  if(Array.isArray(data.samples))for(const item of data.samples)if(item?.skeleton?.format==="storyforge.humanoid")samples.push({timestamp_ms:item.timestamp_ms,skeleton:item.skeleton as CanonicalSkeleton,head_orientation:item.head_orientation||undefined});
 }
 return samples.sort((a,b)=>a.timestamp_ms-b.timestamp_ms);
}
async function loadFace(projectId:string,takeId:string):Promise<FacialPerformanceSample[]>{
 const base=`${endpoint(projectId)}/facial-takes/${takeId}/chunks`;
 const listResponse=await fetch(base);
 if(!listResponse.ok)throw new Error(`Facial chunk list failed (${listResponse.status}).`);
 const chunks=await listResponse.json();
 if(!Array.isArray(chunks))throw new Error("Could not list facial capture chunks.");
 const samples:FacialPerformanceSample[]=[];
 for(const chunk of chunks){
  const response=await fetch(`${base}/${chunk.id}`);
  if(!response.ok)throw new Error(`Facial chunk download failed (${response.status}).`);
  const compressed=await response.arrayBuffer();
  if(typeof DecompressionStream==="undefined")throw new Error("This browser does not support gzip decompression required for facial takes.");
  const stream=new Blob([compressed]).stream().pipeThrough(new DecompressionStream("gzip"));
  const decoded=await new Response(stream).json();
  if(Array.isArray(decoded))samples.push(...decoded);
 }
 return samples.sort((a,b)=>a.timestamp_ms-b.timestamp_ms);
}
async function loadVoiceMouth(projectId:string,assetId:string|null):Promise<MouthMotionSample[]>{
 if(!assetId)return [];
 const response=await fetch(`${endpoint(projectId)}/production/media/${assetId}/download`);
 if(!response.ok)throw new Error(`Voice audio download failed (${response.status}).`);
 const bytes=await response.arrayBuffer();
 const AudioContextConstructor=window.AudioContext||(window as typeof window & {webkitAudioContext?:typeof AudioContext}).webkitAudioContext;
 if(!AudioContextConstructor)return [];
 const context=new AudioContextConstructor();
 try{
  const decoded=await context.decodeAudioData(bytes);
  const channels=Array.from({length:decoded.numberOfChannels},(_,index)=>decoded.getChannelData(index));
  return buildAmplitudeMouthTrack(channels,decoded.sampleRate);
 }finally{await context.close().catch(()=>undefined)}
}
function dispose(root:THREE.Object3D){root.traverse(o=>{if(o instanceof THREE.Mesh){o.geometry.dispose();(Array.isArray(o.material)?o.material:[o.material]).forEach(m=>m.dispose())}})}
function nearestContactIndex(samples:BodyPlaybackSample[],timeMs:number):number{
 if(!samples.length)return -1;
 let low=0,high=samples.length;
 while(low<high){const mid=(low+high)>>1;if(samples[mid].timestamp_ms<timeMs)low=mid+1;else high=mid;}
 if(low===0)return 0;if(low>=samples.length)return samples.length-1;
 return timeMs-samples[low-1].timestamp_ms<=samples[low].timestamp_ms-timeMs?low-1:low;
}

export default function PerformancePlaybackPanel({projectId,composition,castMember,productionAssets}:Props){
 const host=useRef<HTMLDivElement>(null),modelRef=useRef<THREE.Object3D|null>(null),cameraRef=useRef<THREE.PerspectiveCamera|null>(null),bodyRigRef=useRef<HumanoidRetargeter|null>(null),faceMeshesRef=useRef<FacialMesh[]>([]),faceProfileRef=useRef<FacialRigProfile>(createFacialRigProfile()),voiceRef=useRef<HTMLAudioElement|null>(null);
 const [samples,setSamples]=useState<LoadedData>({body:[],bodyContacts:[],rootOrigin:{x:0,y:0,z:0},face:[],voiceMouth:[],dialogueVisemes:[]}),[time,setTime]=useState(0),[playing,setPlaying]=useState(false),[rate,setRate]=useState(1),[busy,setBusy]=useState(false),[error,setError]=useState(""),[modelStatus,setModelStatus]=useState(""),[loop,setLoop]=useState(false),[language,setLanguage]=useState<"en"|"sv">("en"),[alignment,setAlignment]=useState<AlignmentJob|null>(null),[aligning,setAligning]=useState(false);
 const duration=Math.max(0,(composition?.timeline_end_ms??0)-(composition?.timeline_start_ms??0));
 const sceneTime=(composition?.timeline_start_ms??0)+time;
 const asset=useMemo(()=>productionAssets.find(a=>a.target_type==="character"&&a.target_id===castMember?.character_id),[productionAssets,castMember?.character_id]);
 const samplesRef=useRef(samples);samplesRef.current=samples;
 const compositionRef=useRef(composition);compositionRef.current=composition;

 useEffect(()=>{
  let alive=true;setPlaying(false);setTime(0);setSamples({body:[],bodyContacts:[],rootOrigin:{x:0,y:0,z:0},face:[],voiceMouth:[],dialogueVisemes:[]});setError("");
  if(!composition)return;
  setBusy(true);
  Promise.all([loadBody(projectId,composition.body_take_id),loadFace(projectId,composition.facial_take_id),loadVoiceMouth(projectId,composition.voice_asset_id),fetch(`${endpoint(projectId)}/performance-compositions/${composition.id}/alignment`).then(r=>r.ok?r.json():null)])
    .then(([body,face,voiceMouth,latestAlignment])=>{
    if(!alive)return;
    const bodyContacts=detectFootContacts(body.map(sample=>({timestampMs:sample.timestamp_ms,pose:sample.skeleton})));
    const firstPelvis=body[0]?.skeleton.joints.pelvis;
    const rootOrigin=firstPelvis?{...firstPelvis}:{x:0,y:0,z:0};
    setAlignment(latestAlignment||null);const aligned=latestAlignment?.status==="completed"&&Array.isArray(latestAlignment.phonemes)&&latestAlignment.phonemes.length>0;setSamples({body,bodyContacts,rootOrigin,face,voiceMouth,dialogueVisemes:aligned?buildPhonemeVisemeTrack(latestAlignment.phonemes):composition.dialogue_text&&composition.voice_duration_ms?buildDialogueVisemeTrack(composition.dialogue_text,composition.voice_duration_ms):[]});
   })
   .catch(e=>{if(alive)setError(e instanceof Error?e.message:"Could not load performance samples.")})
   .finally(()=>{if(alive)setBusy(false)});
  return()=>{alive=false};
 },[projectId,composition?.id,composition?.revision,composition?.dialogue_text,composition?.voice_duration_ms]);

 useEffect(()=>{
  if(!composition||!alignment||!(alignment.status==="queued"||alignment.status==="processing"))return;
  let alive=true;
  const timer=window.setInterval(()=>{
   fetch(`${endpoint(projectId)}/performance-compositions/${composition.id}/alignment`).then(r=>r.ok?r.json():null).then(job=>{
    if(!alive||!job)return;
    setAlignment(job);
    if(job.status==="completed"&&Array.isArray(job.phonemes)&&job.phonemes.length)setSamples(current=>({...current,dialogueVisemes:buildPhonemeVisemeTrack(job.phonemes)}));
    if(job.status==="failed")setError(job.error_message||"Phoneme alignment failed; estimated lip-sync remains available.");
   }).catch(()=>undefined);
  },2000);
  return()=>{alive=false;window.clearInterval(timer)};
 },[projectId,composition?.id,alignment?.status]);

 async function requestAlignment(){
  if(!composition)return;
  setAligning(true);setError("");
  try{
   const response=await fetch(`${endpoint(projectId)}/performance-compositions/${composition.id}/alignment`,{method:"POST",headers:{"Content-Type":"application/json"},body:JSON.stringify({language_code:language})});
   const data=await response.json();
   if(!response.ok)throw new Error(data.detail||`Alignment request failed (${response.status}).`);
   setAlignment(data);
  }catch(e){setError(e instanceof Error?e.message:"Could not start phoneme alignment.")}
  finally{setAligning(false)}
 }

 useEffect(()=>{
  const element=host.current;if(!element)return;
  const scene=new THREE.Scene();scene.background=new THREE.Color(0x171d19);
  const camera=new THREE.PerspectiveCamera(36,1,.01,100);camera.position.set(0,1.35,3.8);camera.lookAt(0,1,0);cameraRef.current=camera;
  const renderer=new THREE.WebGLRenderer({antialias:true,alpha:false});renderer.setPixelRatio(Math.min(window.devicePixelRatio||1,2));renderer.outputColorSpace=THREE.SRGBColorSpace;element.appendChild(renderer.domElement);
  scene.add(new THREE.HemisphereLight(0xffffff,0x59604d,2));const key=new THREE.DirectionalLight(0xffffff,2.2);key.position.set(2,3,4);scene.add(key);
  const floor=new THREE.Mesh(new THREE.PlaneGeometry(8,8),new THREE.MeshStandardMaterial({color:0x343b34,roughness:.95}));floor.rotation.x=-Math.PI/2;scene.add(floor);
  const resize=()=>{const w=Math.max(1,element.clientWidth),h=Math.max(200,element.clientHeight);camera.aspect=w/h;camera.updateProjectionMatrix();renderer.setSize(w,h,false)};
  const observer=new ResizeObserver(resize);observer.observe(element);resize();
  let frame=0;const render=()=>{frame=requestAnimationFrame(render);renderer.render(scene,camera)};render();
  (element as any).__scene=scene;
  return()=>{cancelAnimationFrame(frame);observer.disconnect();renderer.dispose();renderer.domElement.remove();cameraRef.current=null;scene.traverse(o=>{if(o instanceof THREE.Mesh){o.geometry.dispose();(Array.isArray(o.material)?o.material:[o.material]).forEach(m=>m.dispose())}});delete (element as any).__scene};
 },[]);

 useEffect(()=>{
  const element=host.current,scene=(element as any)?.__scene as THREE.Scene|undefined;
  if(!scene)return;
  if(modelRef.current){scene.remove(modelRef.current);dispose(modelRef.current);modelRef.current=null}
  bodyRigRef.current=null;faceMeshesRef.current=[];setModelStatus("");
  if(!asset){setModelStatus("No bound character GLB asset is available for this cast member.");return}
  let alive=true;
  const loader=new GLTFLoader();
  loader.load(asset.download_url||asset.render_url,gltf=>{
   if(!alive){dispose(gltf.scene);return}
   const root=gltf.scene;root.position.set(0,0,0);root.scale.set(1,1,1);scene.add(root);modelRef.current=root;
   const detected=detectHumanoidRigProfile(root);let profile=detected.profile;
   fetch(`${endpoint(projectId)}/production-assets/${asset.asset_id}/rig-profile`).then(r=>r.ok?r.json():null).then(data=>{
    if(!alive)return;if(data?.profile)profile=data.profile;
    bodyRigRef.current=new HumanoidRetargeter(root,profile);
    if(data?.profile)setModelStatus(`Humanoid rig · ${bodyRigRef.current.boundBoneCount} mapped bones · saved profile r${data.revision}`);
    else setModelStatus(`Humanoid rig · ${bodyRigRef.current.boundBoneCount} mapped bones · auto-detected`);
   }).catch(()=>{if(alive){bodyRigRef.current=new HumanoidRetargeter(root,profile);setModelStatus(`Humanoid rig · ${bodyRigRef.current.boundBoneCount} mapped bones · auto-detected`)}});
   const meshes:FacialMesh[]=[];const names:string[]=[];
   root.traverse(o=>{const mesh=o as THREE.Mesh;if(mesh.isMesh&&mesh.morphTargetDictionary&&mesh.morphTargetInfluences){meshes.push({mesh,dictionary:mesh.morphTargetDictionary});names.push(...Object.keys(mesh.morphTargetDictionary))}});
   faceMeshesRef.current=meshes;
   const automatic=autoMapFacialTargets([...new Set(names)]);
   faceProfileRef.current=automatic;
   fetch(`${endpoint(projectId)}/production-assets/${asset.asset_id}/facial-rig-profile`).then(r=>r.ok?r.json():null).then(data=>{if(alive&&data?.profile)faceProfileRef.current={...automatic,...data.profile,mappings:{...automatic.mappings,...data.profile.mappings},scales:{...automatic.scales,...data.profile.scales}}}).catch(()=>undefined);
   if(!detected.matchedSegments.length&&!meshes.length)setModelStatus("GLB loaded, but no humanoid bones or facial morph targets were detected.");
  },undefined,e=>{if(alive)setModelStatus(e instanceof Error?e.message:"Could not load character GLB.")});
  return()=>{alive=false;if(modelRef.current){scene.remove(modelRef.current);dispose(modelRef.current);modelRef.current=null}bodyRigRef.current=null;faceMeshesRef.current=[]};
 },[asset?.asset_id,asset?.version,projectId]);

 useEffect(()=>{
  if(!playing||!composition)return;
  let raf=0,last=performance.now();
  const tick=(now:number)=>{const delta=(now-last)*rate;last=now;setTime(current=>{
   const next=current+delta;
   if(next>=duration){if(loop&&duration>0)return next%duration;setPlaying(false);return duration}
   return next;
  });if(playing)raf=requestAnimationFrame(tick)};
  raf=requestAnimationFrame(tick);return()=>cancelAnimationFrame(raf);
 },[playing,rate,duration,loop,composition?.id]);


 function togglePlayback(){
  if(playing){
   voiceRef.current?.pause();
   setPlaying(false);
   return;
  }
  const audio=voiceRef.current;
  if(audio&&composition){
   const voiceTimeMs=sceneTime-(composition.voice_offset_ms||0);
   audio.currentTime=Math.max(0,voiceTimeMs/1000);
   audio.volume=voiceTimeMs<0?0:1;
   audio.playbackRate=rate;
   void audio.play().catch(()=>setError("Voice preview could not play. Check that the audio asset is available and the browser permits playback."));
  }
  setPlaying(true);
 }

 useEffect(()=>{
  if(voiceRef.current){voiceRef.current.pause();voiceRef.current.src="";voiceRef.current=null}
  if(!composition?.voice_asset_id)return;
  const audio=new Audio(`${endpoint(projectId)}/production/media/${composition.voice_asset_id}/download`);
  audio.preload="auto";voiceRef.current=audio;
  return()=>{audio.pause();audio.src="";if(voiceRef.current===audio)voiceRef.current=null};
 },[projectId,composition?.voice_asset_id]);

 useEffect(()=>{
  const audio=voiceRef.current;if(!audio||!composition)return;
  const voiceTimeMs=sceneTime-(composition.voice_offset_ms||0);
  if(!playing){audio.pause();audio.volume=1;return;}
  if(voiceTimeMs<0){
   audio.volume=0;
   if(audio.paused){audio.currentTime=0;void audio.play().catch(()=>setError("Voice preview could not play. Check that the audio asset is available and the browser permits playback."));}
   return;
  }
  if(composition.voice_duration_ms>0&&voiceTimeMs>=composition.voice_duration_ms){audio.pause();audio.volume=1;return;}
  const target=voiceTimeMs/1000;
  audio.volume=1;
  audio.playbackRate=rate;
  if(!Number.isFinite(audio.currentTime)||Math.abs(audio.currentTime-target)>0.18)audio.currentTime=Math.max(0,target);
  if(audio.paused)void audio.play().catch(()=>setError("Voice preview could not play. Check that the audio asset is available and the browser permits playback."));
 },[sceneTime,playing,rate,composition?.voice_asset_id,composition?.voice_offset_ms,composition?.voice_duration_ms]);

 useEffect(()=>{
  const composition=compositionRef.current;if(!composition)return;
  const frame=sampleCombinedPerformance(sceneTime,samples.body,samples.face,{body:composition.body_offset_ms,face:composition.facial_offset_ms});
  if(frame.body){
   const contactIndex=nearestContactIndex(samples.body,frame.body_time_ms);
   const locked=contactIndex>=0&&samples.bodyContacts[contactIndex]?applyFootLocks(frame.body.skeleton,samples.bodyContacts[contactIndex]):frame.body.skeleton;
   if(locked.joints.pelvis){
    const rootSample=separateRootMotion(locked,samples.rootOrigin);
    bodyRigRef.current?.applyRootMotionSample(rootSample);
    const camera=cameraRef.current;
    if(camera){const rootX=rootSample.translation.x,rootZ=rootSample.translation.z;camera.position.x=rootX;camera.position.z=rootZ+3.8;camera.lookAt(rootX,1,rootZ);}
   }else bodyRigRef.current?.apply(locked);
  }
  const voiceTime=sceneTime-(composition.voice_offset_ms||0);
  const audioJaw=sampleMouthOpen(samples.voiceMouth,voiceTime);
  const dialogueVisemes=sampleVisemeChannels(samples.dialogueVisemes,voiceTime);
  for(const item of faceMeshesRef.current)if(item.mesh.morphTargetInfluences){
   if(frame.face)applyFacialChannelsToMorphTargets(frame.face.channels,faceProfileRef.current,item.dictionary,item.mesh.morphTargetInfluences);
   const mouthChannels={...dialogueVisemes,jawOpen:Math.max(frame.face?.channels.jawOpen||0,audioJaw,dialogueVisemes.jawOpen||0)};
   for(const [channel,value] of Object.entries(mouthChannels)){
    const target=faceProfileRef.current.mappings[channel as keyof typeof faceProfileRef.current.mappings];
    const index=target?item.dictionary[target]:undefined;
    if(index!==undefined&&Number.isInteger(index)&&index>=0&&index<item.mesh.morphTargetInfluences.length){
     item.mesh.morphTargetInfluences[index]=Math.max(0,Math.min(1,value*(faceProfileRef.current.scales[channel as keyof typeof faceProfileRef.current.scales]??1)));
    }
   }
  }
 },[sceneTime,samples]);

 function seek(value:number){setPlaying(false);setTime(Math.max(0,Math.min(duration,value)))}
 return <section className="performance-playback-panel">
  <div className="performance-playback-heading"><div><strong>Combined character playback</strong><span>{composition?composition.label:"Choose a saved composition"}</span></div><span className="muted-note">{busy?"Loading takes…":`${samples.body.length} body · ${samples.face.length} facial samples${samples.dialogueVisemes.length?(alignment?.status==="completed"?" · aligned phoneme visemes":" · dialogue-guided visemes (estimated)"):samples.voiceMouth.length?" · audio jaw fallback":""}`}</span></div>
  <div className="performance-playback-stage" ref={host}><span>{modelStatus||(!asset?"Bind a character GLB asset to preview this performance.":"Loading character…")}</span></div>
  <div className="performance-playback-controls">
   <button type="button" className="secondary-button" disabled={!composition||busy||(!samples.body.length&&!samples.face.length&&!samples.voiceMouth.length)} onClick={togglePlayback}>{playing?<Pause size={13}/>:<Play size={13}/>} {playing?"Pause":"Play"}</button>
   <button type="button" className="quiet-button" disabled={!composition} onClick={()=>seek(0)}><RotateCcw size={12}/>Start</button>
   <label>Speed<select value={rate} onChange={e=>setRate(Number(e.target.value))}><option value={0.25}>0.25×</option><option value={0.5}>0.5×</option><option value={1}>1×</option><option value={1.5}>1.5×</option><option value={2}>2×</option></select></label>
   <label className="performance-loop"><input type="checkbox" checked={loop} onChange={e=>setLoop(e.target.checked)}/> Loop</label>
   <span>{Math.round(sceneTime)} ms / {Math.round(composition?.timeline_end_ms??0)} ms</span>
  </div>
  <input className="performance-playback-scrubber" aria-label="Performance timeline" type="range" min={0} max={Math.max(1,duration)} step={10} value={Math.min(time,duration)} disabled={!composition||busy} onChange={e=>seek(Number(e.target.value))}/>
  {composition?.voice_asset_id&&composition.dialogue_text&&<div className="performance-alignment-controls"><label>Dialogue language<select value={language} onChange={e=>setLanguage(e.target.value as "en"|"sv")}><option value="en">English (default)</option><option value="sv">Swedish</option></select></label><button type="button" className="secondary-button" disabled={aligning||alignment?.status==="queued"||alignment?.status==="processing"} onClick={requestAlignment}>{aligning?"Starting…":alignment?.status==="queued"||alignment?.status==="processing"?`Aligning (${alignment.status})`:alignment?.status==="completed"?"Re-align phonemes":"Align dialogue to voice"}</button><span className="muted-note">{alignment?.status==="completed"?`MFA · ${alignment.language_code.toUpperCase()} · ${alignment.phonemes.length} phonemes`:alignment?.status==="failed"?"Alignment failed · using estimated visemes":alignment?.status||"Estimated visemes until aligned"}</span></div>}
  {error&&<p className="error-note">{error}</p>}
 </section>;
}
