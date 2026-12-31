import { useEffect, useRef, useState } from "react";
import * as THREE from "three";
import LiveAvatarPreview from "./LiveAvatarPreview";
import { reconstructCanonicalSkeleton, type CanonicalSkeleton } from "./canonicalSkeleton";
import type { SceneProductionAsset } from "./productionScene";
import type { HumanoidRigPreviewStatus } from "./humanoidRigProfiles";
import HumanoidRigProfileEditor from "./HumanoidRigProfileEditor";
import type { HumanoidRigProfile } from "./humanoidRetargeter";
import { mapActorZonePoint, mapActorZoneOrientation, isInsideActorZone } from "./actorZoneMapping";
import { loadActorZoneCalibration, saveActorZoneCalibration, deleteActorZoneCalibration, isActorZoneCalibrationProfile } from "./actorZoneCalibrationStore";

type Vec3 = { x: number; y: number; z: number };
type Quaternion = { x: number; y: number; z: number; w: number };
type XRSpaceLike = XRReferenceSpace;
type XRFrameLike = XRFrame;
type XRSessionLike = XRSession;
type XRSystemLike = XRSystem;

type TrackingState = {
  head: Vec3 | null;
  headOrientation: Quaternion | null;
  leftWrist: Vec3 | null;
  rightWrist: Vec3 | null;
  leftIndex: Vec3 | null;
  rightIndex: Vec3 | null;
  tracking: boolean;
};
type Calibration = { origin: Vec3; yaw: number };
type CaptureCastMember = { id: string; character_id?: string; character_name_snapshot: string; role_label_snapshot?: string };
type MappedPoint = { x: number; y: number; z: number };
type CaptureSample = { timestamp_ms: number; head: Vec3 | null; head_orientation: Quaternion | null; left_wrist: Vec3 | null; right_wrist: Vec3 | null; skeleton?: CanonicalSkeleton };
type CaptureTake = { id: string; take_number: number; title: string; status: string; duration_ms: number | null; sample_count: number };
type CaptureChunk = { id: string; chunk_index: number; download_url: string };
type RigProfileRevisionRecord = { revision: number; asset_version: number; profile: HumanoidRigProfile; updated_at: string; updated_by_user_id: string; rig_signature?: string | null };

const EMPTY: TrackingState = {
  head: null, headOrientation: null, leftWrist: null, rightWrist: null,
  leftIndex: null, rightIndex: null, tracking: false,
};

function mapPoint(point: Vec3 | null, calibration: Calibration | null,
                  physicalWidth: number, physicalDepth: number,
                  virtualWidth: number, virtualDepth: number): MappedPoint | null {
  return mapActorZonePoint(point, calibration, { physicalWidth, physicalDepth, virtualWidth, virtualDepth });
}

function insideZone(point: MappedPoint | null, virtualWidth: number, virtualDepth: number): boolean {
  return isInsideActorZone(point, virtualWidth, virtualDepth);
}

function percent(value: number, extent: number): number {
  return Math.max(0, Math.min(100, 50 + value / extent * 100));
}

export default function MotionCaptureSetup({ projectId, sceneRunId, castMembers, productionAssets = [], selectedCastMemberId, onSelectedCastMemberChange }: { projectId: string; sceneRunId: string; castMembers: CaptureCastMember[]; productionAssets?: SceneProductionAsset[]; selectedCastMemberId?: string; onSelectedCastMemberChange?: (id: string) => void }) {
  const [captureTakeId, setCaptureTakeId] = useState("");
  const [captureStatus, setCaptureStatus] = useState<"idle" | "recording" | "uploading">("idle");
  const [captureTakes, setCaptureTakes] = useState<CaptureTake[]>([]);
  const [replaySamples, setReplaySamples] = useState<CaptureSample[]>([]);
  const [replaySample, setReplaySample] = useState<CaptureSample | null>(null);
  const [replayPlaying, setReplayPlaying] = useState(false);
  const [replayPlayhead, setReplayPlayhead] = useState(0);
  const captureTakeRef = useRef("");
  const captureStartedRef = useRef(0);
  const captureLastSampleRef = useRef(0);
  const captureBufferRef = useRef<CaptureSample[]>([]);
  const captureChunkIndexRef = useRef(0);
  const uploadChainRef = useRef<Promise<void>>(Promise.resolve());
  const uploadErrorRef = useRef("");
  const recordingRef = useRef(false);
  const viewportRef = useRef<HTMLDivElement>(null);
  const rendererRef = useRef<THREE.WebGLRenderer | null>(null);
  const cameraRef = useRef<THREE.PerspectiveCamera | null>(null);
  const zoneGroupRef = useRef<THREE.Group | null>(null);
  const markerRefs = useRef<{ head: THREE.Mesh; left: THREE.Mesh; right: THREE.Mesh } | null>(null);
  const boundaryRefs = useRef<{ physical: THREE.LineLoop; virtual: THREE.LineLoop } | null>(null);
  const sessionRef = useRef<XRSessionLike | null>(null);
  const referenceSpaceRef = useRef<XRSpaceLike | null>(null);
  const calibrationRef = useRef<Calibration | null>(null);
  const calibrationsByCastMemberRef = useRef<Record<string, Calibration>>({});
  const calibrationRevisionsRef = useRef<Record<string, number>>({});
  const calibrationHydratedRef = useRef<Record<string, boolean>>({});
  const skipNextCalibrationSyncRef = useRef(false);
  const calibrationSaveQueueRef = useRef<Promise<void>>(Promise.resolve());
  const activeCastMemberId = selectedCastMemberId ?? castMembers[0]?.id ?? "";
  const latestRef = useRef<TrackingState>(EMPTY);
  const lastUiUpdateRef = useRef(0);
  const [tracking, setTracking] = useState<TrackingState>(EMPTY);
  const [rigProfile, setRigProfile] = useState<HumanoidRigProfile | null>(null);
  const [rigProfileRevision, setRigProfileRevision] = useState(0);
  const [rigProfileHistory, setRigProfileHistory] = useState<RigProfileRevisionRecord[]>([]);
  const [rigProfileSaveState, setRigProfileSaveState] = useState("No saved profile loaded");
  const rigProfileRevisionsByAssetRef = useRef<Record<string, number>>({});
  const rigProfileSaveQueueRef = useRef<Promise<void>>(Promise.resolve());
  const [rigStatus, setRigStatus] = useState<HumanoidRigPreviewStatus>({
    message: "No bound character model · procedural preview",
    boneNames: [],
    matchedSegments: [],
    missingSegments: [],
  });
  const selectedCharacterId = castMembers.find(member => member.id === activeCastMemberId)?.character_id || activeCastMemberId;
  const selectedCharacterAsset = productionAssets.find(asset => asset.target_type === "character" && asset.target_id === selectedCharacterId);
  const selectedRigAssetId = selectedCharacterAsset?.asset_id || null;

  useEffect(() => {
    let alive = true;
    setRigProfileRevision(0);
    setRigProfileHistory([]);
    setRigProfile(null);
    if (!selectedRigAssetId) {
      setRigProfileSaveState("Select a character with a bound production model to save a shared rig profile");
      return () => { alive = false; };
    }
    setRigProfileSaveState("Loading shared rig profile…");
    const endpoint = `/api/projects/${projectId}/production-assets/${selectedRigAssetId}/rig-profile`;
    void (async () => {
      try {
        const response = await fetch(endpoint);
        if (!response.ok) throw new Error(`Rig profile request failed (${response.status})`);
        const saved = await response.json() as RigProfileRevisionRecord | null;
        if (!alive) return;
        if (saved) {
          rigProfileRevisionsByAssetRef.current[selectedRigAssetId] = saved.revision;
          setRigProfileRevision(saved.revision);
          setRigProfile(saved.profile);
          const historyResponse = await fetch(endpoint + "/versions");
          const history = historyResponse.ok ? await historyResponse.json() as RigProfileRevisionRecord[] : [saved];
          if (!alive) return;
          setRigProfileHistory(history);
          setRigProfileSaveState(`Shared profile revision ${saved.revision}`);
          return;
        }
        // One-time migration of profiles created by M2.3.8 in this browser.
        const legacyKey = `storyforge.rig-profile.v1:${selectedCharacterId}`;
        const legacy = localStorage.getItem(legacyKey);
        if (legacy) {
          const parsed = JSON.parse(legacy) as HumanoidRigProfile;
          const migrated = await fetch(endpoint, {
            method: "PUT",
            headers: { "Content-Type": "application/json" },
            body: JSON.stringify({ profile: parsed, expected_revision: 0 }),
          });
          if (migrated.ok) {
            const result = await migrated.json() as RigProfileRevisionRecord;
            if (!alive) return;
            rigProfileRevisionsByAssetRef.current[selectedRigAssetId] = result.revision;
            setRigProfileRevision(result.revision);
            setRigProfile(result.profile);
            setRigProfileHistory([result]);
            setRigProfileSaveState(`Migrated local profile · shared revision ${result.revision}`);
            return;
          }
          if (migrated.status === 409) {
            const latestResponse = await fetch(endpoint);
            if (latestResponse.ok) {
              const latest = await latestResponse.json() as RigProfileRevisionRecord | null;
              if (alive && latest) {
                rigProfileRevisionsByAssetRef.current[selectedRigAssetId] = latest.revision;
                setRigProfileRevision(latest.revision);
                setRigProfile(latest.profile);
                const historyResponse = await fetch(endpoint + "/versions");
                if (historyResponse.ok) setRigProfileHistory(await historyResponse.json() as RigProfileRevisionRecord[]);
                setRigProfileSaveState(`Loaded collaborator's profile · revision ${latest.revision}`);
                return;
              }
            }
          }
          setRigProfile(parsed);
          setRigProfileSaveState("Legacy profile retained locally · shared migration needs attention");
          return;
        }
        setRigProfileSaveState("No shared rig profile yet · automatic detection active");
      } catch (error) {
        if (!alive) return;
        const legacy = selectedCharacterId ? localStorage.getItem(`storyforge.rig-profile.v1:${selectedCharacterId}`) : null;
        if (legacy) {
          try { setRigProfile(JSON.parse(legacy) as HumanoidRigProfile); } catch { /* Ignore malformed legacy browser data. */ }
        }
        setRigProfileSaveState(error instanceof Error ? `Shared profile unavailable: ${error.message}` : "Shared profile unavailable");
      }
    })();
    return () => { alive = false; };
  }, [projectId, selectedRigAssetId, selectedCharacterId]);

  function saveRigProfile(profile: HumanoidRigProfile) {
    setRigProfile(profile);
    const assignedBones = profile.bindings.map(binding => binding.bone);
    if (new Set(assignedBones).size !== assignedBones.length) {
      setRigProfileSaveState("Resolve duplicate bone assignments before saving the shared profile");
      return;
    }
    if (selectedCharacterId) localStorage.setItem(`storyforge.rig-profile.v1:${selectedCharacterId}`, JSON.stringify(profile));
    if (!selectedRigAssetId) {
      setRigProfileSaveState("Saved locally only · bind a character asset for collaborator sync");
      return;
    }
    const assetId = selectedRigAssetId;
    const endpoint = `/api/projects/${projectId}/production-assets/${assetId}/rig-profile`;
    setRigProfileSaveState("Saving shared profile…");
    rigProfileSaveQueueRef.current = rigProfileSaveQueueRef.current.then(async () => {
      const response = await fetch(endpoint, {
        method: "PUT",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({
          profile,
          expected_revision: rigProfileRevisionsByAssetRef.current[assetId] ?? 0,
          rig_signature: rigStatus.boneNames.slice().sort().join("|").slice(0, 128) || null,
        }),
      });
      const body = await response.json().catch(() => null);
      if (!response.ok) throw new Error(body?.detail?.message || body?.detail || `Save failed (${response.status})`);
      const saved = body as RigProfileRevisionRecord;
      rigProfileRevisionsByAssetRef.current[assetId] = saved.revision;
      if (assetId === selectedRigAssetId) setRigProfileHistory(current => [saved, ...current.filter(item => item.revision !== saved.revision)]);
      if (selectedRigAssetId === assetId) {
        setRigProfileRevision(saved.revision);
        setRigProfileSaveState(`Saved to production · revision ${saved.revision}`);
      }
    }).catch(error => {
      setRigProfileSaveState(error instanceof Error ? error.message : "Could not save shared rig profile");
    });
  }
  const [calibrated, setCalibrated] = useState(false);
  const [supported, setSupported] = useState<boolean | null>(null);
  const [physicalWidth, setPhysicalWidth] = useState(2.5);
  const [physicalDepth, setPhysicalDepth] = useState(2.5);
  const [virtualWidth, setVirtualWidth] = useState(2.5);
  const [virtualDepth, setVirtualDepth] = useState(2.5);
  const [status, setStatus] = useState("Not connected");
  const [error, setError] = useState("");

  function applyCalibrationProfile(profile: { calibration: Calibration; dimensions: { physicalWidth: number; physicalDepth: number; virtualWidth: number; virtualDepth: number } }) {
    skipNextCalibrationSyncRef.current = true;
    calibrationRef.current = profile.calibration;
    setPhysicalWidth(profile.dimensions.physicalWidth);
    setPhysicalDepth(profile.dimensions.physicalDepth);
    setVirtualWidth(profile.dimensions.virtualWidth);
    setVirtualDepth(profile.dimensions.virtualDepth);
    setCalibrated(true);
    zoneGroupRef.current?.position.set(profile.calibration.origin.x, 0, profile.calibration.origin.z);
    zoneGroupRef.current?.rotation.set(0, profile.calibration.yaw, 0);
  }

  async function restoreCalibrationForCastMember(castMemberId: string) {
    if (!castMemberId) {
      calibrationRef.current = null;
      setCalibrated(false);
      return;
    }
    calibrationHydratedRef.current[castMemberId] = false;
    const local = loadActorZoneCalibration(localStorage, projectId, castMemberId);
    if (local) applyCalibrationProfile(local);
    else {
      const fallback = calibrationsByCastMemberRef.current[castMemberId] || null;
      calibrationRef.current = fallback;
      setCalibrated(!!fallback);
      zoneGroupRef.current?.position.set(fallback?.origin.x ?? 0, 0, fallback?.origin.z ?? 0);
      zoneGroupRef.current?.rotation.set(0, fallback?.yaw ?? 0, 0);
    }
    try {
      const endpoint = `/api/projects/${projectId}/cast-members/${castMemberId}/actor-zone-calibration`;
      const response = await fetch(endpoint);
      if (!response.ok) throw new Error(`Shared calibration request failed (${response.status})`);
      const saved = await response.json() as { revision: number; profile: unknown } | null;
      if (saved && isActorZoneCalibrationProfile(saved.profile) &&
          saved.profile.projectId === projectId && saved.profile.castMemberId === castMemberId) {
        calibrationRevisionsRef.current[castMemberId] = saved.revision;
        applyCalibrationProfile(saved.profile);
        saveActorZoneCalibration(localStorage, saved.profile);
        setStatus(`Shared calibration revision ${saved.revision} loaded`);
        calibrationHydratedRef.current[castMemberId] = true;
        return;
      }
      calibrationRevisionsRef.current[castMemberId] = 0;
      if (local) {
        const migrated = await fetch(endpoint, {
          method: "PUT",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify({ expected_revision: 0, profile: local }),
        });
        if (migrated.ok) {
          const result = await migrated.json() as { revision: number };
          calibrationRevisionsRef.current[castMemberId] = result.revision;
          skipNextCalibrationSyncRef.current = true;
          setStatus(`Local calibration synced to project · revision ${result.revision}`);
        } else if (migrated.status === 409) {
          setStatus("A collaborator saved a calibration · reselect this character to load it");
        }
      }
      calibrationHydratedRef.current[castMemberId] = true;
    } catch (cause) {
      calibrationHydratedRef.current[castMemberId] = true;
      setStatus(cause instanceof Error ? `Shared calibration unavailable · using this browser: ${cause.message}` : "Shared calibration unavailable · using this browser");
    }
  }

  async function saveSharedCalibration(castMemberId: string, profile: ReturnType<typeof saveActorZoneCalibration>) {
    const endpoint = `/api/projects/${projectId}/cast-members/${castMemberId}/actor-zone-calibration`;
    calibrationSaveQueueRef.current = calibrationSaveQueueRef.current.then(async () => {
      const response = await fetch(endpoint, {
        method: "PUT",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ expected_revision: calibrationRevisionsRef.current[castMemberId] ?? 0, profile }),
      });
      const body = await response.json().catch(() => null);
      if (response.status === 409) {
        throw new Error("A collaborator changed this calibration. Reselect the character to load the latest shared revision.");
      }
      if (!response.ok) throw new Error(body?.detail || `Shared calibration save failed (${response.status})`);
      calibrationRevisionsRef.current[castMemberId] = body.revision;
      if (castMemberId === activeCastMemberId) setStatus(`Shared calibration saved · revision ${body.revision}`);
    }).catch(cause => {
      setError(cause instanceof Error ? cause.message : "Could not save shared calibration.");
    });
    await calibrationSaveQueueRef.current;
  }

  useEffect(() => {
    void restoreCalibrationForCastMember(activeCastMemberId);
  }, [projectId, activeCastMemberId]);

  useEffect(() => {
    if (skipNextCalibrationSyncRef.current) { skipNextCalibrationSyncRef.current = false; return; }
    if (!activeCastMemberId || !calibrationHydratedRef.current[activeCastMemberId] || !calibrationRef.current) return;
    try {
      const profile = saveActorZoneCalibration(localStorage, {
        projectId,
        castMemberId: activeCastMemberId,
        calibration: calibrationRef.current,
        dimensions: { physicalWidth, physicalDepth, virtualWidth, virtualDepth },
      });
      void saveSharedCalibration(activeCastMemberId, profile);
    } catch {
      setError("Calibration is active, but this browser could not persist it.");
    }
  }, [projectId, activeCastMemberId, physicalWidth, physicalDepth, virtualWidth, virtualDepth]);

  async function captureApi<T>(path: string, init?: RequestInit): Promise<T> {
    const response = await fetch(path, { ...init, headers: { "Content-Type": "application/json", ...(init?.headers || {}) } });
    if (!response.ok) {
      const body = await response.json().catch(() => null);
      throw new Error(body?.detail || `Capture request failed (${response.status})`);
    }
    return response.json() as Promise<T>;
  }
  async function refreshCaptureTakes() {
    setCaptureTakes(await captureApi<CaptureTake[]>(`/api/projects/${projectId}/capture-takes`));
  }
  function enqueueCaptureChunk(samples: CaptureSample[]) {
    if (!samples.length || !captureTakeRef.current) return;
    const chunkIndex = captureChunkIndexRef.current++;
    const takeId = captureTakeRef.current;
    uploadChainRef.current = uploadChainRef.current.then(async () => {
      await captureApi(`/api/projects/${projectId}/takes/${takeId}/capture-chunks`, {
        method: "POST", body: JSON.stringify({ chunk_index: chunkIndex, samples }),
      });
    }).catch(cause => {
      uploadErrorRef.current = cause instanceof Error ? cause.message : "Could not upload capture samples.";
      setError(uploadErrorRef.current);
    });
  }
  function queueCaptureSample(sample: CaptureSample) {
    captureBufferRef.current.push(sample);
    if (captureBufferRef.current.length >= 60) enqueueCaptureChunk(captureBufferRef.current.splice(0, 60));
  }
  async function beginCapture() {
    if (!sessionRef.current || !tracking.tracking || !calibrated || !activeCastMemberId) {
      setError("Connect Quest, select a character and calibrate the capture zone before Action.");
      return;
    }
    setError("");
    try {
      const take = await captureApi<{ id: string }>(`/api/projects/${projectId}/scene-runs/${sceneRunId}/takes`, {
        method: "POST",
        body: JSON.stringify({
          title: `Quest performance · ${new Date().toLocaleString()}`,
          cast_member_instance_id: activeCastMemberId,
          state_snapshot: {
            capture_source: "webxr_quest_head_and_hands", sample_rate_hz: 30,
            skeleton_format: "storyforge.humanoid", skeleton_version: 1, coordinate_space: "actor-local-meters",
            calibration: calibrationRef.current ? { ...calibrationRef.current, origin: { ...calibrationRef.current.origin } } : null,
            actor_zone_calibration_version: 1,
            calibrated_cast_member_instance_id: activeCastMemberId,
            physical_zone_m: { width: physicalWidth, depth: physicalDepth },
            virtual_zone_m: { width: virtualWidth, depth: virtualDepth },
            captured: ["head_pose", "head_orientation", "left_wrist", "right_wrist"],
            estimated: ["elbows", "pelvis", "legs"],
          },
        }),
      });
      captureTakeRef.current = take.id;
      setCaptureTakeId(take.id);
      captureStartedRef.current = performance.now();
      captureLastSampleRef.current = 0;
      captureBufferRef.current = [];
      captureChunkIndexRef.current = 0;
      uploadErrorRef.current = "";
      uploadChainRef.current = Promise.resolve();
      recordingRef.current = true;
      setReplaySamples([]); setReplaySample(null); setReplayPlaying(false);
      setCaptureStatus("recording");
    } catch (cause) {
      setError(cause instanceof Error ? cause.message : "Could not start the performance take.");
    }
  }
  async function cutCapture() {
    if (!recordingRef.current || !captureTakeRef.current) return;
    recordingRef.current = false;
    setCaptureStatus("uploading");
    enqueueCaptureChunk(captureBufferRef.current.splice(0));
    try {
      await uploadChainRef.current;
      if (uploadErrorRef.current) throw new Error(uploadErrorRef.current);
      const duration = Math.max(0, Math.round(performance.now() - captureStartedRef.current));
      await captureApi(`/api/projects/${projectId}/takes/${captureTakeRef.current}/finalize`, {
        method: "POST", body: JSON.stringify({ duration_ms: duration }),
      });
      await refreshCaptureTakes();
      setCaptureStatus("idle"); setStatus("Take saved · ready for playback");
    } catch (cause) {
      setCaptureStatus("idle");
      setError(cause instanceof Error ? cause.message : "Could not finalize the performance take.");
    }
  }
  async function loadCaptureTake(takeId: string) {
    if (!takeId) return;
    setError(""); setReplayPlaying(false);
    try {
      const chunks = await captureApi<CaptureChunk[]>(`/api/projects/${projectId}/takes/${takeId}/capture-chunks`);
      const groups = await Promise.all(chunks.map(chunk => captureApi<{ samples: CaptureSample[] }>(chunk.download_url)));
      const samples = groups.flatMap(group => group.samples).sort((a, b) => a.timestamp_ms - b.timestamp_ms);
      setReplaySamples(samples); setReplaySample(samples[0] || null); setReplayPlayhead(0); setCaptureTakeId(takeId);
      if (!samples.length) setError("This take contains no body capture samples.");
    } catch (cause) {
      setError(cause instanceof Error ? cause.message : "Could not load the recorded take.");
    }
  }
  useEffect(() => {
    void refreshCaptureTakes().catch(cause => setError(cause instanceof Error ? cause.message : "Could not load saved capture takes."));
  }, [projectId]);
  useEffect(() => {
    if (!replayPlaying || !replaySamples.length) return;
    const lastTimestamp = replaySamples[replaySamples.length - 1].timestamp_ms;
    const startedAt = performance.now() - replayPlayhead;
    const timer = window.setInterval(() => {
      const elapsed = Math.min(lastTimestamp, performance.now() - startedAt);
      let low = 0, high = replaySamples.length - 1;
      while (low < high) {
        const middle = Math.floor((low + high + 1) / 2);
        if (replaySamples[middle].timestamp_ms <= elapsed) low = middle; else high = middle - 1;
      }
      setReplayPlayhead(elapsed); setReplaySample(replaySamples[low]);
      if (elapsed >= lastTimestamp) setReplayPlaying(false);
    }, 33);
    return () => window.clearInterval(timer);
  }, [replayPlaying, replaySamples]);


  useEffect(() => {
    const host = viewportRef.current;
    if (!host) return;
    const scene = new THREE.Scene();
    scene.background = new THREE.Color(0x111711);
    const camera = new THREE.PerspectiveCamera(55, 1, 0.1, 100);
    camera.position.set(0, 2.2, 5.5);
    camera.lookAt(0, 1, 0);
    cameraRef.current = camera;
    const renderer = new THREE.WebGLRenderer({ antialias: true, alpha: false });
    renderer.setPixelRatio(Math.min(window.devicePixelRatio, 2));
    renderer.setSize(host.clientWidth || 640, 260);
    renderer.xr.enabled = true;
    renderer.xr.setReferenceSpaceType("local-floor");
    host.appendChild(renderer.domElement);
    rendererRef.current = renderer;

    scene.add(new THREE.HemisphereLight(0xdde8d6, 0x343c32, 2));
    const key = new THREE.DirectionalLight(0xffe6c1, 2.2);
    key.position.set(-3, 7, 4);
    scene.add(key);
    const floor = new THREE.Mesh(new THREE.PlaneGeometry(40, 40), new THREE.MeshStandardMaterial({ color: 0x222b22, roughness: 1 }));
    floor.rotation.x = -Math.PI / 2;
    floor.position.y = -0.015;
    scene.add(floor);
    const zone = new THREE.Group();
    scene.add(zone);
    zoneGroupRef.current = zone;
    if (calibrationRef.current) {
      zone.position.set(calibrationRef.current.origin.x, 0, calibrationRef.current.origin.z);
      zone.rotation.set(0, calibrationRef.current.yaw, 0);
    }

    const addBoundary = (width: number, depth: number, color: number, y: number) => {
      const points = [
        new THREE.Vector3(-width / 2, y, -depth / 2),
        new THREE.Vector3(width / 2, y, -depth / 2),
        new THREE.Vector3(width / 2, y, depth / 2),
        new THREE.Vector3(-width / 2, y, depth / 2),
      ];
      const line = new THREE.LineLoop(new THREE.BufferGeometry().setFromPoints(points), new THREE.LineBasicMaterial({ color }));
      zone.add(line);
      return line;
    };
    boundaryRefs.current = {
      physical: addBoundary(physicalWidth, physicalDepth, 0x9fc56e, 0.025),
      virtual: addBoundary(virtualWidth, virtualDepth, 0x65b5e8, 0.04),
    };
    const grid = new THREE.GridHelper(12, 24, 0x53634d, 0x354334);
    grid.position.y = 0.005;
    zone.add(grid);
    const marker = (color: number, radius: number) => {
      const mesh = new THREE.Mesh(new THREE.SphereGeometry(radius, 16, 12), new THREE.MeshStandardMaterial({ color, emissive: color, emissiveIntensity: 0.15 }));
      mesh.visible = false;
      zone.add(mesh);
      return mesh;
    };
    const headMarker = marker(0xf0cf79, 0.13);
    const leftMarker = marker(0x70b9e8, 0.09);
    const rightMarker = marker(0xc18be8, 0.09);
    markerRefs.current = { head: headMarker, left: leftMarker, right: rightMarker };
    renderer.setAnimationLoop(() => renderer.render(scene, camera));

    const resize = () => {
      if (!host.clientWidth) return;
      camera.aspect = host.clientWidth / 260;
      camera.updateProjectionMatrix();
      renderer.setSize(host.clientWidth, 260);
    };
    const observer = new ResizeObserver(resize);
    observer.observe(host);
    return () => {
      observer.disconnect();
      renderer.setAnimationLoop(null);
      renderer.dispose();
      host.removeChild(renderer.domElement);
      rendererRef.current = null;
      cameraRef.current = null;
      zoneGroupRef.current = null;
      markerRefs.current = null;
      boundaryRefs.current = null;
    };
  }, []);

  useEffect(() => {
    let active = true;
    const xr = (navigator as Navigator & { xr?: XRSystemLike }).xr;
    if (!xr) { setSupported(false); return; }
    xr.isSessionSupported?.("immersive-vr")
      .then(value => { if (active) setSupported(value); })
      .catch(() => { if (active) setSupported(false); });
    return () => { active = false; };
  }, []);

  useEffect(() => () => {
    recordingRef.current = false;
    const session = sessionRef.current;
    sessionRef.current = null;
    if (session) void session.end().catch(() => undefined);
  }, []);

  async function connect() {
    setError("");
    const xr = (navigator as Navigator & { xr?: XRSystemLike }).xr;
    if (!xr) { setError("WebXR is unavailable in this browser. Open StoryForge in a WebXR-compatible browser on the headset."); return; }
    let pendingSession: XRSessionLike | null = null;
    try {
      const session = await xr.requestSession("immersive-vr", {
        requiredFeatures: ["local-floor"],
        optionalFeatures: ["hand-tracking"],
      });
      pendingSession = session;
      const referenceSpace = await session.requestReferenceSpace("local-floor");
      cameraRef.current?.position.set(0, 0, 0);
      cameraRef.current?.rotation.set(0, 0, 0);
      await rendererRef.current?.xr.setSession(session as never);
      sessionRef.current = session;
      referenceSpaceRef.current = referenceSpace;
      setStatus("Headset connected · waiting for tracking");
      session.addEventListener("end", () => {
        if (sessionRef.current === session) sessionRef.current = null;
        referenceSpaceRef.current = null;
        latestRef.current = EMPTY;
        calibrationRef.current = null;
        calibrationsByCastMemberRef.current = {};
        setCalibrated(false);
        cameraRef.current?.position.set(0, 2.2, 5.5);
        cameraRef.current?.lookAt(0, 1, 0);
        setTracking(EMPTY);
        setStatus("Disconnected");
      }, { once: true });

      const tick = (_time: number, frame: XRFrameLike) => {
        if (sessionRef.current !== session) return;
        const space = referenceSpaceRef.current;
        const viewer = space ? frame.getViewerPose(space) : null;
        if (viewer && space) {
          const next: TrackingState = { ...EMPTY, tracking: true, head: viewer.transform.position, headOrientation: viewer.transform.orientation };
          for (const source of Array.from(session.inputSources)) {
            if (!source.hand) continue;
            const side = source.handedness === "left" ? "left" : source.handedness === "right" ? "right" : null;
            if (!side) continue;
            const wrist = source.hand.get("wrist");
            const index = source.hand.get("index-finger-tip");
            const getJointPose = typeof frame.getJointPose === "function" ? frame.getJointPose.bind(frame) : null;
            const wristPose = wrist && getJointPose ? getJointPose(wrist, space) : null;
            const indexPose = index && getJointPose ? getJointPose(index, space) : null;
            if (side === "left") {
              next.leftWrist = wristPose?.transform.position || null;
              next.leftIndex = indexPose?.transform.position || null;
            } else {
              next.rightWrist = wristPose?.transform.position || null;
              next.rightIndex = indexPose?.transform.position || null;
            }
          }
          latestRef.current = next;
          if (recordingRef.current && calibrationRef.current && _time - captureLastSampleRef.current >= 1000 / 30) {
            captureLastSampleRef.current = _time;
            queueCaptureSample({
              timestamp_ms: Math.max(0, Math.round(_time - captureStartedRef.current)),
              head: mapPoint(next.head, calibrationRef.current, physicalWidth, physicalDepth, virtualWidth, virtualDepth),
              head_orientation: next.headOrientation,
              left_wrist: mapPoint(next.leftWrist, calibrationRef.current, physicalWidth, physicalDepth, virtualWidth, virtualDepth),
              right_wrist: mapPoint(next.rightWrist, calibrationRef.current, physicalWidth, physicalDepth, virtualWidth, virtualDepth),
              skeleton: reconstructCanonicalSkeleton(
                mapPoint(next.head, calibrationRef.current, physicalWidth, physicalDepth, virtualWidth, virtualDepth),
                mapPoint(next.leftWrist, calibrationRef.current, physicalWidth, physicalDepth, virtualWidth, virtualDepth),
                mapPoint(next.rightWrist, calibrationRef.current, physicalWidth, physicalDepth, virtualWidth, virtualDepth),
              ),
            });
          }
          if (_time - lastUiUpdateRef.current >= 80) {
            lastUiUpdateRef.current = _time;
            setTracking(next);
          }
          setStatus(next.leftWrist || next.rightWrist ? "Head and hand tracking active" : "Head tracking active · enable hand tracking");
        } else {
          latestRef.current = EMPTY;
          if (_time - lastUiUpdateRef.current >= 80) {
            lastUiUpdateRef.current = _time;
            setTracking(EMPTY);
          }
          setStatus("Head tracking temporarily unavailable");
        }
        session.requestAnimationFrame(tick);
      };
      session.requestAnimationFrame(tick);
    } catch (cause) {
      if (pendingSession) await pendingSession.end().catch(() => undefined);
      await rendererRef.current?.xr.setSession(null).catch(() => undefined);
      cameraRef.current?.position.set(0, 2.2, 5.5);
      cameraRef.current?.lookAt(0, 1, 0);
      setError(cause instanceof Error ? cause.message : "Could not start the WebXR session.");
      setStatus("Connection failed");
    }
  }

  async function disconnect() {
    const session = sessionRef.current;
    sessionRef.current = null;
    referenceSpaceRef.current = null;
    if (session) await session.end().catch(() => undefined);
    await rendererRef.current?.xr.setSession(null);
    cameraRef.current?.position.set(0, 2.2, 5.5);
    cameraRef.current?.lookAt(0, 1, 0);
    latestRef.current = EMPTY;
    calibrationRef.current = null;
    calibrationsByCastMemberRef.current = {};
    setCalibrated(false);
    setTracking(EMPTY);
    setStatus("Disconnected");
  }

  function calibrate() {
    const head = latestRef.current.head;
    if (!head) { setError("Head tracking has not supplied a pose yet."); return; }
    const orientation = latestRef.current.headOrientation;
    if (!orientation) { setError("Head orientation is not available yet."); return; }
    const { x, y, z, w } = orientation;
    const yaw = Math.atan2(2 * (w * y + x * z), 1 - 2 * (y * y + z * z));
    calibrationRef.current = { origin: { x: head.x, y: 0, z: head.z }, yaw };
    if (activeCastMemberId) {
      calibrationsByCastMemberRef.current[activeCastMemberId] = calibrationRef.current;
      try {
        const profile = saveActorZoneCalibration(localStorage, {
          projectId,
          castMemberId: activeCastMemberId,
          calibration: calibrationRef.current,
          dimensions: { physicalWidth, physicalDepth, virtualWidth, virtualDepth },
        });
        void saveSharedCalibration(activeCastMemberId, profile);
      } catch {
        setError("Calibration is active, but this browser could not persist it.");
      }
    }
    zoneGroupRef.current?.position.set(head.x, 0, head.z);
    zoneGroupRef.current?.rotation.set(0, yaw, 0);
    setCalibrated(true);
    setError("");
    setStatus("Character zone calibrated · move within the marked square");
  }

  function selectCastMember(id: string) {
    onSelectedCastMemberChange?.(id);
    restoreCalibrationForCastMember(id);
  }

  async function resetActorZoneCalibration() {
    const castMemberId = activeCastMemberId;
    calibrationRef.current = null;
    setCalibrated(false);
    if (castMemberId) {
      await calibrationSaveQueueRef.current;
      delete calibrationsByCastMemberRef.current[castMemberId];
      deleteActorZoneCalibration(localStorage, projectId, castMemberId);
      calibrationHydratedRef.current[castMemberId] = true;
      calibrationRevisionsRef.current[castMemberId] = 0;
      try {
        const response = await fetch(`/api/projects/${projectId}/cast-members/${castMemberId}/actor-zone-calibration`, { method: "DELETE" });
        if (!response.ok) throw new Error(`Shared calibration reset failed (${response.status})`);
        setStatus("Shared calibration reset");
      } catch (cause) {
        setError(cause instanceof Error ? cause.message : "Could not reset shared calibration.");
      }
    }
    zoneGroupRef.current?.position.set(0, 0, 0);
    zoneGroupRef.current?.rotation.set(0, 0, 0);
  }

  const calibration = calibrationRef.current;
  const liveHead = mapPoint(tracking.head, calibration, physicalWidth, physicalDepth, virtualWidth, virtualDepth);
  const liveLeft = mapPoint(tracking.leftWrist, calibration, physicalWidth, physicalDepth, virtualWidth, virtualDepth);
  const liveRight = mapPoint(tracking.rightWrist, calibration, physicalWidth, physicalDepth, virtualWidth, virtualDepth);
  const head = replaySample ? replaySample.head : liveHead;
  const left = replaySample ? replaySample.left_wrist : liveLeft;
  const right = replaySample ? replaySample.right_wrist : liveRight;
  const outOfBounds = calibrated && head && !insideZone(head, virtualWidth, virtualDepth);

  useEffect(() => {
    const boundaries = boundaryRefs.current;
    if (!boundaries) return;
    const update = (line: THREE.LineLoop, width: number, depth: number) => {
      line.geometry.dispose();
      line.geometry = new THREE.BufferGeometry().setFromPoints([
        new THREE.Vector3(-width / 2, line === boundaries.physical ? 0.025 : 0.04, -depth / 2),
        new THREE.Vector3(width / 2, line === boundaries.physical ? 0.025 : 0.04, -depth / 2),
        new THREE.Vector3(width / 2, line === boundaries.physical ? 0.025 : 0.04, depth / 2),
        new THREE.Vector3(-width / 2, line === boundaries.physical ? 0.025 : 0.04, depth / 2),
      ]);
    };
    update(boundaries.physical, physicalWidth, physicalDepth);
    update(boundaries.virtual, virtualWidth, virtualDepth);
  }, [physicalWidth, physicalDepth, virtualWidth, virtualDepth]);

  useEffect(() => {
    const markers = markerRefs.current;
    if (!markers) return;
    markers.head.visible = !!head;
    markers.left.visible = !!left;
    markers.right.visible = !!right;
    if (head) markers.head.position.set(head.x, head.y, head.z);
    if (left) markers.left.position.set(left.x, left.y, left.z);
    if (right) markers.right.position.set(right.x, right.y, right.z);
  }, [tracking, calibrated, physicalWidth, physicalDepth, virtualWidth, virtualDepth]);

  return <section className="production-panel motion-capture-panel">
    <div className="casting-panel-heading">
      <div><div className="section-kicker">M2.3 · ROOM-SCALE CAPTURE</div><h3>Character capture setup</h3></div>
      <span className={`production-status ${tracking.tracking ? "running" : "prepared"}`}>{tracking.tracking ? "tracking" : "standby"}</span>
    </div>
    <p className="muted-note">Scene run {sceneRunId.slice(0, 8)} · Connect a Quest headset to inspect room-scale head and hand tracking before recording a body take.</p>
    <div className="motion-capture-controls">
      <div className="motion-capture-actions">
        {!sessionRef.current
          ? <button type="button" className="primary-button" onClick={connect} disabled={supported === false}>Connect Quest</button>
          : <button type="button" className="secondary-button" onClick={disconnect}>Disconnect</button>}
        <span className="muted-note">{supported === null ? "Checking WebXR support…" : supported ? status : "Immersive WebXR is not available here."}</span>
      </div>
      {error && <div className="casting-alert error">{error}</div>}
      <label className="motion-capture-actor-select">Character<select value={activeCastMemberId} onChange={event => selectCastMember(event.target.value)}><option value="">Choose a character…</option>{castMembers.map(member => <option key={member.id} value={member.id}>{member.character_name_snapshot}{member.role_label_snapshot ? ` · ${member.role_label_snapshot}` : ""}</option>)}</select></label>
      <div className="motion-capture-calibration-actions"><button type="button" className="secondary-button" onClick={calibrate} disabled={!tracking.head || !activeCastMemberId}>Calibrate zone from current position</button><button type="button" className="quiet-button" onClick={() => { void resetActorZoneCalibration(); }}>Reset calibration</button><span className="muted-note">{calibrated ? "Calibrated to character-facing direction" : "Calibration required before measuring boundaries"}</span></div>
      <div className="motion-capture-dimensions">
        <label>Physical width (m)<input type="number" min="1" max="8" step="0.1" value={physicalWidth} onChange={event => setPhysicalWidth(Math.max(1, Math.min(8, Number(event.target.value) || 1)))} /></label>
        <label>Physical depth (m)<input type="number" min="1" max="8" step="0.1" value={physicalDepth} onChange={event => setPhysicalDepth(Math.max(1, Math.min(8, Number(event.target.value) || 1)))} /></label>
        <label>Virtual width (m)<input type="number" min="1" max="30" step="0.1" value={virtualWidth} onChange={event => setVirtualWidth(Math.max(1, Math.min(30, Number(event.target.value) || 1)))} /></label>
        <label>Virtual depth (m)<input type="number" min="1" max="30" step="0.1" value={virtualDepth} onChange={event => setVirtualDepth(Math.max(1, Math.min(30, Number(event.target.value) || 1)))} /></label>
      </div>
      <div className="motion-capture-preview" ref={viewportRef} aria-label="Live room-scale capture preview" />
      <div className="motion-capture-avatar-preview">
        <div className="motion-capture-zone-heading"><strong>Live avatar preview</strong><span>{tracking.tracking ? "Live tracking" : "Waiting for tracking"}</span></div>
        <LiveAvatarPreview
          key={activeCastMemberId}
          characterName={castMembers.find(member => member.id === activeCastMemberId)?.character_name_snapshot || "Performer"}
          modelUrl={(() => {
            const member = castMembers.find(item => item.id === activeCastMemberId);
            return productionAssets.find(asset => asset.target_type === "character" && !!member?.character_id && asset.target_id === member.character_id)?.download_url
              || productionAssets.find(asset => asset.target_type === "character" && !!member?.character_id && asset.target_id === member.character_id)?.render_url
              || undefined;
          })()}
          head={head}
          headOrientation={mapActorZoneOrientation(replaySample ? replaySample.head_orientation : tracking.headOrientation, calibrationRef.current?.yaw ?? 0)}
          leftWrist={left}
          rightWrist={right}
          skeleton={replaySample?.skeleton}
          onRigStatus={setRigStatus}
          profileOverride={rigProfile}
          onProfileDetected={profile => setRigProfile(current => current || profile)}
        />
        <p className="muted-note">{rigStatus.message}. Head and tracked wrists drive the preview. Elbows and lower body are provisional procedural estimates, not captured full-body motion.</p>
        <details className="motion-capture-rig-inspector">
          <summary>Rig inspection · {rigStatus.boneNames.length} bones detected</summary>
          <div><strong>Mapped segments</strong><p>{rigStatus.matchedSegments.join(", ") || "None"}</p></div>
          <div><strong>Missing segments</strong><p>{rigStatus.missingSegments.join(", ") || "None"}</p></div>
          <div><strong>Detected bone names</strong><p>{rigStatus.boneNames.join(", ") || "No model bones detected"}</p></div>
        </details>
        {rigStatus.compatibility && <details className="motion-capture-rig-inspector" open>
          <summary>Imported rig compatibility · {rigStatus.compatibility.status.toUpperCase()}</summary>
          <div><strong>Structure</strong><p>{rigStatus.compatibility.boneCount} bones · {rigStatus.compatibility.skinnedMeshCount} skinned meshes</p></div>
          <div><strong>Full-body capture</strong><p>{rigStatus.compatibility.bodyRetargetingReady ? "Ready · all required body segments are usable" : "Incomplete · missing or unusable body segments"}</p></div>
          <div><strong>Lower-body locomotion</strong><p>{rigStatus.compatibility.locomotionReady ? "Ready · both thighs and shins are usable" : "Incomplete · bilateral thigh and shin bindings are required"}</p></div>
          <div><strong>Usable mapped segments</strong><p>{rigStatus.compatibility.mappedSegments.join(", ") || "None"}</p></div>
          {rigStatus.compatibility.missingSegments.length > 0 && <div><strong>Missing segments</strong><p>{rigStatus.compatibility.missingSegments.join(", ")}</p></div>}
          {rigStatus.compatibility.unusableSegments.length > 0 && <div><strong>Unusable segments</strong><p>{rigStatus.compatibility.unusableSegments.join(", ")}</p></div>}
          {rigStatus.compatibility.duplicateSegments.length > 0 && <div><strong>Duplicate assignments</strong><p>{rigStatus.compatibility.duplicateSegments.join(", ")}</p></div>}
          {rigStatus.compatibility.warnings.length > 0 && <div><strong>Recommended fixes</strong><ul>{rigStatus.compatibility.warnings.map(warning => <li key={warning}>{warning}</li>)}</ul></div>}
        </details>}
        {rigStatus.boneNames.length > 0 && rigProfile && <><HumanoidRigProfileEditor
          profile={rigProfile}
          boneNames={rigStatus.boneNames}
          missingSegments={rigStatus.compatibility?.missingSegments || rigStatus.missingSegments}
          unusableSegments={rigStatus.compatibility?.unusableSegments || []}
          duplicateSegments={rigStatus.compatibility?.duplicateSegments || []}
          onChange={saveRigProfile}
        /><p className="muted-note">{rigProfileSaveState}{rigProfileRevision > 0 ? ` · revision ${rigProfileRevision}` : ""}</p>{rigProfileHistory.length > 0 && <details className="motion-capture-rig-history"><summary>Profile history · {rigProfileHistory.length} revisions</summary>{rigProfileHistory.map(item => <div className="motion-capture-rig-history-row" key={item.revision}><span><strong>Revision {item.revision}</strong><small>{new Date(item.updated_at).toLocaleString()} · asset v{item.asset_version}</small></span><button type="button" className="quiet-button" disabled={item.revision === rigProfileRevision} onClick={() => saveRigProfile(item.profile)}>Restore</button></div>)}</details>}</>}
      <div className="motion-capture-recording">
        <div className="motion-capture-zone-heading"><strong>Performance take</strong><span>{captureStatus === "recording" ? "Recording · ~30 Hz" : captureStatus === "uploading" ? "Saving chunks…" : replayPlaying ? "Playback" : "Ready"}</span></div>
        <div className="motion-capture-actions">
          {captureStatus === "recording"
            ? <button type="button" className="primary-button" onClick={() => void cutCapture()}>■ Cut · Save take</button>
            : <button type="button" className="primary-button" onClick={() => void beginCapture()} disabled={!tracking.tracking || !calibrated || !activeCastMemberId || captureStatus === "uploading" || replayPlaying}>● Action · Record</button>}
          <span className="muted-note">{captureTakeId ? `Take ${captureTakeId.slice(0, 8)}` : "No active take"}</span>
        </div>
        <label className="motion-capture-actor-select">Saved body takes
          <select value={captureTakeId} onChange={event => { setCaptureTakeId(event.target.value); void loadCaptureTake(event.target.value); }}>
            <option value="">Choose a recorded take…</option>
            {captureTakes.map(take => <option key={take.id} value={take.id}>Take {take.take_number} · {take.title} · {take.sample_count} samples</option>)}
          </select>
        </label>
        <div className="motion-capture-actions">
          <button type="button" className="secondary-button" disabled={!replaySamples.length || replayPlaying} onClick={() => { setReplayPlayhead(0); setReplaySample(replaySamples[0]); setReplayPlaying(true); }}>▶ Play</button>
          <button type="button" className="quiet-button" disabled={!replayPlaying} onClick={() => setReplayPlaying(false)}>Pause</button>
          <button type="button" className="quiet-button" disabled={!replaySamples.length} onClick={() => { setReplayPlaying(false); setReplayPlayhead(0); setReplaySample(replaySamples[0] || null); }}>Reset</button>
          <span className="muted-note">{replaySamples.length ? `${Math.round(replayPlayhead)} / ${replaySamples[replaySamples.length - 1].timestamp_ms} ms · ${replaySamples.length} samples` : "Load a saved take to replay it on the avatar."}</span>
        </div>
      </div>
      </div>
      <div className="motion-capture-zone">
        <div className="motion-capture-zone-heading"><strong>Character floor zone · top view</strong><span>{physicalWidth.toFixed(1)} × {physicalDepth.toFixed(1)} m</span></div>
        <div className="motion-capture-zone-map" aria-label="Top-down character capture zone">
          <span className="zone-axis zone-axis-x">X</span><span className="zone-axis zone-axis-z">Z</span>
          <span className="zone-centre" />
          {head && <span className="zone-marker zone-head" style={{ left: `${percent(head.x, virtualWidth)}%`, top: `${percent(head.z, virtualDepth)}%` }} title="Head position" />}
          {left && <span className="zone-marker zone-left-hand" style={{ left: `${percent(left.x, virtualWidth)}%`, top: `${percent(left.z, virtualDepth)}%` }} title="Left wrist" />}
          {right && <span className="zone-marker zone-right-hand" style={{ left: `${percent(right.x, virtualWidth)}%`, top: `${percent(right.z, virtualDepth)}%` }} title="Right wrist" />}
        </div>
        <div className="motion-capture-legend"><span>Head</span><span>Left wrist</span><span>Right wrist</span></div>
      </div>
      {outOfBounds && <div className="casting-alert error">Character has moved outside the configured virtual performance area.</div>}
      <div className="motion-capture-readings">
        <div><small>Head tracking</small><strong>{tracking.head ? "Available" : "Waiting"}</strong></div>
        <div><small>Left hand</small><strong>{tracking.leftWrist ? "Available" : "Not tracked"}</strong></div>
        <div><small>Right hand</small><strong>{tracking.rightWrist ? "Available" : "Not tracked"}</strong></div>
        <div><small>Movement scale X/Z</small><strong>{(virtualWidth / physicalWidth).toFixed(2)}× / {(virtualDepth / physicalDepth).toFixed(2)}×</strong></div>
      </div>
      <p className="muted-note">This first capture step verifies headset and hand-joint telemetry. The next step will bind the calibrated zone to the avatar rig and record timestamped skeletal input. Room-scale movement scaling applies to character root travel only; it must never stretch limb lengths.</p>
    </div>
  </section>;
}
