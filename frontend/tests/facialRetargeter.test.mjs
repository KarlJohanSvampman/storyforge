import test from "node:test";
import assert from "node:assert/strict";
import {autoMapFacialTargets,applyFacialChannelsToMorphTargets,createFacialRigProfile,normalizeMorphTargetName} from "../src/facialRetargeter.ts";
test("normalizes common GLB morph target naming prefixes",()=>{assert.equal(normalizeMorphTargetName("BlendShape.mouthSmile_L"),"mouthsmilel")});
test("auto maps standard and common left/right aliases without reusing targets",()=>{const p=autoMapFacialTargets(["jawOpen","eyeBlink_L","eyeBlink_R","mouthSmile_L","mouthSmile_R"]);assert.equal(p.mappings.jawOpen,"jawOpen");assert.equal(p.mappings.eyeBlinkLeft,"eyeBlink_L");assert.equal(p.mappings.eyeBlinkRight,"eyeBlink_R");assert.equal(p.mappings.mouthSmileLeft,"mouthSmile_L");assert.equal(p.mappings.mouthSmileRight,"mouthSmile_R");assert.equal(new Set(Object.values(p.mappings)).size,Object.values(p.mappings).length)});
test("applies scaled channel values to mapped morph targets and clamps output",()=>{const p=createFacialRigProfile();p.mappings.jawOpen="Jaw_Open";p.scales.jawOpen=1.5;const influences=[0];applyFacialChannelsToMorphTargets({jawOpen:.8},p,{"Jaw_Open":0},influences);assert.equal(influences[0],1)});
test("ignores unmapped or invalid morph target indices",()=>{const p=createFacialRigProfile();p.mappings.jawOpen="missing";const influences=[.25];applyFacialChannelsToMorphTargets({jawOpen:1},p,{},influences);assert.equal(influences[0],.25)});

test("saved character mapping applies exact GLB morph target names and scales",()=>{
  const profile=createFacialRigProfile("Pinned character rig");
  profile.mappings={jawOpen:"Face_MouthOpen",mouthSmileLeft:"Smile_L"};
  profile.scales={jawOpen:0.5,mouthSmileLeft:2};
  const dictionary={Face_MouthOpen:0,Smile_L:1};
  const influences=[0,0];
  applyFacialChannelsToMorphTargets({jawOpen:0.8,mouthSmileLeft:0.3},profile,dictionary,influences);
  assert.deepEqual(influences,[0.4,0.6]);
});
test("saved mappings do not silently substitute auto-detected aliases",()=>{
  const profile=createFacialRigProfile("Pinned character rig");
  profile.mappings={jawOpen:"CharacterSpecificJaw"};
  const influences=[0];
  applyFacialChannelsToMorphTargets({jawOpen:1},profile,{jawOpen:0},influences);
  assert.deepEqual(influences,[0]);
});
