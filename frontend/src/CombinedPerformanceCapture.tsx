import { useEffect, useRef, useState } from "react";
import { Camera, Play, Square, Video } from "lucide-react";
import { buildSkeleton, type Landmark } from "./BodyMotionTestPanel";
import { createFacialPerformanceSample, readFacialChannels, type BlendshapeCategory, type FacialChannelValues, type FacialPerformanceSample } from "./facialPerformance";
import LiveAvatarPreview from "./LiveAvatarPreview";
import type { CanonicalSkeleton } from "./canonicalSkeleton";
import type { SceneCastMember, SceneProductionAsset } from "./productionScene";

type PoseTracker = { detectForVideo(video: HTMLVideoElement, timestamp: number): { worldLandmarks?: Landmark[][]; landmarks?: Landmark[][] }; close(): void };
type FaceTracker = { detectForVideo(video: HTMLVideoElement, timestamp: number): { faceBlendshapes?: Array<{ categories: BlendshapeCategory[] }>; faceLandmarks?: unknown[] }; close(): void };
type Vision = { FilesetResolver: { forVisionTasks(path: string): Promise<unknown> }; PoseLandmarker: { createFromOptions(fileset: unknown, options: Record<string, unknown>): Promise<PoseTracker> }; FaceLandmarker: { createFromOptions(fileset: unknown, options: Record<string, unknown>): Promise<FaceTracker> } };
type BodySample = { timestamp_ms: number; head: {x:number;y:number;z:number}|null; head_orientation: null; left_wrist: {x:number;y:number;z:number}|null; right_wrist: {x:number;y:number;z:number}|null; skeleton: CanonicalSkeleton };
type Props = { projectId: string; sceneRunId: string; castMembers: SceneCastMember[]; productionAssets: SceneProductionAsset[]; selectedCastMemberId?: string; onSelectedCastMemberChange?: (id: string) => void; onSaved?: () => void };
const VERSION = "0.10.14", WASM = `https://cdn.jsdelivr.net/npm/@mediapipe/tasks-vision@${VERSION}/wasm`;
const FACE_MODEL = "https://storage.googleapis.com/mediapipe-models/face_landmarker/face_landmarker/float16/1/face_landmarker.task";
const POSE_MODEL = "https://storage.googleapis.com/mediapipe-models/pose_landmarker/pose_landmarker_full/float16/1/pose_landmarker_full.task";
const UPPER_JOINTS = new Set(["pelvis","spine","chest","neck","head","left_shoulder","left_elbow","left_wrist","left_hand","right_shoulder","right_elbow","right_wrist","right_hand"]);
async function request<T>(url:string,init?:RequestInit):Promise<T>{const response=await fetch(url,{...init,headers:{"Content-Type":"application/json",...(init?.headers||{})}});const data=await response.json().catch(()=>null);if(!response.ok)throw new Error(data?.detail?.message||data?.detail||`Request failed (${response.status})`);return data as T}
function upperBodySample(points:Landmark[],timestamp:number):BodySample|null{
 const built=buildSkeleton(points);if(!built)return null;
 const joints=Object.fromEntries(Object.entries(built.skeleton.joints).filter(([name])=>UPPER_JOINTS.has(name))) as CanonicalSkeleton["joints"];
 return {timestamp_ms:Math.max(0,Math.round(timestamp)),head:built.head,head_orientation:null,left_wrist:built.leftWrist,right_wrist:built.rightWrist,skeleton:{...built.skeleton,joints,tracked:built.skeleton.tracked.filter(name=>UPPER_JOINTS.has(name)),inferred:built.skeleton.inferred.filter(name=>UPPER_JOINTS.has(name))}};
}
export default function CombinedPerformanceCapture({projectId,sceneRunId,castMembers,productionAssets,selectedCastMemberId,onSelectedCastMemberChange,onSaved}:Props){
 const videoRef=useRef<HTMLVideoElement>(null),streamRef=useRef<MediaStream|null>(null),poseRef=useRef<PoseTracker|null>(null),faceRef=useRef<FaceTracker|null>(null),rafRef=useRef(0);
 const bodyRef=useRef<BodySample[]>([]),faceSamplesRef=useRef<FacialPerformanceSample[]>([]),categoriesRef=useRef<BlendshapeCategory[]>([]),neutralRef=useRef<FacialChannelValues|null>(null);
 const recordingRef=useRef(false),startedRef=useRef(0),lastBodyRef=useRef(0),lastFaceRef=useRef(0),lastUiRef=useRef(0);
 const [castId,setCastId]=useState(selectedCastMemberId||castMembers[0]?.id||""),[posture,setPosture]=useState<"standing"|"sitting">("standing"),[deviceId,setDeviceId]=useState(""),[devices,setDevices]=useState<MediaDeviceInfo[]>([]);
 const [active,setActive]=useState(false),[loading,setLoading]=useState(false),[bodyDetected,setBodyDetected]=useState(false),[faceDetected,setFaceDetected]=useState(false),[neutral,setNeutral]=useState(false),[consent,setConsent]=useState(false),[recording,setRecording]=useState(false),[saving,setSaving]=useState(false),[bodyCount,setBodyCount]=useState(0),[faceCount,setFaceCount]=useState(0),[pose,setPose]=useState<BodySample|null>(null),[status,setStatus]=useState("Camera not connected"),[error,setError]=useState("");
 const castIdRef=useRef(castId);castIdRef.current=castId;
 useEffect(()=>()=>{recordingRef.current=false;cancelAnimationFrame(rafRef.current);poseRef.current?.close();faceRef.current?.close();streamRef.current?.getTracks().forEach(t=>t.stop())},[]);
 async function connect(){
  setError("");setLoading(true);setStatus("Requesting external camera…");
  try{
   if(!navigator.mediaDevices?.getUserMedia)throw new Error("Camera access requires HTTPS or localhost.");
   const stream=await navigator.mediaDevices.getUserMedia({audio:false,video:deviceId?{deviceId:{exact:deviceId},width:{ideal:1920},height:{ideal:1080},frameRate:{ideal:30}}:{facingMode:"user",width:{ideal:1920},height:{ideal:1080},frameRate:{ideal:30}}});
   streamRef.current=stream;const video=videoRef.current;if(!video)throw new Error("Camera preview is unavailable.");video.srcObject=stream;await video.play();
   const all=(await navigator.mediaDevices.enumerateDevices()).filter(d=>d.kind==="videoinput");setDevices(all);setDeviceId(stream.getVideoTracks()[0]?.getSettings().deviceId||"");
   setStatus("Loading facial and upper-body trackers…");
   const load=new Function("url","return import(url)") as (url:string)=>Promise<Vision>;
   const vision=await load(`https://cdn.jsdelivr.net/npm/@mediapipe/tasks-vision@${VERSION}/+esm`),fileset=await vision.FilesetResolver.forVisionTasks(WASM);
   const makePose=async()=>{const options={baseOptions:{modelAssetPath:POSE_MODEL,delegate:"GPU"},runningMode:"VIDEO",numPoses:1,outputSegmentationMasks:false};try{return await vision.PoseLandmarker.createFromOptions(fileset,options)}catch{return await vision.PoseLandmarker.createFromOptions(fileset,{...options,baseOptions:{modelAssetPath:POSE_MODEL,delegate:"CPU"}})}};const makeFace=async()=>{const options={baseOptions:{modelAssetPath:FACE_MODEL,delegate:"GPU"},runningMode:"VIDEO",numFaces:1,outputFaceBlendshapes:true,outputFacialTransformationMatrixes:false};try{return await vision.FaceLandmarker.createFromOptions(fileset,options)}catch{return await vision.FaceLandmarker.createFromOptions(fileset,{...options,baseOptions:{modelAssetPath:FACE_MODEL,delegate:"CPU"}})}};
   const [poseTracker,faceTracker]=await Promise.all([makePose(),makeFace()]);poseRef.current=poseTracker;faceRef.current=faceTracker;categoriesRef.current=[];neutralRef.current=null;setNeutral(false);setActive(true);setStatus("Both trackers ready · frame head, shoulders, arms and hands. Sitting or standing is supported.");
   const tick=()=>{const v=videoRef.current,pt=poseRef.current,ft=faceRef.current;if(v&&v.readyState>=HTMLMediaElement.HAVE_CURRENT_DATA){const now=performance.now();
    if(pt)try{const result=pt.detectForVideo(v,now),points=result.worldLandmarks?.[0]||result.landmarks?.[0]?.map(p=>({...p,x:(p.x-.5)*2,y:(.5-p.y)*2,z:p.z*2})),sample=points?upperBodySample(points,recordingRef.current?now-startedRef.current:0):null;if(now-lastUiRef.current>80){setBodyDetected(!!sample);setPose(sample)}if(recordingRef.current&&sample&&now-lastBodyRef.current>=1000/30){lastBodyRef.current=now;bodyRef.current.push(sample);if(bodyRef.current.length%10===0)setBodyCount(bodyRef.current.length)}}catch{setStatus("Upper-body tracking paused · check framing and lighting.")}
    if(ft)try{const result=ft.detectForVideo(v,now),cats=result.faceBlendshapes?.[0]?.categories||[];categoriesRef.current=cats;if(now-lastUiRef.current>80){setFaceDetected(!!result.faceLandmarks?.length);lastUiRef.current=now}if(recordingRef.current&&cats.length&&now-lastFaceRef.current>=1000/15){lastFaceRef.current=now;faceSamplesRef.current.push(createFacialPerformanceSample(now-startedRef.current,cats,neutralRef.current));if(faceSamplesRef.current.length%5===0)setFaceCount(faceSamplesRef.current.length)}}catch{setStatus("Facial tracking paused · keep your face visible and well lit.")}
   }rafRef.current=requestAnimationFrame(tick)};rafRef.current=requestAnimationFrame(tick);
  }catch(e){poseRef.current?.close();poseRef.current=null;faceRef.current?.close();faceRef.current=null;streamRef.current?.getTracks().forEach(t=>t.stop());streamRef.current=null;setStatus("Camera not connected");setError(e instanceof Error?e.message:"Could not initialize combined capture.")}finally{setLoading(false)}
 }
 function disconnect(){if(recordingRef.current)return;cancelAnimationFrame(rafRef.current);poseRef.current?.close();poseRef.current=null;faceRef.current?.close();faceRef.current=null;streamRef.current?.getTracks().forEach(t=>t.stop());streamRef.current=null;if(videoRef.current)videoRef.current.srcObject=null;setActive(false);setBodyDetected(false);setFaceDetected(false);setPose(null);setStatus("Camera not connected")}
 function calibrate(){if(!categoriesRef.current.length)return;neutralRef.current=readFacialChannels(categoriesRef.current);setNeutral(true);setStatus("Neutral facial expression calibrated.")}
 function start(){if(!active||!bodyDetected||!faceDetected||!neutral||!castId||!consent||saving)return;bodyRef.current=[];faceSamplesRef.current=[];setBodyCount(0);setFaceCount(0);setError("");startedRef.current=performance.now();lastBodyRef.current=0;lastFaceRef.current=0;recordingRef.current=true;setRecording(true);setStatus(`Recording synchronized face + upper body · ${posture}`)}
 async function upload(url:string,samples:unknown[]){for(let offset=0,index=0;offset<samples.length;offset+=60,index++)await request(url,{method:"POST",body:JSON.stringify({chunk_index:index,samples:samples.slice(offset,offset+60)})})}
 async function stop(){
  if(!recordingRef.current)return;recordingRef.current=false;setRecording(false);setSaving(true);setError("");const body=bodyRef.current.slice(),face=faceSamplesRef.current.slice(),duration=Math.max(body[body.length-1]?.timestamp_ms||0,face[face.length-1]?.timestamp_ms||0);
  if(!body.length||!face.length){setError("Both streams need samples. Keep your face and upper body visible and record again.");setSaving(false);return}
  const cast=castMembers.find(m=>m.id===castIdRef.current);
  try{
   const bodyTake=await request<{id:string}>(`/api/projects/${projectId}/scene-runs/${sceneRunId}/takes`,{method:"POST",body:JSON.stringify({title:`Combined upper-body take · ${new Date().toLocaleString()}`,cast_member_instance_id:castIdRef.current,state_snapshot:{capture_source:"mediapipe_single_camera_face_upper_body",sample_rate_hz:30,skeleton_format:"storyforge.humanoid",skeleton_version:1,coordinate_space:"actor-local-meters",posture,performer_consent_confirmed:consent,captured:["head_pose","torso","shoulders","elbows","wrists"],estimated:["legs","feet"],tracking_model:"mediapipe_pose_landmarker_full"}})});
   const faceTake=await request<{id:string}>(`/api/projects/${projectId}/facial-takes`,{method:"POST",body:JSON.stringify({scene_run_id:sceneRunId,cast_member_instance_id:castIdRef.current,title:`Combined facial take · ${new Date().toLocaleString()}`,capture_source:"mediapipe_single_camera_face_upper_body",channel_schema:"arkit_52",neutral_calibrated:true,performer_consent_confirmed:consent,performer_name_snapshot:null})});
   await Promise.all([upload(`/api/projects/${projectId}/takes/${bodyTake.id}/capture-chunks`,body),upload(`/api/projects/${projectId}/facial-takes/${faceTake.id}/chunks`,face)]);
   await Promise.all([request(`/api/projects/${projectId}/takes/${bodyTake.id}/finalize`,{method:"POST",body:JSON.stringify({duration_ms:duration})}),request(`/api/projects/${projectId}/facial-takes/${faceTake.id}/finalize`,{method:"POST",body:JSON.stringify({duration_ms:duration,sample_count:face.length})})]);
   await request(`/api/projects/${projectId}/performance-compositions`,{method:"POST",body:JSON.stringify({scene_run_id:sceneRunId,cast_member_instance_id:castIdRef.current,body_take_id:bodyTake.id,facial_take_id:faceTake.id,body_offset_ms:0,facial_offset_ms:0,voice_asset_id:null,voice_offset_ms:0,dialogue_element_id:null,label:`Combined camera performance · ${posture}`})});
   setStatus(`Saved synchronized ${posture} face + upper-body performance for ${cast?.character_name||cast?.character_name_snapshot||"character"}.`);onSaved?.();
  }catch(e){setError(e instanceof Error?e.message:"Could not save combined performance.");setStatus("Save failed; a partial take may need cleanup before retrying.")}finally{setSaving(false)}
 }
 const cast=castMembers.find(m=>m.id===castId),asset=productionAssets.find(a=>a.target_type==="character"&&a.target_id===cast?.character_id),ready=active&&bodyDetected&&faceDetected&&neutral&&!!castId&&consent&&!saving;
 return <section className="production-panel face-capture-panel combined-performance-capture">
  <div className="casting-panel-heading"><div><div className="section-kicker">DEFAULT RECORDING MODE · SINGLE EXTERNAL CAMERA</div><h3>Face + upper-body performance</h3></div><Video size={18}/></div>
  <p className="muted-note">One camera and one recording clock capture facial expressions and upper-body acting together. Frame the performer from head to waist. Sitting and standing performances are supported; leg motion is intentionally omitted.</p>
  <div className="face-capture-toolbar">
   <label>Character<select value={castId} onChange={e=>{setCastId(e.target.value);onSelectedCastMemberChange?.(e.target.value)}} disabled={recording||saving}>{castMembers.map(m=><option key={m.id} value={m.id}>{m.character_name_snapshot||m.character_name||"Character"}</option>)}</select></label>
   <label>Posture<select value={posture} onChange={e=>setPosture(e.target.value as "standing"|"sitting")} disabled={recording||saving}><option value="standing">Standing still</option><option value="sitting">Sitting</option></select></label>
   <label>Camera<select value={deviceId} onChange={e=>setDeviceId(e.target.value)} disabled={active||recording}><option value="">Default camera</option>{devices.map(d=><option key={d.deviceId} value={d.deviceId}>{d.label||`Camera ${d.deviceId.slice(0,6)}`}</option>)}</select></label>
  </div>
  <div className="face-capture-workspace body-motion-workspace">
   <div className="face-camera-frame"><video ref={videoRef} autoPlay muted playsInline style={{transform:"scaleX(-1)"}}/><span className={`face-tracking-badge ${bodyDetected&&faceDetected?"active":""}`}>{bodyDetected&&faceDetected?"FACE + UPPER BODY TRACKED":active?"TRACKING":"OFFLINE"}</span><div className="face-camera-overlay" style={{pointerEvents:"none",opacity:bodyDetected&&faceDetected?0:1}}><Camera size={24}/><span>{active?"Keep face, shoulders, arms and hands visible.":"Connect one external camera to begin."}</span></div></div>
   <div className="face-channel-panel"><div className="motion-capture-zone-heading"><strong>Capture readiness</strong><span>{bodyDetected&&faceDetected?"Both streams live":"Waiting for both"}</span></div>
    <div className="face-channel-row"><span>Face & expression</span><div><i style={{width:faceDetected?"100%":"0%"}}/></div><b>{faceDetected?"LIVE":"—"}</b></div>
    <div className="face-channel-row"><span>Torso & shoulders</span><div><i style={{width:bodyDetected?"100%":"0%"}}/></div><b>{bodyDetected?"LIVE":"—"}</b></div>
    <div className="face-channel-row"><span>Neutral calibration</span><div><i style={{width:neutral?"100%":"0%"}}/></div><b>{neutral?"READY":"—"}</b></div>
    <p className="muted-note">Upper-body samples: {bodyCount} · Facial samples: {faceCount}</p>
   </div>
  </div>
  <div className="motion-capture-actions">{!active?<button className="primary-button" type="button" onClick={()=>void connect()} disabled={loading}>{loading?"Loading trackers…":"Connect external camera"}</button>:<button className="secondary-button" type="button" onClick={disconnect} disabled={recording||saving}>Disconnect camera</button>}<button className="secondary-button" type="button" onClick={calibrate} disabled={!active||!faceDetected||recording||saving}>Calibrate neutral face</button><span className="muted-note">{status}</span></div>
  <label className="facial-consent-control"><input type="checkbox" checked={consent} onChange={e=>setConsent(e.target.checked)} disabled={recording||saving}/> I confirm the performer has explicitly agreed to this facial and body performance recording.</label>
  <div className="motion-capture-recording"><div className="motion-capture-zone-heading"><strong>Synchronized performance session</strong><span>{saving?"Saving both streams…":recording?"Recording · body 30 fps / face 15 fps":"Ready"}</span></div>{!recording?<button className="primary-button" type="button" onClick={start} disabled={!ready}><Play size={13}/>Record face + upper body</button>:<button className="primary-button" type="button" onClick={()=>void stop()} disabled={saving}><Square size={12}/>Stop & save combined take</button>}</div>
  <LiveAvatarPreview key={castId||"procedural"} characterName={cast?.character_name_snapshot||"Performer"} modelUrl={asset?.download_url||asset?.render_url||undefined} head={pose?.head||null} headOrientation={null} leftWrist={pose?.left_wrist||null} rightWrist={pose?.right_wrist||null} skeleton={pose?.skeleton||null}/>
  {error&&<div className="casting-alert error">{error}</div>}
  <p className="muted-note">Camera video stays local and is not uploaded. Only timestamped facial channels and upper-body joint samples are saved. The two streams share one clock and are automatically composed with zero offset. Legs are deliberately omitted so directed locomotion can control them independently.</p>
 </section>;
}
