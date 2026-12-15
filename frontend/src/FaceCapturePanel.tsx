import { useEffect, useRef, useState } from "react";
import { Camera, Download, Play, Square, Video } from "lucide-react";
import { createFacialPerformanceSample, readFacialChannels, type BlendshapeCategory, type FacialChannelValues, type FacialPerformanceSample } from "./facialPerformance";
import FaceRigPreview from "./FaceRigPreview";
import type { SceneProductionAsset } from "./productionScene";
type CastMember={id:string;character_id?:string;character_name_snapshot:string;actor_name_snapshot:string};
type Tracker={detectForVideo(video:HTMLVideoElement,time:number):{faceBlendshapes?:Array<{categories:BlendshapeCategory[]}>;faceLandmarks?:unknown[]};close():void};
type Vision={FilesetResolver:{forVisionTasks(path:string):Promise<unknown>};FaceLandmarker:{createFromOptions(fileset:unknown,options:Record<string,unknown>):Promise<Tracker>}};
const VERSION="0.10.14", WASM=`https://cdn.jsdelivr.net/npm/@mediapipe/tasks-vision@${VERSION}/wasm`, MODEL="https://storage.googleapis.com/mediapipe-models/face_landmarker/face_landmarker/float16/1/face_landmarker.task";
const LABELS:Record<string,string>={jawOpen:"Jaw open",mouthSmileLeft:"Smile L",mouthSmileRight:"Smile R",eyeBlinkLeft:"Blink L",eyeBlinkRight:"Blink R",browInnerUp:"Inner brow",browOuterUpLeft:"Brow L",browOuterUpRight:"Brow R",mouthPucker:"Pucker",mouthFrownLeft:"Frown L",mouthFrownRight:"Frown R",cheekSquintLeft:"Cheek L",cheekSquintRight:"Cheek R",eyeWideLeft:"Eye wide L",eyeWideRight:"Eye wide R"};
export default function FaceCapturePanel({projectId,sceneRunId,castMembers,productionAssets,selectedCastMemberId,onSelectedCastMemberChange}:{projectId:string;sceneRunId:string;castMembers:CastMember[];productionAssets:SceneProductionAsset[];selectedCastMemberId?:string;onSelectedCastMemberChange?:(id:string)=>void}) {
 const videoRef=useRef<HTMLVideoElement>(null), trackerRef=useRef<Tracker|null>(null), streamRef=useRef<MediaStream|null>(null), rafRef=useRef(0);
 const categoriesRef=useRef<BlendshapeCategory[]>([]),neutralRef=useRef<FacialChannelValues|null>(null),samplesRef=useRef<FacialPerformanceSample[]>([]);
 const recordingRef=useRef(false),recordStartRef=useRef(0),lastRecordRef=useRef(0),lastUiRef=useRef(0);
 const [devices,setDevices]=useState<MediaDeviceInfo[]>([]),[deviceId,setDeviceId]=useState(""),castId=selectedCastMemberId??castMembers[0]?.id??"",[mode,setMode]=useState<"test"|"capture">("test");
 const [status,setStatus]=useState("Camera not connected"),[error,setError]=useState(""),[loading,setLoading]=useState(false),[active,setActive]=useState(false),[detected,setDetected]=useState(false),[channels,setChannels]=useState<FacialChannelValues|null>(null),[neutral,setNeutral]=useState(false),[recording,setRecording]=useState(false),[count,setCount]=useState(0),[exported,setExported]=useState(false),[consent,setConsent]=useState(false),[saving,setSaving]=useState(false);

 useEffect(()=>()=>{cancelAnimationFrame(rafRef.current);streamRef.current?.getTracks().forEach(t=>t.stop());trackerRef.current?.close()},[]);
 async function connect(){
  setError("");setLoading(true);setStatus("Requesting camera permission…");
  try{
   if(!navigator.mediaDevices?.getUserMedia)throw new Error("Camera access requires HTTPS or localhost and a browser supporting getUserMedia.");
   const stream=await navigator.mediaDevices.getUserMedia({audio:false,video:deviceId?{deviceId:{exact:deviceId},width:{ideal:1280},height:{ideal:720}}:{facingMode:"user",width:{ideal:1280},height:{ideal:720}}});
   streamRef.current=stream;const video=videoRef.current;if(!video)throw new Error("Camera preview is unavailable.");video.srcObject=stream;await video.play();
   const all=await navigator.mediaDevices.enumerateDevices();setDevices(all.filter(d=>d.kind==="videoinput"));setDeviceId(stream.getVideoTracks()[0]?.getSettings().deviceId||"");
   setStatus("Loading face landmark model…");
   const load=new Function("url","return import(url)") as (url:string)=>Promise<Vision>;
   const vision=await load(`https://cdn.jsdelivr.net/npm/@mediapipe/tasks-vision@${VERSION}/+esm`);
   const fileset=await vision.FilesetResolver.forVisionTasks(WASM);
   let tracker:Tracker;try{tracker=await vision.FaceLandmarker.createFromOptions(fileset,{baseOptions:{modelAssetPath:MODEL,delegate:"GPU"},runningMode:"VIDEO",numFaces:1,outputFaceBlendshapes:true,outputFacialTransformationMatrixes:false})}catch{tracker=await vision.FaceLandmarker.createFromOptions(fileset,{baseOptions:{modelAssetPath:MODEL,delegate:"CPU"},runningMode:"VIDEO",numFaces:1,outputFaceBlendshapes:true,outputFacialTransformationMatrixes:false})}
   trackerRef.current=tracker;categoriesRef.current=[];neutralRef.current=null;setNeutral(false);setActive(true);setStatus("Tracking · look toward the camera");
   const tick=()=>{const v=videoRef.current,t=trackerRef.current;if(v&&t&&v.readyState>=HTMLMediaElement.HAVE_CURRENT_DATA){try{
    const result=t.detectForVideo(v,performance.now()),cats=result.faceBlendshapes?.[0]?.categories||[],now=performance.now();categoriesRef.current=cats;
    if(now-lastUiRef.current>80){lastUiRef.current=now;setDetected(!!result.faceLandmarks?.length);setChannels(cats.length?readFacialChannels(cats):null)}
    if(recordingRef.current&&cats.length&&now-lastRecordRef.current>=1000/15){lastRecordRef.current=now;samplesRef.current.push(createFacialPerformanceSample(now-recordStartRef.current,cats,neutralRef.current));if(samplesRef.current.length%5===0)setCount(samplesRef.current.length)}
   }catch{setStatus("Tracking paused · check camera visibility and lighting")}}
   rafRef.current=requestAnimationFrame(tick)};
   rafRef.current=requestAnimationFrame(tick);
  }catch(e){streamRef.current?.getTracks().forEach(t=>t.stop());streamRef.current=null;setStatus("Camera not connected");setError(e instanceof Error?e.message:"Could not initialize facial tracking.")}finally{setLoading(false)}
 }
 function disconnect(){recordingRef.current=false;setRecording(false);cancelAnimationFrame(rafRef.current);trackerRef.current?.close();trackerRef.current=null;streamRef.current?.getTracks().forEach(t=>t.stop());streamRef.current=null;if(videoRef.current)videoRef.current.srcObject=null;setActive(false);setDetected(false);setChannels(null);setStatus("Camera not connected")}
 function calibrate(){if(!categoriesRef.current.length)return;neutralRef.current=readFacialChannels(categoriesRef.current);setNeutral(true);setStatus("Neutral expression calibrated")}
 function start(){if(!active||!detected||!castId||!consent)return;samplesRef.current=[];lastRecordRef.current=0;recordStartRef.current=performance.now();recordingRef.current=true;setRecording(true);setCount(0);setExported(false);setStatus("Recording facial performance · 15 fps")}
 async function stop(){
  recordingRef.current=false;setRecording(false);const samples=samplesRef.current.slice();setCount(samples.length);if(!samples.length){setError("No facial samples recorded. Keep your face visible and try again.");return}
  const cast=castMembers.find(m=>m.id===castId),duration=samples[samples.length-1].timestamp_ms;
  const payload={format:"storyforge.facial-performance",version:1,project_id:projectId,scene_run_id:sceneRunId,cast_member_instance_id:castId,character_name_snapshot:cast?.character_name_snapshot||null,actor_name_snapshot:cast?.actor_name_snapshot||null,capture_source:"mediapipe_face_landmarker_webcam",coordinate_space:"normalized_blendshape_intensity",channel_schema:"arkit_52",sample_rate_hz:15,neutral_calibrated:neutralRef.current!==null,performer_consent_confirmed:consent,duration_ms:duration,sample_count:samples.length,samples};
  setSaving(true);setError("");
  try{
   const root=`/api/projects/${projectId}/facial-takes`;
   const create=await fetch(root,{method:"POST",headers:{"Content-Type":"application/json"},body:JSON.stringify({scene_run_id:sceneRunId,cast_member_instance_id:castId,title:`Facial take · ${new Date().toLocaleString()}`,capture_source:"mediapipe_face_landmarker_webcam",channel_schema:"arkit_52",neutral_calibrated:neutralRef.current!==null,performer_consent_confirmed:consent,performer_name_snapshot:cast?.actor_name_snapshot||null})});
   if(!create.ok)throw new Error((await create.json().catch(()=>null))?.detail||`Could not create facial take (${create.status})`);
   const take=await create.json();
   for(let offset=0,index=0;offset<samples.length;offset+=60,index++){
    const response=await fetch(`${root}/${take.id}/chunks`,{method:"POST",headers:{"Content-Type":"application/json"},body:JSON.stringify({chunk_index:index,samples:samples.slice(offset,offset+60)})});
    if(!response.ok)throw new Error((await response.json().catch(()=>null))?.detail||`Could not save facial samples (${response.status})`);
   }
   const finalize=await fetch(`${root}/${take.id}/finalize`,{method:"POST",headers:{"Content-Type":"application/json"},body:JSON.stringify({duration_ms:duration,sample_count:samples.length})});
   if(!finalize.ok)throw new Error((await finalize.json().catch(()=>null))?.detail||`Could not finalize facial take (${finalize.status})`);
   setStatus("Facial take saved to the shared production library");
  }catch(e){setError(e instanceof Error?e.message:"Could not persist facial take.");setStatus("Local export available · shared save failed");}
  finally{setSaving(false)}
  const url=URL.createObjectURL(new Blob([JSON.stringify(payload,null,2)],{type:"application/json"})),a=document.createElement("a");a.href=url;a.download=`storyforge-face-take-${new Date().toISOString().replace(/[:.]/g,"-")}.json`;a.click();URL.revokeObjectURL(url);setExported(true);
 }
 const shown=channels?Object.entries(channels).filter(([n])=>n in LABELS).sort((a,b)=>b[1]-a[1]).slice(0,8):[];
 return <section className="production-panel face-capture-panel">
  <div className="casting-panel-heading"><div><div className="section-kicker">M2.3.11 · FACIAL PERFORMANCE</div><h3>{mode==="test"?"Live facial animation test":"Capture facial expressions"}</h3></div><Video size={18}/></div>
  <div className="face-capture-toolbar"><button type="button" className={mode==="test"?"primary-button":"secondary-button"} onClick={()=>setMode("test")} disabled={recording||saving}>Live test</button><button type="button" className={mode==="capture"?"primary-button":"secondary-button"} onClick={()=>setMode("capture")} disabled={recording||saving}>Record take</button><span className="muted-note">{mode==="test"?"Realtime preview only · nothing is recorded or uploaded":"Capture a reusable facial performance take"}</span></div>
  <p className="muted-note">Use a webcam or external USB camera connected to this computer. Tracking runs locally in your browser; camera video is not uploaded or stored by this prototype.</p>
  <div className="face-capture-toolbar">
   <label>Character rig (optional for live test)<select value={castId} onChange={e=>onSelectedCastMemberChange?.(e.target.value)}><option value="">Choose a cast member…</option>{castMembers.map(m=><option key={m.id} value={m.id}>{m.character_name_snapshot} · {m.actor_name_snapshot}</option>)}</select></label>
   <label>Camera<select value={deviceId} onChange={e=>setDeviceId(e.target.value)} disabled={active}><option value="">Default camera</option>{devices.map(d=><option key={d.deviceId} value={d.deviceId}>{d.label||`Camera ${d.deviceId.slice(0,6)}`}</option>)}</select></label>
  </div>
  <div className="face-capture-workspace"><div className="face-camera-frame"><video ref={videoRef} autoPlay muted playsInline/>{!detected&&<div className="face-camera-overlay"><Camera size={24}/><span>{active?"Looking for a face…":"Camera preview will appear here"}</span></div>}<span className={`face-tracking-badge ${detected?"active":""}`}>{detected?"FACE TRACKED":active?"SEARCHING":"OFFLINE"}</span></div>
   <div className="face-channel-panel"><div className="motion-capture-zone-heading"><strong>Live expression channels</strong><span>{channels?"52 channels":"No face data"}</span></div>{shown.length?shown.map(([n,v])=><div className="face-channel-row" key={n}><span>{LABELS[n]}</span><div><i style={{width:`${Math.round(v*100)}%`}}/></div><b>{Math.round(v*100)}%</b></div>):<p className="muted-note">Expression values appear when a face is detected.</p>}</div>
  </div>
  <div className="motion-capture-actions">{!active?<button className="primary-button" type="button" onClick={()=>void connect()} disabled={loading||(mode==="capture"&&!castId)}><Camera size={13}/>{loading?"Initializing…":"Connect external camera"}</button>:<button className="secondary-button" type="button" onClick={disconnect}>Disconnect camera</button>}<button className="secondary-button" type="button" onClick={calibrate} disabled={!active||!detected}>Calibrate neutral face</button><span className="muted-note">{status}{neutral?" · neutral calibrated":""}</span></div>
  {mode==="capture"&&<div className="motion-capture-recording"><div className="motion-capture-zone-heading"><strong>Facial performance take</strong><span>{saving?"Saving…":recording?"Recording · 15 fps":count?`${count} samples`:"Ready"}</span></div><label className="facial-consent-control"><input type="checkbox" checked={consent} onChange={e=>setConsent(e.target.checked)} disabled={recording||saving}/> I confirm the performer has explicitly agreed to this facial-performance recording.</label><div className="motion-capture-actions">{!recording?<button className="primary-button" type="button" onClick={start} disabled={!active||!detected||!neutral||!castId||!consent||saving}><Play size={13}/>Record face</button>:<button className="primary-button" type="button" onClick={()=>void stop()} disabled={saving}><Square size={12}/>{saving?"Saving…":"Stop, save & export take"}</button>}{exported&&<span className="muted-note"><Download size={12}/>Facial take exported as JSON</span>}</div></div>}
  {error&&<div className="casting-alert error">{error}</div>}
  {mode==="capture"&&<p className="muted-note">Records 52 ARKit-compatible expression channels at approximately 15 fps. Takes are saved to the shared production library and exported locally as JSON.</p>}
  {mode==="test"&&<p className="muted-note">Move your eyebrows, blink, smile, frown, puff your cheeks and articulate with your mouth. The character preview follows the live 52-channel face estimate. No samples are collected, no take is created, and no camera frames leave this browser.</p>}
  <FaceRigPreview channels={channels} projectId={projectId} assetId={productionAssets.find(a=>a.target_type==="character"&&a.target_id===castMembers.find(m=>m.id===castId)?.character_id)?.asset_id||null} rigSignature={productionAssets.find(a=>a.target_type==="character"&&a.target_id===castMembers.find(m=>m.id===castId)?.character_id)?.sha256||null}/>
 </section>
}
