import { Buffer } from "node:buffer";

function align4(value) {
  return (value + 3) & ~3;
}

export function createHumanoidLocomotionGlb() {
  const binaryParts = [];
  const bufferViews = [];
  const accessors = [];
  let byteLength = 0;

  function addAccessor(values, componentType, type, count, options = {}) {
    const bytes = Buffer.from(values.buffer, values.byteOffset, values.byteLength);
    const offset = align4(byteLength);
    if (offset > byteLength) binaryParts.push(Buffer.alloc(offset - byteLength));
    binaryParts.push(bytes);
    byteLength = offset + bytes.length;
    const bufferView = bufferViews.length;
    bufferViews.push({ buffer: 0, byteOffset: offset, byteLength: bytes.length, ...(options.target ? { target: options.target } : {}) });
    const accessor = accessors.length;
    accessors.push({
      bufferView, componentType, count, type,
      ...(options.normalized ? { normalized: true } : {}),
      ...(options.min ? { min: options.min } : {}),
      ...(options.max ? { max: options.max } : {}),
    });
    return accessor;
  }

  const positions = addAccessor(new Float32Array([-.2, 0, 0, .2, 0, 0, 0, 1, 0]), 5126, "VEC3", 3,
    { target: 34962, min: [-.2, 0, 0], max: [.2, 1, 0] });
  const joints = addAccessor(new Uint8Array([
    0, 1, 0, 0, 0, 1, 0, 0, 0, 1, 0, 0,
  ]), 5121, "VEC4", 3, { target: 34962 });
  const weights = addAccessor(new Uint8Array([
    0, 255, 0, 0, 0, 255, 0, 0, 0, 255, 0, 0,
  ]), 5121, "VEC4", 3, { target: 34962, normalized: true });
  const indices = addAccessor(new Uint16Array([0, 1, 2]), 5123, "SCALAR", 3, { target: 34963 });
  const inverseBindMatrices = addAccessor(new Float32Array([
    1, 0, 0, 0, 0, 1, 0, 0, 0, 0, 1, 0, 0, 0, 0, 1,
    1, 0, 0, 0, 0, 1, 0, 0, 0, 0, 1, 0, 0, 0, 0, 1,
    1, 0, 0, 0, 0, 1, 0, 0, 0, 0, 1, 0, 0, 0, 0, 1,
    1, 0, 0, 0, 0, 1, 0, 0, 0, 0, 1, 0, 0, 0, 0, 1,
  ]), 5126, "MAT4", 4);
  const times = addAccessor(new Float32Array([0, 1]), 5126, "SCALAR", 2, { min: [0], max: [1] });
  const thighRotations = addAccessor(new Float32Array([
    0, 0, 0, 1, 0, 0, Math.sin(Math.PI / 4), Math.cos(Math.PI / 4),
  ]), 5126, "VEC4", 2);
  const spineRotations = addAccessor(new Float32Array([
    0, 0, 0, 1, Math.sin(Math.PI / 8), 0, 0, Math.cos(Math.PI / 8),
  ]), 5126, "VEC4", 2);

  const bin = Buffer.concat(binaryParts);
  const document = {
    asset: { version: "2.0", generator: "Storyforge GLB locomotion fixture" },
    scene: 0,
    scenes: [{ nodes: [0] }],
    nodes: [
      { name: "Armature", children: [1, 4] },
      { name: "mixamorigHips", children: [2, 3] },
      { name: "mixamorigLeftUpLeg", children: [5] },
      { name: "mixamorigSpine" },
      { name: "HumanoidMesh", mesh: 0, skin: 0 },
      { name: "mixamorigLeftLeg" },
    ],
    meshes: [{ primitives: [{
      attributes: { POSITION: positions, JOINTS_0: joints, WEIGHTS_0: weights },
      indices,
    }] }],
    skins: [{ inverseBindMatrices, skeleton: 1, joints: [1, 2, 5, 3] }],
    animations: [{
      name: "Fixture Walk",
      samplers: [
        { input: times, output: thighRotations, interpolation: "LINEAR" },
        { input: times, output: spineRotations, interpolation: "LINEAR" },
      ],
      channels: [
        { sampler: 0, target: { node: 2, path: "rotation" } },
        { sampler: 1, target: { node: 3, path: "rotation" } },
      ],
    }],
    buffers: [{ byteLength: bin.length }],
    bufferViews,
    accessors,
  };

  const json = Buffer.from(JSON.stringify(document));
  const jsonLength = align4(json.length);
  const binLength = align4(bin.length);
  const totalLength = 12 + 8 + jsonLength + 8 + binLength;
  const glb = Buffer.alloc(totalLength);
  glb.writeUInt32LE(0x46546c67, 0);
  glb.writeUInt32LE(2, 4);
  glb.writeUInt32LE(totalLength, 8);
  glb.writeUInt32LE(jsonLength, 12);
  glb.writeUInt32LE(0x4e4f534a, 16);
  json.copy(glb, 20);
  glb.fill(0x20, 20 + json.length, 20 + jsonLength);
  const binHeader = 20 + jsonLength;
  glb.writeUInt32LE(binLength, binHeader);
  glb.writeUInt32LE(0x004e4942, binHeader + 4);
  bin.copy(glb, binHeader + 8);
  return glb.buffer.slice(glb.byteOffset, glb.byteOffset + glb.byteLength);
}
