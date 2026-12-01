import test from "node:test";
import assert from "node:assert/strict";
import { sampleCombinedPerformance } from "../src/performancePlayback.ts";

const pose=(x)=>({format:"storyforge.humanoid",version:1,coordinate_space:"actor-local-meters",joints:{pelvis:{x,y:1,z:0},head:{x,y:2,z:0}},tracked:["head"],inferred:["pelvis"]});
const body=(timestamp_ms,x)=>({timestamp_ms,skeleton:pose(x),head_orientation:{x:0,y:0,z:0,w:1}});
const face=(timestamp_ms,smile)=>({timestamp_ms,channels:{mouthSmileLeft:smile,mouthSmileRight:smile}});

test("samples body and face independently on scene time with signed offsets",()=>{
 const frame=sampleCombinedPerformance(600,[body(0,0),body(1000,2)],[face(0,0),face(500,1)],{body:100,face:-100},{maxInterpolationGapMs:1500});
 assert.equal(frame.body_time_ms,500);assert.equal(frame.face_time_ms,700);
 assert.equal(frame.body.skeleton.joints.pelvis.x,1);
 assert.equal(frame.face.channels.mouthSmileLeft,1);
});
test("interpolates face values and clamps before and after each take",()=>{
 const samples=[face(100,0.2),face(300,0.8)];
 const before=sampleCombinedPerformance(0,[],samples,{body:0,face:0});
 const after=sampleCombinedPerformance(500,[],samples,{body:0,face:0});
 assert.equal(before.face.channels.mouthSmileLeft,0.2);assert.equal(before.face_stale,true);
 assert.equal(after.face.channels.mouthSmileLeft,0.8);assert.equal(after.face_stale,true);
});
test("holds nearest sample across large gaps and marks it stale",()=>{
 const frame=sampleCombinedPerformance(400,[body(0,0),body(1000,10)],[face(0,0),face(1000,1)],{body:0,face:0},{maxInterpolationGapMs:100});
 assert.equal(frame.body.skeleton.joints.pelvis.x,0);
 assert.equal(frame.face.channels.mouthSmileLeft,0);
 assert.equal(frame.body_stale,true);assert.equal(frame.face_stale,true);
});
test("preserves tracked versus inferred joint provenance during interpolation",()=>{
 const frame=sampleCombinedPerformance(50,[body(0,0),body(100,1)],[],{body:0,face:0});
 assert.deepEqual(frame.body.skeleton.tracked,["head"]);
 assert.deepEqual(frame.body.skeleton.inferred,["pelvis"]);
});
test("rejects duplicate timestamps and invalid clock values",()=>{
 assert.throws(()=>sampleCombinedPerformance(0,[body(0,0),body(0,1)],[],{body:0,face:0}),RangeError);
 assert.throws(()=>sampleCombinedPerformance(Number.NaN,[],[],{body:0,face:0}),RangeError);
});
