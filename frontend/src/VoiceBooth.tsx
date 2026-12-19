import { useEffect, useRef, useState } from "react";
import { Mic, Save, Square, Trash2 } from "lucide-react";

type SavedVoiceAsset = {
  id: string;
  title: string;
  content_type: string;
  duration_ms: number | null;
  status: string;
};
type Props = {
  projectId: string;
  editable: boolean;
  characterLabel: string;
  onSaved: (asset: SavedVoiceAsset) => void;
};

function preferredRecordingFormat(): { mime: string; extension: string } {
  const options = [
    { mime: "audio/webm;codecs=opus", extension: "webm" },
    { mime: "audio/ogg;codecs=opus", extension: "ogg" },
    { mime: "audio/mp4", extension: "m4a" },
  ];
  for (const option of options) {
    if (typeof MediaRecorder !== "undefined" && MediaRecorder.isTypeSupported(option.mime)) return option;
  }
  return { mime: "", extension: "webm" };
}

function readDuration(blob: Blob): Promise<number> {
  return new Promise((resolve, reject) => {
    const url = URL.createObjectURL(blob);
    const audio = document.createElement("audio");
    audio.preload = "metadata";
    audio.onloadedmetadata = () => {
      const duration = Number.isFinite(audio.duration) ? Math.round(audio.duration * 1000) : 0;
      URL.revokeObjectURL(url);
      resolve(duration);
    };
    audio.onerror = () => {
      URL.revokeObjectURL(url);
      reject(new Error("Could not read the recorded audio duration."));
    };
    audio.src = url;
  });
}

export default function VoiceBooth({ projectId, editable, characterLabel, onSaved }: Props) {
  const recorderRef = useRef<MediaRecorder | null>(null);
  const streamRef = useRef<MediaStream | null>(null);
  const chunksRef = useRef<Blob[]>([]);
  const previewRef = useRef<string>("");
  const startedAtRef = useRef(0);
  const [recording, setRecording] = useState(false);
  const [elapsedMs, setElapsedMs] = useState(0);
  const [blob, setBlob] = useState<Blob | null>(null);
  const [previewUrl, setPreviewUrl] = useState("");
  const [title, setTitle] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const [notice, setNotice] = useState("");

  useEffect(() => {
    if (!recording) return;
    const timer = window.setInterval(() => setElapsedMs(performance.now() - startedAtRef.current), 100);
    return () => window.clearInterval(timer);
  }, [recording]);

  useEffect(() => () => {
    if (recorderRef.current && recorderRef.current.state !== "inactive") recorderRef.current.stop();
    streamRef.current?.getTracks().forEach(track => track.stop());
    if (previewRef.current) URL.revokeObjectURL(previewRef.current);
  }, []);

  function clearPreview() {
    if (previewRef.current) URL.revokeObjectURL(previewRef.current);
    previewRef.current = "";
    setPreviewUrl("");
  }

  async function startRecording() {
    setError("");
    setNotice("");
    setBlob(null);
    clearPreview();
    setElapsedMs(0);
    if (!navigator.mediaDevices?.getUserMedia || typeof MediaRecorder === "undefined") {
      setError("This browser does not support microphone recording. Try a current desktop browser.");
      return;
    }
    try {
      const stream = await navigator.mediaDevices.getUserMedia({
        audio: { echoCancellation: true, noiseSuppression: true, autoGainControl: true },
      });
      streamRef.current = stream;
      chunksRef.current = [];
      const format = preferredRecordingFormat();
      const recorder = format.mime ? new MediaRecorder(stream, { mimeType: format.mime }) : new MediaRecorder(stream);
      recorderRef.current = recorder;
      recorder.ondataavailable = event => {
        if (event.data.size > 0) chunksRef.current.push(event.data);
      };
      recorder.onerror = () => setError("The browser could not continue recording audio.");
      recorder.onstop = () => {
        const mime = recorder.mimeType || format.mime || "audio/webm";
        const recordingBlob = new Blob(chunksRef.current, { type: mime });
        const url = URL.createObjectURL(recordingBlob);
        previewRef.current = url;
        setBlob(recordingBlob);
        setPreviewUrl(url);
        setElapsedMs(Math.max(0, performance.now() - startedAtRef.current));
        stream.getTracks().forEach(track => track.stop());
        streamRef.current = null;
      };
      startedAtRef.current = performance.now();
      recorder.start(250);
      setRecording(true);
    } catch (cause) {
      streamRef.current?.getTracks().forEach(track => track.stop());
      streamRef.current = null;
      setError(cause instanceof Error ? cause.message : "Microphone permission was denied.");
    }
  }

  function stopRecording() {
    const recorder = recorderRef.current;
    if (recorder && recorder.state !== "inactive") recorder.stop();
    setRecording(false);
  }

  function discard() {
    setBlob(null);
    setTitle("");
    setNotice("");
    setError("");
    clearPreview();
  }

  async function saveRecording() {
    if (!blob || !editable) return;
    setBusy(true);
    setError("");
    setNotice("");
    try {
      const durationMs = await readDuration(blob);
      if (durationMs <= 0) throw new Error("The recording is empty or has no readable duration.");
      const mime = blob.type.toLowerCase();
      const extension = mime.includes("ogg") ? "ogg" : mime.includes("mp4") ? "m4a" : "webm";
      const file = new File([blob], "voice-take-" + Date.now() + "." + extension, { type: mime });
      const form = new FormData();
      form.append("file", file);
      form.append("title", title.trim() || characterLabel + " · Dialogue take");
      form.append("duration_ms", String(durationMs));
      const response = await fetch("/api/projects/" + projectId + "/production/media", { method: "POST", body: form });
      const data = await response.json().catch(() => null);
      if (!response.ok) throw new Error(data?.detail || "Voice upload failed (" + response.status + ")");
      onSaved(data as SavedVoiceAsset);
      setNotice("Voice recording saved to project audio assets and selected for alignment.");
      setBlob(null);
      setTitle("");
      clearPreview();
    } catch (cause) {
      setError(cause instanceof Error ? cause.message : "Could not save this voice recording.");
    } finally {
      setBusy(false);
    }
  }

  return <section className="voice-booth">
    <div className="voice-booth-heading">
      <div><span className="section-kicker">VOICE BOOTH</span><strong>Record dialogue for {characterLabel || "the selected character"}</strong></div>
      <Mic size={17}/>
    </div>
    <p className="muted-note">Record directly in the browser. The saved audio becomes a project asset that can be aligned with the character's body and facial performance.</p>
    <div className="voice-booth-controls">
      {!recording
        ? <button type="button" className="secondary-button" disabled={!editable || busy} onClick={() => void startRecording()}><Mic size={13}/> Record</button>
        : <button type="button" className="primary-button" onClick={stopRecording}><Square size={12}/> Stop recording</button>}
      <span className={recording ? "voice-booth-live" : ""}>{recording ? "● Recording" : blob ? "Recording ready" : "Microphone idle"} · {(elapsedMs / 1000).toFixed(1)} s</span>
    </div>
    {blob && <div className="voice-booth-review">
      <label>Recording title<input value={title} maxLength={240} placeholder={characterLabel + " · Dialogue take"} onChange={event => setTitle(event.target.value)}/></label>
      <audio controls src={previewUrl}/>
      <div className="voice-booth-actions">
        <button type="button" className="primary-button" disabled={!editable || busy} onClick={() => void saveRecording()}><Save size={13}/>{busy ? "Saving…" : "Save to project"}</button>
        <button type="button" className="quiet-button" disabled={busy} onClick={discard}><Trash2 size={13}/> Discard</button>
      </div>
    </div>}
    {error && <p className="error-note">{error}</p>}
    {notice && <p className="muted-note">{notice}</p>}
  </section>;
}
