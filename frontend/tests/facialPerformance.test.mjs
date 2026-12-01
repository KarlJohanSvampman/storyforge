import test from "node:test";
import assert from "node:assert/strict";
import {FACIAL_CHANNELS,readFacialChannels,calibrateFacialChannels,createFacialPerformanceSample} from "../src/facialPerformance.ts";
test("canonical face schema exposes 52 unique channels",()=>{assert.equal(FACIAL_CHANNELS.length,52);assert.equal(new Set(FACIAL_CHANNELS).size,52)});
test("reader clamps scores and ignores unknown categories",()=>{const v=readFacialChannels([{categoryName:"jawOpen",score:1.4},{categoryName:"mouthSmileLeft",score:-.2},{categoryName:"extra",score:1}]);assert.equal(v.jawOpen,1);assert.equal(v.mouthSmileLeft,0);assert.equal(v.eyeBlinkLeft,0)});
test("neutral calibration removes resting bias without mutating source",()=>{const c=readFacialChannels([{categoryName:"jawOpen",score:.6}]),n=readFacialChannels([{categoryName:"jawOpen",score:.1}]);const v=calibrateFacialChannels(c,n);assert.ok(Math.abs(v.jawOpen-.5)<1e-9);assert.equal(c.jawOpen,.6)});
test("sample rounds timestamp and applies neutral calibration",()=>{const s=createFacialPerformanceSample(123.6,[{categoryName:"eyeBlinkLeft",score:.8}],readFacialChannels([{categoryName:"eyeBlinkLeft",score:.1}]));assert.equal(s.timestamp_ms,124);assert.ok(Math.abs(s.channels.eyeBlinkLeft-.7)<1e-9)});
