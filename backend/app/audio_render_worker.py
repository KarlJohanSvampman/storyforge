import hashlib
import os
import shutil
import subprocess
import time
import uuid
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any

from sqlalchemy import select

from .database import SessionLocal
from .models import AudioRenderJob


def _media_root() -> Path:
    return Path(os.getenv("STORYFORGE_PRODUCTION_MEDIA_DIR", "/app/storage/production-audio")).resolve()


def _safe_storage_path(storage_key: str) -> Path:
    root = _media_root()
    candidate = (root / storage_key).resolve()
    if root != candidate and root not in candidate.parents:
        raise ValueError("Audio render manifest contains an unsafe storage key.")
    return candidate


def _seconds(milliseconds: int | float) -> str:
    return f"{float(milliseconds) / 1000:.6f}"


def _automation_expression(keyframes: list[dict[str, Any]]) -> str | None:
    points = sorted(keyframes, key=lambda point: int(point.get("time_ms", 0)))
    if not points:
        return None
    if len(points) > 200:
        raise RuntimeError("Audio automation contains more than 200 keyframes.")
    previous = -1
    normalized = []
    for point in points:
        time_ms = int(point.get("time_ms", -1))
        gain = float(point.get("gain", -1))
        if time_ms < 0 or time_ms <= previous or time_ms > 28_800_000 or not 0 <= gain <= 2:
            raise RuntimeError("Audio automation keyframes are invalid.")
        previous = time_ms
        normalized.append((time_ms / 1000.0, gain))
    expression = f"{normalized[-1][1]:.6f}"
    for index in range(len(normalized) - 2, -1, -1):
        start_time, start_gain = normalized[index]
        end_time, end_gain = normalized[index + 1]
        span = max(0.000001, end_time - start_time)
        ramp = f"({start_gain:.6f}+({end_gain - start_gain:.6f})*(t-{start_time:.6f})/{span:.6f})"
        expression = f"if(lt(t\\,{end_time:.6f})\\,{ramp}\\,{expression})"
    first_time, first_gain = normalized[0]
    return f"if(lt(t\\,{first_time:.6f})\\,{first_gain:.6f}\\,{expression})"


def _render_command(manifest: dict[str, Any], output_path: Path) -> list[str]:
    ffmpeg = shutil.which("ffmpeg")
    if not ffmpeg:
        raise RuntimeError("FFmpeg is not installed in the audio renderer container.")
    tracks = manifest.get("tracks", [])
    if not isinstance(tracks, list):
        raise RuntimeError("The audio mix snapshot contains invalid tracks.")

    command = [ffmpeg, "-hide_banner", "-loglevel", "error", "-nostdin", "-y"]
    filters: list[str] = []
    track_labels: dict[str, str] = {}
    track_rows: list[tuple[dict[str, Any], str]] = []
    input_index = 0

    for track_index, track in enumerate(tracks):
        clip_labels = []
        track_id = str(track.get("id") or f"track-{track_index}")
        for clip in track.get("clips", []):
            source_path = _safe_storage_path(str(clip["storage_key"]))
            if not source_path.is_file():
                raise RuntimeError(f'Audio source "{clip.get("filename", clip["media_asset_id"])}" is missing.')
            expected_hash = clip.get("sha256")
            if expected_hash:
                digest = hashlib.sha256()
                with source_path.open("rb") as source_file:
                    for chunk in iter(lambda: source_file.read(1024 * 1024), b""):
                        digest.update(chunk)
                if digest.hexdigest() != expected_hash:
                    raise RuntimeError(f'Audio source "{clip.get("filename", clip["media_asset_id"])}" failed its SHA-256 integrity check.')
            command.extend(["-i", str(source_path)])
            source_in = int(clip["source_in_ms"])
            source_out = int(clip["source_out_ms"])
            duration_ms = source_out - source_in
            if source_in < 0 or duration_ms <= 0:
                raise RuntimeError("The render snapshot contains an invalid audio source range.")
            fade_in = int(clip.get("fade_in_ms", 0))
            fade_out = int(clip.get("fade_out_ms", 0))
            if fade_in < 0 or fade_out < 0 or fade_in + fade_out > duration_ms:
                raise RuntimeError("The render snapshot contains invalid fade durations.")
            timeline_start = int(clip.get("timeline_start_ms", 0))
            if timeline_start < 0:
                raise RuntimeError("The render snapshot contains a negative timeline offset.")

            chain = [
                f"atrim=start={_seconds(source_in)}:duration={_seconds(duration_ms)}",
                "asetpts=PTS-STARTPTS",
                "aformat=sample_fmts=fltp:channel_layouts=stereo",
                f"volume={float(clip.get('gain', 1.0)):.6f}",
            ]
            if fade_in:
                chain.append(f"afade=t=in:st=0:d={_seconds(fade_in)}")
            if fade_out:
                chain.append(f"afade=t=out:st={_seconds(duration_ms - fade_out)}:d={_seconds(fade_out)}")
            if timeline_start:
                chain.append(f"adelay={timeline_start}|{timeline_start}")
            label = f"clip{input_index}"
            filters.append(f"[{input_index}:a]{','.join(chain)}[{label}]")
            clip_labels.append(f"[{label}]")
            input_index += 1

        if not clip_labels:
            continue
        raw_label = f"trackraw{track_index}"
        filters.append(
            "".join(clip_labels)
            + f"amix=inputs={len(clip_labels)}:duration=longest:dropout_transition=0:normalize=0[{raw_label}]"
        )
        gain = max(0.0, min(2.0, float(track.get("gain", 1.0))))
        automation = track.get("gain_automation") or []
        expression = _automation_expression(automation)
        track_chain = []
        if expression:
            track_chain.append(f"volume='{gain:.6f}*({expression})':eval=frame")
        else:
            track_chain.append(f"volume={gain:.6f}")
        pan = max(-1.0, min(1.0, float(track.get("pan", 0.0))))
        left_gain = 1.0 - max(0.0, pan)
        right_gain = 1.0 + min(0.0, pan)
        track_chain.append(f"pan=stereo|c0={left_gain:.6f}*c0|c1={right_gain:.6f}*c1")
        output_label = f"track{track_index}"
        filters.append(f"[{raw_label}]{','.join(track_chain)}[{output_label}]")
        track_labels[track_id] = output_label
        track_rows.append((track, output_label))

    if not track_rows:
        raise RuntimeError("The render snapshot contains no audible clips.")

    ducked_labels: dict[str, str] = {}
    for index, (track, label) in enumerate(track_rows):
        ducking = track.get("ducking")
        if not isinstance(ducking, dict) or not ducking.get("enabled", True):
            continue
        if track.get("role") != "music":
            raise RuntimeError("Dialogue ducking can only be applied to a music track.")
        source_id = str(ducking.get("source_track_id") or "")
        source_label = track_labels.get(source_id)
        if not source_label or source_label == label:
            raise RuntimeError("The configured dialogue ducking source is not present in this audio render.")
        threshold_db = max(-60.0, min(0.0, float(ducking.get("threshold_db", -24.0))))
        threshold = 10 ** (threshold_db / 20.0)
        ratio = max(1.0, min(20.0, float(ducking.get("ratio", 4.0))))
        attack = max(1, min(500, int(ducking.get("attack_ms", 20))))
        release = max(10, min(5000, int(ducking.get("release_ms", 250))))
        ducked = f"ducked{index}"
        filters.append(
            f"[{label}][{source_label}]sidechaincompress=threshold={threshold:.8f}:"
            f"ratio={ratio:.4f}:attack={attack}:release={release}[{ducked}]"
        )
        ducked_labels[label] = ducked

    labels = [
        f"[{ducked_labels.get(label, label)}]"
        for track, label in track_rows
        if not track.get("sidechain_only", False)
    ]
    if not labels:
        raise RuntimeError("The audio render contains no audible output tracks.")
    total_duration = int(manifest["duration_ms"])
    if total_duration <= 0:
        raise RuntimeError("The render snapshot has no positive timeline duration.")
    mix = (
        "".join(labels)
        + f"amix=inputs={len(labels)}:duration=longest:dropout_transition=0:normalize=0,"
        + f"apad=whole_dur={_seconds(total_duration)},"
        + "alimiter=limit=0.98:level=false,asetpts=PTS-STARTPTS[out]"
    )
    filters.append(mix)
    command.extend([
        "-filter_complex", ";".join(filters),
        "-map", "[out]",
        "-ar", str(int(manifest.get("sample_rate", 48000))),
        "-ac", str(int(manifest.get("channels", 2))),
        "-c:a", "pcm_s24le",
        "-metadata", "title=StoryForge audio mix",
        str(output_path),
    ])
    return command

def render_audio_manifest(manifest: dict[str, Any], output_path: Path) -> tuple[int, str]:
    output_path.parent.mkdir(parents=True, exist_ok=True)
    temporary = output_path.with_suffix(output_path.suffix + ".part.wav")
    command = _render_command(manifest, temporary)
    try:
        result = subprocess.run(
            command, capture_output=True, text=True, check=False, timeout=4 * 60 * 60,
        )
    except Exception:
        temporary.unlink(missing_ok=True)
        raise
    if result.returncode != 0:
        temporary.unlink(missing_ok=True)
        detail = (result.stderr or result.stdout or "FFmpeg failed without diagnostic output.")[-3500:]
        raise RuntimeError(detail)
    if not temporary.is_file() or temporary.stat().st_size == 0:
        temporary.unlink(missing_ok=True)
        raise RuntimeError("FFmpeg completed without producing an audio file.")
    os.replace(temporary, output_path)
    digest = hashlib.sha256()
    with output_path.open("rb") as rendered:
        for chunk in iter(lambda: rendered.read(1024 * 1024), b""):
            digest.update(chunk)
    return output_path.stat().st_size, digest.hexdigest()


def claim_next_job() -> tuple[uuid.UUID, dict[str, Any]] | None:
    with SessionLocal() as db:
        job = db.scalar(
            select(AudioRenderJob)
            .where(AudioRenderJob.status == "queued")
            .order_by(AudioRenderJob.created_at, AudioRenderJob.id)
            .with_for_update(skip_locked=True)
            .limit(1)
        )
        if job is None:
            return None
        job.status = "running"
        job.started_at = datetime.now(timezone.utc)
        job.error_message = ""
        job_id = job.id
        manifest = dict(job.render_manifest)
        db.commit()
        return job_id, manifest


def process_job(job_id: uuid.UUID, manifest: dict[str, Any]) -> None:
    storage_key = f"renders/{manifest['project_id']}/{job_id}.wav"
    output_path = _safe_storage_path(storage_key)
    try:
        size, digest = render_audio_manifest(manifest, output_path)
        with SessionLocal() as db:
            job = db.get(AudioRenderJob, job_id)
            if job is None:
                output_path.unlink(missing_ok=True)
                return
            job.status = "completed"
            job.output_storage_key = storage_key
            job.output_content_type = "audio/wav"
            job.output_size_bytes = size
            job.output_sha256 = digest
            job.duration_ms = int(manifest["duration_ms"])
            job.error_message = ""
            job.completed_at = datetime.now(timezone.utc)
            db.commit()
    except Exception as error:
        output_path.unlink(missing_ok=True)
        with SessionLocal() as db:
            job = db.get(AudioRenderJob, job_id)
            if job is not None:
                job.status = "failed"
                job.error_message = str(error)[-4000:]
                job.completed_at = datetime.now(timezone.utc)
                db.commit()


def recover_stale_jobs(stale_after_hours: int = 12) -> int:
    cutoff = datetime.now(timezone.utc) - timedelta(hours=stale_after_hours)
    with SessionLocal() as db:
        stale = db.scalars(
            select(AudioRenderJob)
            .where(AudioRenderJob.status == "running", AudioRenderJob.started_at < cutoff)
            .with_for_update(skip_locked=True)
        ).all()
        for job in stale:
            job.status = "queued"
            job.started_at = None
            job.error_message = "Render was re-queued after an interrupted worker process."
        db.commit()
        return len(stale)


def run_worker(poll_seconds: float = 2.0) -> None:
    recovered = recover_stale_jobs()
    print(f"StoryForge audio renderer started. Re-queued {recovered} interrupted jobs.", flush=True)
    while True:
        claimed = claim_next_job()
        if claimed is None:
            time.sleep(poll_seconds)
            continue
        job_id, manifest = claimed
        print(f"Rendering audio job {job_id}.", flush=True)
        process_job(job_id, manifest)
        print(f"Finished audio job {job_id}.", flush=True)


if __name__ == "__main__":
    run_worker()
