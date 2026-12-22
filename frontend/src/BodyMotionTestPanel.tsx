import { useEffect, useRef, useState } from "react";
import LiveAvatarPreview from "./LiveAvatarPreview";
import { reconstructCanonicalSkeleton, type CanonicalSkeleton, type Vec3 } from "./canonicalSkeleton";
import type { SceneProductionAsset } from "./productionScene";

export type Landmark = { x: number; y: number; z: number; visibility?: number };
type PoseResult = { worldLandmarks?: Landmark[][]; landmarks?: Landmark[][] };
type PoseTracker = { detectForVideo(video: HTMLVideoElement, timestamp: number): PoseResult; close(): void };
type PoseVision = { FilesetResolver: { forVisionTasks(path: string): Promise<unknown> }; PoseLandmarker: { createFromOptions(fileset: unknown, options: Record<string, unknown>): Promise<PoseTracker> } };
type CastMember = { id: string; character_id?: string; character_name_snapshot: string; role_label_snapshot?: string };

const VERSION = "0.10.14";
const WASM = `https://cdn.jsdelivr.net/npm/@mediapipe/tasks-vision@${VERSION}/wasm`;
const MODEL = "https://storage.googleapis.com/mediapipe-models/pose_landmarker/pose_landmarker_full/float16/1/pose_landmarker_full.task";
const MIN_VISIBILITY = 0.45;

function midpoint(a: Vec3, b: Vec3): Vec3 { return { x: (a.x+b.x)/2, y: (a.y+b.y)/2, z: (a.z+b.z)/2 }; }
export function buildSkeleton(points: Landmark[]): { skeleton: CanonicalSkeleton; head: Vec3; leftWrist: Vec3 | null; rightWrist: Vec3 | null } | null {
  const valid = (index: number) => {
    const p = points[index];
    if (!p || (p.visibility ?? 1) < MIN_VISIBILITY) return null;
    // MediaPipe world landmarks are metres, centred around the hips.
    return { x: -p.x, y: p.y + 0.9, z: -p.z };
  };
  const nose = valid(0), leftShoulder = valid(11), rightShoulder = valid(12), leftElbow = valid(13), rightElbow = valid(14);
  const leftWrist = valid(15), rightWrist = valid(16), leftHip = valid(23), rightHip = valid(24);
  const leftKnee = valid(25), rightKnee = valid(26), leftAnkle = valid(27), rightAnkle = valid(28);
  if (!nose || !leftShoulder || !rightShoulder) return null;
  const pelvis = leftHip && rightHip ? midpoint(leftHip,rightHip) : {x:0,y:0.9,z:0};
  const chest = midpoint(leftShoulder,rightShoulder);
  const head = { x: nose.x, y: nose.y + 0.08, z: nose.z };
  const base = reconstructCanonicalSkeleton(head,leftWrist,rightWrist);
  const joints = {
    ...base.joints,
    pelvis,
    spine: midpoint(pelvis,chest),
    chest,
    neck: midpoint(chest,head),
    head,
    left_shoulder:leftShoulder, right_shoulder:rightShoulder,
    ...(leftElbow?{left_elbow:leftElbow}:{}), ...(rightElbow?{right_elbow:rightElbow}:{}),
    ...(leftWrist?{left_wrist:leftWrist,left_hand:leftWrist}:{}), ...(rightWrist?{right_wrist:rightWrist,right_hand:rightWrist}:{}),
    ...(leftHip?{left_hip:leftHip}:{}), ...(rightHip?{right_hip:rightHip}:{}),
    ...(leftKnee?{left_knee:leftKnee}:{}), ...(rightKnee?{right_knee:rightKnee}:{}),
    ...(leftAnkle?{left_ankle:leftAnkle,left_foot:valid(31)||leftAnkle}:{}),
    ...(rightAnkle?{right_ankle:rightAnkle,right_foot:valid(32)||rightAnkle}:{}),
  };
  const tracked = (["head","left_shoulder","right_shoulder","pelvis","chest","left_elbow","right_elbow","left_wrist","right_wrist","left_hip","right_hip","left_knee","right_knee","left_ankle","right_ankle"] as const).filter(name=>!!joints[name]);
  return { skeleton:{...base, joints, tracked:[...tracked], inferred:(Object.keys(joints) as (keyof typeof joints)[]).filter(name=>!tracked.includes(name as never))}, head, leftWrist, rightWrist };
}

export default function BodyMotionTestPanel({ castMembers, productionAssets = [], selectedCastMemberId, onSelectedCastMemberChange }: { castMembers: CastMember[]; productionAssets?: SceneProductionAsset[]; selectedCastMemberId?: string; onSelectedCastMemberChange?: (id: string) => void }) {
  const videoRef = useRef<HTMLVideoElement>(null), streamRef = useRef<MediaStream|null>(null), trackerRef = useRef<PoseTracker|null>(null), rafRef = useRef(0), lastUiRef = useRef(0);
  const [deviceId,setDeviceId] = useState(""), [devices,setDevices] = useState<MediaDeviceInfo[]>([]);
  const castId = selectedCastMemberId || castMembers[0]?.id || "";
  const [loading,setLoading] = useState(false), [active,setActive] = useState(false), [detected,setDetected] = useState(false);
  const [status,setStatus] = useState("Camera not connected"), [error,setError] = useState("");
  const [pose,setPose] = useState<ReturnType<typeof buildSkeleton>>(null);

  useEffect(()=>()=>{cancelAnimationFrame(rafRef.current);trackerRef.current?.close();streamRef.current?.getTracks().forEach(track=>track.stop())},[]);
  async function connect(){
    setError("");setLoading(true);setStatus("Requesting camera permission…");
    try{
      if(!navigator.mediaDevices?.getUserMedia) throw new Error("Camera access requires HTTPS or localhost.");
      const stream=await navigator.mediaDevices.getUserMedia({audio:false,video:deviceId?{deviceId:{exact:deviceId},width:{ideal:1280},height:{ideal:720}}:{facingMode:"user",width:{ideal:1280},height:{ideal:720}}});
      streamRef.current=stream;
      const video=videoRef.current;if(!video)throw new Error("Camera preview is unavailable.");
      video.srcObject=stream;await video.play();
      setDevices((await navigator.mediaDevices.enumerateDevices()).filter(device=>device.kind==="videoinput"));
      setDeviceId(stream.getVideoTracks()[0]?.getSettings().deviceId||"");
      setStatus("Loading body pose model…");
      const load=new Function("url","return import(url)") as (url:string)=>Promise<PoseVision>;
      const vision=await load(`https://cdn.jsdelivr.net/npm/@mediapipe/tasks-vision@${VERSION}/+esm`);
      const fileset=await vision.FilesetResolver.forVisionTasks(WASM);
      let tracker:PoseTracker;
      try{tracker=await vision.PoseLandmarker.createFromOptions(fileset,{baseOptions:{modelAssetPath:MODEL,delegate:"GPU"},runningMode:"VIDEO",numPoses:1,outputSegmentationMasks:false})}
      catch{tracker=await vision.PoseLandmarker.createFromOptions(fileset,{baseOptions:{modelAssetPath:MODEL,delegate:"CPU"},runningMode:"VIDEO",numPoses:1,outputSegmentationMasks:false})}
      trackerRef.current=tracker;setActive(true);setStatus("Body tracking · stand far enough back to show your full body");
      const tick=()=>{
        const v=videoRef.current,t=trackerRef.current;
        if(v&&t&&v.readyState>=HTMLMediaElement.HAVE_CURRENT_DATA){
          try{
            const result=t.detectForVideo(v,performance.now()),world=result.worldLandmarks?.[0],screen=result.landmarks?.[0];
            const next=world?buildSkeleton(world):screen?buildSkeleton(screen.map(p=>({...p,x:(p.x-0.5)*2,y:(0.5-p.y)*2,z:p.z*2}))):null;
            if(performance.now()-lastUiRef.current>45){lastUiRef.current=performance.now();setDetected(!!next);setPose(next)}
          }catch{setStatus("Tracking paused · check lighting and camera visibility")}
        }
        rafRef.current=requestAnimationFrame(tick);
      };
      rafRef.current=requestAnimationFrame(tick);
    }catch(cause){
      streamRef.current?.getTracks().forEach(track=>track.stop());streamRef.current=null;
      setStatus("Camera not connected");setError(cause instanceof Error?cause.message:"Could not initialize body tracking.");
    }finally{setLoading(false)}
  }
  function disconnect(){
    cancelAnimationFrame(rafRef.current);trackerRef.current?.close();trackerRef.current=null;
    streamRef.current?.getTracks().forEach(track=>track.stop());streamRef.current=null;
    if(videoRef.current)videoRef.current.srcObject=null;
    setActive(false);setDetected(false);setPose(null);setStatus("Camera not connected");
  }
  const member=castMembers.find(item=>item.id===castId);
  const asset=productionAssets.find(item=>item.target_type==="character"&&!!member?.character_id&&item.target_id===member.character_id);
  return <section className="production-panel motion-capture-panel body-motion-test-panel">
    <div className="casting-panel-heading"><div><div className="section-kicker">BODY PERFORMANCE · LIVE TEST</div><h3>Live body animation test</h3></div><span className={`production-status ${detected?"running":"prepared"}`}>{detected?"body tracked":active?"searching":"standby"}</span></div>
    <p className="muted-note">Test webcam-based full-body pose tracking and avatar retargeting in real time. This is a preview only: no motion samples are recorded or uploaded.</p>
    <div className="motion-capture-actions">
      {!active?<button type="button" className="primary-button" onClick={()=>void connect()} disabled={loading}>{loading?"Initializing…":"Connect body-tracking camera"}</button>:<button type="button" className="secondary-button" onClick={disconnect}>Disconnect camera</button>}
      <span className="muted-note">{status}</span>
    </div>
    <div className="face-capture-toolbar">
      <label>Character<select value={castId} onChange={event=>onSelectedCastMemberChange?.(event.target.value)}><option value="">Procedural avatar</option>{castMembers.map(item=><option key={item.id} value={item.id}>{item.character_name_snapshot}{item.role_label_snapshot ? ` · ${item.role_label_snapshot}` : ""}</option>)}</select></label>
      <label>Camera<select value={deviceId} onChange={event=>setDeviceId(event.target.value)} disabled={active}><option value="">Default camera</option>{devices.map(device=><option key={device.deviceId} value={device.deviceId}>{device.label||`Camera ${device.deviceId.slice(0,6)}`}</option>)}</select></label>
    </div>
    <div className="face-capture-workspace body-motion-workspace">
      <div className="face-camera-frame"><video ref={videoRef} autoPlay muted playsInline style={{transform:"scaleX(-1)"}}/>{!detected&&<div className="face-camera-overlay"><span>{active?"Looking for a full body…":"Camera preview will appear here"}</span></div>}<span className={`face-tracking-badge ${detected?"active":""}`}>{detected?"BODY TRACKED":active?"SEARCHING":"OFFLINE"}</span></div>
      <div className="face-channel-panel"><div className="motion-capture-zone-heading"><strong>Tracked body landmarks</strong><span>{pose?.skeleton.tracked.length||0} joints</span></div>{(["head","left_shoulder","right_shoulder","left_elbow","right_elbow","left_wrist","right_wrist","pelvis","left_knee","right_knee","left_ankle","right_ankle"] as const).map(name=><div className="face-channel-row" key={name}><span>{name.replace(/_/g," ")}</span><div><i style={{width:pose?.skeleton.tracked.includes(name)? "100%":"0%"}}/></div><b>{pose?.skeleton.tracked.includes(name)?"LIVE":"—"}</b></div>)}</div>
    </div>
    <div className="motion-capture-zone-heading"><strong>Live avatar retargeting</strong><span>{detected?"Following camera pose":"Waiting for pose"}</span></div>
    <LiveAvatarPreview key={castId||"procedural"} characterName={member?.character_name_snapshot||"Performer"} modelUrl={asset?.download_url||asset?.render_url||undefined} head={pose?.head||null} headOrientation={null} leftWrist={pose?.leftWrist||null} rightWrist={pose?.rightWrist||null} skeleton={pose?.skeleton||null}/>
    {error&&<div className="casting-alert error">{error}</div>}
    <p className="muted-note">MediaPipe Pose estimates the full-body skeleton from a single camera. Accuracy depends on full-body visibility, lighting, camera placement and clothing. Depth and occluded joints are estimates, not optical motion-capture measurements.</p>
  </section>;
}
