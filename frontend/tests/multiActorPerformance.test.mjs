import test from "node:test";
import assert from "node:assert/strict";
import { calculateMultiActorTimeline, sampleMultiActorPerformance } from "../src/multiActorPerformance.ts";

const pose=(x)=>({format:"storyforge.humanoid",version:1,coordinate_space:"actor-local-meters",joints:{pelvis:{x,y:1,z:0},head:{x,y:2,z:0}},tracked:["head"],inferred:["pelvis"]});
const body=(timestamp_ms,x)=>({timestamp_ms,skeleton:pose(x)});
const face=(timestamp_ms,value)=>({timestamp_ms,channels:{mouthSmileLeft:value,mouthSmileRight:value}});
const actor=(id,bodySamples,faceSamples,bodyOffset=0,faceOffset=0)=>({
 cast_member_instance_id:id,actor_label:id,body_samples:bodySamples,facial_samples:faceSamples,
 body_offset_ms:bodyOffset,facial_offset_ms:faceOffset,
});

test("builds a shared scene timeline from every actor's independently offset channels",()=>{
 const actors=[
  actor("cast-a",[body(0,0),body(1000,1)],[face(0,0),face(800,1)],100,-50),
  actor("cast-b",[body(0,2),body(1500,3)],[face(0,.2),face(500,.8)],-200,300),
 ];
 assert.deepEqual(calculateMultiActorTimeline(actors),{start_ms:-200,end_ms:1300,duration_ms:1500});
});

test("samples all actors at the exact same scene time with independent offsets",()=>{
 const actors=[
  actor("cast-a",[body(0,0),body(200,2),body(400,4),body(600,6)],[face(0,0),face(200,.2),face(400,.4),face(600,.6),face(800,.8)],0,0),
  actor("cast-b",[body(0,20),body(200,30),body(400,40)],[face(0,.2),face(200,.32),face(400,.44),face(600,.56),face(800,.68)],200,-100),
 ];
 const frames=sampleMultiActorPerformance(500,actors);
 assert.equal(frames.length,2);
 assert.equal(frames[0].frame.scene_time_ms,500);
 assert.equal(frames[1].frame.scene_time_ms,500);
 assert.equal(frames[0].frame.body.skeleton.joints.pelvis.x,5);
 assert.equal(frames[1].frame.body_time_ms,300);
 assert.equal(frames[1].frame.body.skeleton.joints.pelvis.x,35);
 assert.equal(frames[1].frame.face_time_ms,600);
 assert.equal(frames[1].frame.face.channels.mouthSmileLeft,.56);
});

test("allows a face-only or body-only actor and reports missing channels as stale",()=>{
 const frames=sampleMultiActorPerformance(250,[actor("face-only",[],[face(0,.1),face(250,.5),face(500,.9)])]);
 assert.equal(frames[0].frame.body,null);
 assert.equal(frames[0].frame.body_stale,true);
 assert.equal(frames[0].frame.face.channels.mouthSmileLeft,.5);
});

test("rejects duplicate cast-member instances and invalid sample timelines",()=>{
 assert.throws(()=>calculateMultiActorTimeline([actor("same",[body(0,0)],[]),actor("same",[],[face(0,0)])]),RangeError);
 assert.throws(()=>sampleMultiActorPerformance(0,[actor("same",[],[]),actor("same",[],[])]),RangeError);
 assert.throws(()=>calculateMultiActorTimeline([actor("bad",[body(0,0),body(0,1)],[])]),RangeError);
});
