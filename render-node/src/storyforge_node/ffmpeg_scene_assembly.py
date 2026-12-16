from __future__ import annotations

import hashlib
import json
import re
import shutil
import subprocess
import time
from pathlib import Path


_SHA256 = re.compile(r"^[0-9a-f]{64}$")


def _sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as source:
        for chunk in iter(lambda: source.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def _probe(path: Path) -> dict:
    ffprobe = shutil.which("ffprobe")
    if not ffprobe:
        raise RuntimeError("FFprobe is required by the FFmpeg scene assembly adapter.")
    result = subprocess.run(
        [
            ffprobe, "-v", "error", "-show_entries",
            "format=duration:stream=codec_type,width,height",
            "-of", "json", str(path),
        ],
        capture_output=True, text=True, check=False, timeout=120,
    )
    if result.returncode:
        raise RuntimeError((result.stderr or "FFprobe could not inspect an assembly input.")[-2500:])
    data = json.loads(result.stdout or "{}")
    video = next((item for item in data.get("streams", []) if item.get("codec_type") == "video"), None)
    if video is None:
        raise RuntimeError(f"Assembly input {path.name} has no video stream.")
    duration = float(data.get("format", {}).get("duration") or 0)
    width, height = int(video.get("width") or 0), int(video.get("height") or 0)
    if duration <= 0 or width <= 0 or height <= 0:
        raise RuntimeError(f"Assembly input {path.name} has invalid media metadata.")
    return {
        "duration_ms": round(duration * 1000),
        "width": width,
        "height": height,
        "has_audio": any(item.get("codec_type") == "audio" for item in data.get("streams", [])),
    }


def _probe_audio_duration(path: Path) -> int:
    ffprobe = shutil.which("ffprobe")
    if not ffprobe:
        raise RuntimeError("FFprobe is required by the FFmpeg scene assembly adapter.")
    result = subprocess.run(
        [ffprobe, "-v", "error", "-show_entries", "format=duration", "-of", "default=noprint_wrappers=1:nokey=1", str(path)],
        capture_output=True, text=True, check=False, timeout=120,
    )
    if result.returncode:
        raise RuntimeError((result.stderr or "FFprobe could not inspect audio input.")[-2500:])
    duration = float((result.stdout or "0").strip() or 0)
    if duration <= 0:
        raise RuntimeError("Audio input has no valid duration.")
    return round(duration * 1000)



def _media_extension(filename: str, fallback: str) -> str:
    suffix = Path(filename or "").suffix.lower()
    return suffix if re.fullmatch(r"\.[a-z0-9]{1,8}", suffix) else fallback


class FFmpegSceneAssemblyAdapter:
    """Assemble an immutable AI-shot scene EDL into a validated MP4 scene master."""

    model_ids = ("ffmpeg-scene-assembly",)

    def render(self, context) -> dict:
        if context.client is None:
            raise RuntimeError("The FFmpeg scene assembly adapter requires the leased Render Node API client.")
        manifest = context.job.get("manifest_json")
        if not isinstance(manifest, dict):
            raise RuntimeError("Scene render job has no immutable manifest.")
        edl = manifest.get("edl")
        if not isinstance(edl, dict) or edl.get("sequence_type") != "production":
            raise RuntimeError("FFmpeg AI scene assembly accepts production edit sequences only.")
        clips = edl.get("clips")
        if not isinstance(clips, list) or not clips:
            raise RuntimeError("Scene assembly manifest contains no video clips.")
        ordered = sorted(clips, key=lambda item: int(item.get("order", 0)))
        if any(item.get("source_type") != "ai_generated_video" for item in ordered):
            raise RuntimeError("This assembly adapter currently accepts approved AI-generated video shots only.")

        lease = str(context.job.get("lease_token") or "")
        if not lease:
            raise RuntimeError("Render job is missing its lease token.")
        context.work_dir.mkdir(parents=True, exist_ok=True)
        ffmpeg = shutil.which("ffmpeg")
        if not ffmpeg:
            raise RuntimeError("FFmpeg is required by the FFmpeg scene assembly adapter.")

        inputs: list[str] = []
        input_paths: list[Path] = []
        video_meta: list[dict] = []
        video_duration_ms = 0
        for index, clip in enumerate(ordered):
            if context.cancelled():
                raise RuntimeError("Render lease was lost while downloading scene assembly inputs.")
            source_id = str(clip.get("ai_production_job_id") or "")
            expected_sha = str(clip.get("sha256") or "").lower()
            if not source_id or not _SHA256.fullmatch(expected_sha):
                raise RuntimeError("An approved AI shot is missing its source job ID or SHA-256.")
            path = context.work_dir / "video-sources" / f"shot-{index:04d}{_media_extension(clip.get('filename', ''), '.mp4')}"
            context.client.download_ai_production_output(
                str(context.job["id"]), source_id, lease, path,
            )
            if _sha256(path) != expected_sha:
                path.unlink(missing_ok=True)
                raise RuntimeError(f"Approved AI shot {source_id} failed SHA-256 verification.")
            metadata = _probe(path)
            source_in = max(0, int(clip.get("source_in_ms", 0)))
            source_out = int(clip.get("source_out_ms", metadata["duration_ms"]))
            duration = int(clip.get("duration_ms", source_out - source_in))
            if duration <= 0 or source_out <= source_in or source_out > metadata["duration_ms"] + 50:
                raise RuntimeError(f"Shot {source_id} has an invalid or out-of-range source trim.")
            if str(clip.get("transition", "cut")) != "cut":
                raise RuntimeError("AI scene assembly currently supports hard cuts; transition rendering will be added separately.")
            if int(clip.get("timeline_start_ms", video_duration_ms)) != video_duration_ms:
                raise RuntimeError("AI scene assembly clips must form a continuous, gap-free timeline.")
            inputs.extend(["-i", str(path)])
            input_paths.append(path)
            video_meta.append({**metadata, "source_in_ms": source_in, "duration_ms": duration})
            video_duration_ms += duration
            context.report_progress(min(25, 5 + round(20 * (index + 1) / len(ordered))))

        width = video_meta[0]["width"] - (video_meta[0]["width"] % 2)
        height = video_meta[0]["height"] - (video_meta[0]["height"] % 2)
        if width < 2 or height < 2 or width > 8192 or height > 8192:
            raise RuntimeError("The first approved shot has unsupported output dimensions.")

        filters: list[str] = []
        video_labels = []
        audio_labels = []
        for index, (clip, metadata) in enumerate(zip(ordered, video_meta)):
            filters.append(
                f"[{index}:v:0]trim=start={metadata['source_in_ms']/1000:.6f}:"
                f"duration={metadata['duration_ms']/1000:.6f},setpts=PTS-STARTPTS,"
                f"fps=24,scale={width}:{height}:force_original_aspect_ratio=decrease,"
                f"pad={width}:{height}:(ow-iw)/2:(oh-ih)/2,setsar=1,format=yuv420p[v{index}]"
            )
            video_labels.append(f"[v{index}]")
            if metadata["has_audio"]:
                delay = sum(item["duration_ms"] for item in video_meta[:index])
                filters.append(
                    f"[{index}:a:0]atrim=start={metadata['source_in_ms']/1000:.6f}:"
                    f"duration={metadata['duration_ms']/1000:.6f},asetpts=PTS-STARTPTS,"
                    f"adelay={delay}|{delay}[sourceaudio{index}]"
                )
                audio_labels.append(f"[sourceaudio{index}]")

        filters.append(f"{''.join(video_labels)}concat=n={len(video_labels)}:v=1:a=0[vout]")

        tracks = edl.get("audio_tracks") or []
        if not isinstance(tracks, list):
            raise RuntimeError("Scene assembly audio track manifest is invalid.")
        solo_active = any(track.get("solo") and not track.get("muted") for track in tracks)
        next_input = len(input_paths)
        external_audio_count = 0
        for track_index, track in enumerate(tracks):
            if track.get("muted") or (solo_active and not track.get("solo")):
                continue
            track_gain = max(0.0, min(2.0, float(track.get("gain", 1.0))))
            pan = max(-1.0, min(1.0, float(track.get("pan", 0.0))))
            for clip_index, audio_clip in enumerate(track.get("clips") or []):
                if context.cancelled():
                    raise RuntimeError("Render lease was lost while downloading scene audio.")
                asset_id = str(audio_clip.get("media_asset_id") or "")
                expected_sha = str(audio_clip.get("sha256") or "").lower()
                if not asset_id or not _SHA256.fullmatch(expected_sha):
                    raise RuntimeError("An audio clip is missing its media asset ID or SHA-256.")
                path = context.work_dir / "audio-sources" / f"track-{track_index:03d}-clip-{clip_index:03d}{_media_extension(audio_clip.get('filename', ''), '.audio')}"
                context.client.download_production_media(
                    str(context.job["id"]), asset_id, lease, path,
                )
                if _sha256(path) != expected_sha:
                    path.unlink(missing_ok=True)
                    raise RuntimeError(f"Audio asset {asset_id} failed SHA-256 verification.")
                source_in = max(0, int(audio_clip.get("source_in_ms", 0)))
                source_out = int(audio_clip.get("source_out_ms", 0))
                source_duration = _probe_audio_duration(path)
                if source_out <= source_in or source_out > source_duration + 50:
                    raise RuntimeError("Audio asset has an invalid or out-of-range source trim.")
                duration = source_out - source_in
                timeline_start = max(0, int(audio_clip.get("timeline_start_ms", 0)))
                if duration <= 0 or timeline_start >= video_duration_ms:
                    continue
                duration = min(duration, video_duration_ms - timeline_start)
                inputs.extend(["-i", str(path)])
                gain = max(0.0, min(2.0, float(audio_clip.get("gain", 1.0)))) * track_gain
                fade_in = max(0, min(duration, int(audio_clip.get("fade_in_ms", 0))))
                fade_out = max(0, min(duration, int(audio_clip.get("fade_out_ms", 0))))
                chain = [
                    f"atrim=start={source_in/1000:.6f}:duration={duration/1000:.6f}",
                    "asetpts=PTS-STARTPTS",
                    f"volume={gain:.5f}",
                    "aformat=channel_layouts=stereo",
                    f"pan=stereo|c0={(1-pan):.5f}*c0|c1={(1+pan):.5f}*c1",
                    f"adelay={timeline_start}|{timeline_start}",
                ]
                if fade_in:
                    chain.append(f"afade=t=in:st=0:d={fade_in/1000:.6f}")
                if fade_out:
                    chain.append(f"afade=t=out:st={(duration-fade_out)/1000:.6f}:d={fade_out/1000:.6f}")
                label = f"trackaudio{external_audio_count}"
                filters.append(f"[{next_input}:a:0]{','.join(chain)}[{label}]")
                audio_labels.append(f"[{label}]")
                next_input += 1
                external_audio_count += 1

        output = context.work_dir / "scene-master.mp4"
        command = [ffmpeg, "-hide_banner", "-loglevel", "error", "-nostdin", "-y", *inputs]
        command.extend(["-filter_complex", ";".join(filters), "-map", "[vout]"])
        if audio_labels:
            filters.append(
                f"{''.join(audio_labels)}amix=inputs={len(audio_labels)}:duration=longest:"
                f"dropout_transition=0:normalize=0,apad,atrim=duration={video_duration_ms/1000:.6f},"
                "aresample=48000,alimiter=limit=0.95[aout]"
            )
            command = [ffmpeg, "-hide_banner", "-loglevel", "error", "-nostdin", "-y", *inputs]
            command.extend(["-filter_complex", ";".join(filters), "-map", "[vout]", "-map", "[aout]"])
        else:
            command.append("-an")
        temporary = output.with_name("scene-master.part.mp4")
        command.extend([
            "-c:v", "libx264", "-preset", "medium", "-crf", "20",
            "-pix_fmt", "yuv420p", "-c:a", "aac", "-b:a", "192k", "-ar", "48000",
            "-t", f"{video_duration_ms/1000:.6f}", "-movflags", "+faststart",
            "-metadata", "title=StoryForge AI scene master", str(temporary),
        ])
        context.report_progress(35)
        if context.cancelled():
            raise RuntimeError("Render lease was lost before FFmpeg scene assembly.")
        process = subprocess.Popen(command, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True)
        started = time.monotonic()
        try:
            while process.poll() is None:
                if context.cancelled():
                    process.terminate()
                    try:
                        process.wait(timeout=10)
                    except subprocess.TimeoutExpired:
                        process.kill()
                        process.wait(timeout=10)
                    raise RuntimeError("Render lease was lost during FFmpeg scene assembly.")
                if time.monotonic() - started > 6 * 60 * 60:
                    process.kill()
                    process.wait(timeout=10)
                    raise RuntimeError("FFmpeg scene assembly exceeded the six-hour render limit.")
                time.sleep(1)
            stdout, stderr = process.communicate()
        except Exception:
            if process.poll() is None:
                process.kill()
                process.wait(timeout=10)
            temporary.unlink(missing_ok=True)
            raise
        if process.returncode:
            temporary.unlink(missing_ok=True)
            raise RuntimeError((stderr or stdout or "FFmpeg scene assembly failed.")[-3500:])
        if not temporary.is_file() or temporary.stat().st_size == 0:
            temporary.unlink(missing_ok=True)
            raise RuntimeError("FFmpeg completed without producing a scene master.")
        temporary.replace(output)
        context.report_progress(90)

        try:
            metadata = _probe(output)
        except Exception:
            output.unlink(missing_ok=True)
            raise
        if abs(metadata["duration_ms"] - video_duration_ms) > 350:
            output.unlink(missing_ok=True)
            raise RuntimeError(
                f"Rendered scene duration {metadata['duration_ms']} ms differs from "
                f"the edit timeline {video_duration_ms} ms."
            )
        if metadata["width"] != width or metadata["height"] != height:
            output.unlink(missing_ok=True)
            raise RuntimeError("Rendered scene dimensions do not match the normalized output dimensions.")
        context.report_progress(99)
        return {
            "adapter": "ffmpeg-scene-assembly",
            "duration_ms": metadata["duration_ms"],
            "width": metadata["width"],
            "height": metadata["height"],
            "artifact": {
                "kind": "scene-master",
                "local_path": str(output),
                "sha256": _sha256(output),
            },
            "metadata": {
                "render_source": "approved_ai_shot_assembly",
                "shot_count": len(ordered),
                "audio_clip_count": external_audio_count,
                "audio_included": bool(audio_labels),
                "source_checksums_verified": True,
                "output_checksum": _sha256(output),
                "output_codec": "h264",
                "audio_codec": "aac" if audio_labels else None,
            },
        }
