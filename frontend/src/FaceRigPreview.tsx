import { useEffect, useMemo, useRef, useState } from "react";
import type { ChangeEvent } from "react";
import * as THREE from "three";
import { GLTFLoader } from "three/examples/jsm/loaders/GLTFLoader.js";
import { Download, FileUp, RotateCcw } from "lucide-react";
import { FACIAL_CHANNELS, type FacialChannel, type FacialChannelValues } from "./facialPerformance";
import { applyFacialChannelsToMorphTargets, autoMapFacialTargets, createFacialRigProfile, type FacialRigProfile } from "./facialRetargeter";

const LABELS:Partial<Record<FacialChannel,string>>={jawOpen:"Jaw open",eyeBlinkLeft:"Blink left",eyeBlinkRight:"Blink right",eyeWideLeft:"Eye wide left",eyeWideRight:"Eye wide right",eyeSquintLeft:"Eye squint left",eyeSquintRight:"Eye squint right",browInnerUp:"Inner brow up",browDownLeft:"Brow down left",browDownRight:"Brow down right",browOuterUpLeft:"Outer brow left",browOuterUpRight:"Outer brow right",mouthSmileLeft:"Smile left",mouthSmileRight:"Smile right",mouthFrownLeft:"Frown left",mouthFrownRight:"Frown right",mouthPucker:"Lip pucker",mouthFunnel:"Lip funnel",mouthPressLeft:"Lip press left",mouthPressRight:"Lip press right",cheekPuff:"Cheek puff",cheekSquintLeft:"Cheek raise left",cheekSquintRight:"Cheek raise right",noseSneerLeft:"Nose sneer left",noseSneerRight:"Nose sneer right",tongueOut:"Tongue out"};
type FaceMesh={mesh:THREE.Mesh;dictionary:Record<string,number>;influences:number[]};
export default function FaceRigPreview({channels,projectId,assetId,rigSignature}:{channels:FacialChannelValues|null;projectId:string;assetId:string|null;rigSignature:string|null}) {
 const hostRef=useRef<HTMLDivElement>(null),fileRef=useRef<HTMLInputElement>(null),meshesRef=useRef<FaceMesh[]>([]);
 const channelsRef=useRef(channels);channelsRef.current=channels;
 const [fileName,setFileName]=useState(""),[targetNames,setTargetNames]=useState<string[]>([]),[profile,setProfile]=useState<FacialRigProfile>(createFacialRigProfile()),[status,setStatus]=useState("Load a GLB character with facial morph targets to preview retargeting."),[busy,setBusy]=useState(false),[revision,setRevision]=useState(0),[savingProfile,setSavingProfile]=useState(false),[profileStatus,setProfileStatus]=useState("");
 const available=useMemo(()=>FACIAL_CHANNELS,[profile]);
 useEffect(()=>{
  const host=hostRef.current;if(!host)return;
  const scene=new THREE.Scene();scene.background=new THREE.Color(0x151b16);(host as any).__faceScene=scene;
  const camera=new THREE.PerspectiveCamera(35,1,.01,100);camera.position.set(0,1.35,3.2);(host as any).__faceCamera=camera;
  const renderer=new THREE.WebGLRenderer({antialias:true,alpha:false});renderer.setPixelRatio(Math.min(window.devicePixelRatio||1,2));renderer.outputColorSpace=THREE.SRGBColorSpace;host.appendChild(renderer.domElement);
  scene.add(new THREE.HemisphereLight(0xffffff,0x59604d,2));
  const key=new THREE.DirectionalLight(0xffffff,2);key.position.set(2,3,4);scene.add(key);
  const resize=()=>{const w=Math.max(1,host.clientWidth),h=Math.max(1,host.clientHeight);camera.aspect=w/h;camera.updateProjectionMatrix();renderer.setSize(w,h,false)};
  const observer=new ResizeObserver(resize);observer.observe(host);resize();
  const pending=(host as any).__pendingModel as THREE.Object3D|undefined;if(pending){scene.add(pending);(host as any).__faceModel=pending;delete (host as any).__pendingModel}let frame=0;const render=()=>{frame=requestAnimationFrame(render);for(const item of meshesRef.current)if(item.mesh.morphTargetInfluences)applyFacialChannelsToMorphTargets(channelsRef.current||{},profileRef.current,item.dictionary,item.mesh.morphTargetInfluences);renderer.render(scene,camera)};render();
  const sceneRef=scene;return()=>{cancelAnimationFrame(frame);observer.disconnect();renderer.dispose();renderer.domElement.remove();delete (host as any).__faceScene;delete (host as any).__faceCamera;delete (host as any).__faceModel;sceneRef.traverse(o=>{if(o instanceof THREE.Mesh){o.geometry.dispose();const materials=Array.isArray(o.material)?o.material:[o.material];materials.forEach(m=>m.dispose())}})};
 },[]);
 const profileRef=useRef(profile);profileRef.current=profile;
 useEffect(()=>{
  let cancelled=false;
  setRevision(0);setProfile(createFacialRigProfile());
  if(!assetId){setProfileStatus("Select a bound character asset to share this facial rig profile.");return}
  setProfileStatus("Loading shared facial rig profile…");
  fetch(`/api/projects/${projectId}/production-assets/${assetId}/facial-rig-profile`)
   .then(async response=>{if(!response.ok)throw new Error(`Profile load failed (${response.status})`);return response.json()})
   .then(data=>{if(cancelled)return;if(data){setProfile(data.profile as FacialRigProfile);setRevision(data.revision);setProfileStatus(`Shared profile revision ${data.revision} loaded · asset v${data.asset_version}`)}else setProfileStatus("No shared profile yet · auto-mapping will be saved as revision 1")})
   .catch(error=>{if(!cancelled)setProfileStatus(error instanceof Error?error.message:"Could not load shared profile")});
  return()=>{cancelled=true};
 },[projectId,assetId]);
 async function saveProfile(){
  if(!assetId)return;
  setSavingProfile(true);setProfileStatus("Saving shared facial rig profile…");
  try{
   const response=await fetch(`/api/projects/${projectId}/production-assets/${assetId}/facial-rig-profile`,{method:"PUT",headers:{"Content-Type":"application/json"},body:JSON.stringify({profile,expected_revision:revision,rig_signature:rigSignature})});
   const data=await response.json().catch(()=>null);
   if(!response.ok)throw new Error(data?.detail?.message||data?.detail||`Profile save failed (${response.status})`);
   setRevision(data.revision);setProfileStatus(`Saved shared facial rig profile · revision ${data.revision}`);
  }catch(error){setProfileStatus(error instanceof Error?error.message:"Could not save shared facial rig profile")}
  finally{setSavingProfile(false)}
 }

 async function loadModel(event:ChangeEvent<HTMLInputElement>){
  const file=event.target.files?.[0];if(!file)return;setBusy(true);setStatus("Inspecting GLB facial morph targets…");
  try{
   const loader=new GLTFLoader(),buffer=await file.arrayBuffer();
   const gltf=await new Promise<any>((resolve,reject)=>loader.parse(buffer,"",resolve,reject));
   const found:FaceMesh[]=[];const names:string[]=[];
   gltf.scene.traverse((object:THREE.Object3D)=>{const mesh=object as THREE.Mesh;if(mesh.isMesh&&mesh.morphTargetDictionary&&mesh.morphTargetInfluences){found.push({mesh,dictionary:mesh.morphTargetDictionary,influences:mesh.morphTargetInfluences});names.push(...Object.keys(mesh.morphTargetDictionary))}});
   if(!found.length)throw new Error("This GLB has no mesh morph targets. Choose a facially rigged GLB.");
   const host=hostRef.current;if(!host)throw new Error("Preview area is unavailable.");
   const scene=(host as any).__faceScene as THREE.Scene|undefined;
   if(scene){const old=(host as any).__faceModel as THREE.Object3D|undefined;if(old){scene.remove(old);old.traverse(o=>{if(o instanceof THREE.Mesh){o.geometry.dispose();(Array.isArray(o.material)?o.material:[o.material]).forEach(m=>m.dispose())}})}scene.add(gltf.scene);(host as any).__faceModel=gltf.scene}
   else { (host as any).__pendingModel=gltf.scene }
   meshesRef.current=found;const unique=[...new Set(names)].sort();setTargetNames(unique);const detectedProfile=autoMapFacialTargets(unique),savedProfile=profileRef.current;setProfile({...detectedProfile,...savedProfile,mappings:{...detectedProfile.mappings,...savedProfile.mappings},scales:{...detectedProfile.scales,...savedProfile.scales}});setFileName(file.name);setStatus(`${unique.length} morph targets found · ${Object.keys(autoMapFacialTargets(unique).mappings).length} channels auto-mapped`);
   const faceBounds=new THREE.Box3();for(const item of found)faceBounds.expandByObject(item.mesh);const faceSize=faceBounds.getSize(new THREE.Vector3()),faceCenter=faceBounds.getCenter(new THREE.Vector3()),faceScale=Math.max(faceSize.x,faceSize.y,.1);
   const hostScene=(host as any).__faceScene as THREE.Scene|undefined;if(hostScene){gltf.scene.position.sub(faceCenter);const cam=(host as any).__faceCamera as THREE.PerspectiveCamera|undefined;if(cam){cam.position.set(0,faceScale*.15,faceScale*2.8);cam.lookAt(0,0,0)}}
  }catch(e){setStatus(e instanceof Error?e.message:"Could not load GLB");}finally{setBusy(false);event.target.value=""}
 }
 function exportProfile(){const blob=new Blob([JSON.stringify(profile,null,2)],{type:"application/json"}),url=URL.createObjectURL(blob),a=document.createElement("a");a.href=url;a.download="storyforge-facial-rig-profile.json";a.click();URL.revokeObjectURL(url)}
 function reset(){setProfile(autoMapFacialTargets(targetNames))}
 return <section className="face-rig-preview">
  <div className="motion-capture-zone-heading"><strong>Character facial rig preview</strong><span>{targetNames.length? `${targetNames.length} morph targets`:"GLB not loaded"}</span></div>
  <p className="muted-note">Load a facially rigged GLB. StoryForge discovers its morph targets, suggests ARKit-channel mappings, and drives the preview from the live camera tracking.</p>
  <div className="face-rig-toolbar"><button type="button" className="secondary-button" onClick={()=>fileRef.current?.click()} disabled={busy}><FileUp size={13}/>{busy?"Loading GLB…":"Load character GLB"}</button><input ref={fileRef} type="file" accept=".glb,model/gltf-binary" hidden onChange={e=>void loadModel(e)}/><button type="button" className="secondary-button" onClick={reset} disabled={!targetNames.length}><RotateCcw size={13}/>Reset auto-mapping</button><button type="button" className="secondary-button" onClick={exportProfile} disabled={!targetNames.length}><Download size={13}/>Export facial profile</button><button type="button" className="secondary-button" onClick={()=>void saveProfile()} disabled={!assetId||!targetNames.length||savingProfile}><Download size={13}/>{savingProfile?"Saving…":"Save shared profile"}</button><span className="muted-note">{fileName}</span><span className="muted-note">{profileStatus}</span></div>
  <div className="face-rig-preview-stage" ref={hostRef}><span>{status}</span></div>
  {targetNames.length>0&&<details className="face-rig-mapping-editor"><summary>Facial morph-target mapping · {Object.values(profile.mappings).filter(Boolean).length}/{FACIAL_CHANNELS.length} mapped</summary><div className="face-rig-mapping-grid">{available.map(channel=><label key={channel}>{LABELS[channel]||channel}<select value={profile.mappings[channel]||""} onChange={e=>setProfile(p=>({...p,mappings:{...p.mappings,[channel]:e.target.value||undefined}}))}><option value="">Not mapped</option>{targetNames.map(name=><option key={name} value={name}>{name}</option>)}</select></label>)}</div></details>}
 </section>;
}
