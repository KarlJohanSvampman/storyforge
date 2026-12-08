import hashlib
import json
import os
import re
import shutil
import subprocess
import time
import tempfile
import uuid
from datetime import datetime, timedelta, timezone
from pathlib import Path

from sqlalchemy import select

from .database import SessionLocal
from .models import ProductionVideoAsset, VideoRenderJob
from .audio_render_worker import render_audio_manifest
from .scene_animatic import render_manifest_frames
from .headless_3d_renderer import render_manifest_frames as render_headless_3d_frames


def _media_root() -> Path:
    return Path(os.getenv("STORYFORGE_PRODUCTION_MEDIA_DIR", "/app/storage/production-audio")).resolve()


def _safe_path(storage_key: str) -> Path:
    root = _media_root()
    candidate = (root / storage_key).resolve()
    if root != candidate and root not in candidate.parents:
        raise ValueError("Video render job contains an unsafe storage key.")
    return candidate


def _sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as source:
        for chunk in iter(lambda: source.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def _run_ffmpeg(input_path: Path, output_path: Path) -> None:
    ffmpeg = shutil.which("ffmpeg")
    if not ffmpeg:
        raise RuntimeError("FFmpeg is not installed in the video renderer container.")
    output_path.parent.mkdir(parents=True, exist_ok=True)
    temporary = output_path.with_name(output_path.stem + ".part.mp4")
    command = [
        ffmpeg, "-hide_banner", "-loglevel", "error", "-nostdin", "-y",
        "-i", str(input_path),
        "-map", "0:v:0", "-map", "0:a?",
        "-c:v", "libx264", "-preset", os.getenv("STORYFORGE_VIDEO_PRESET", "medium"),
        "-crf", os.getenv("STORYFORGE_VIDEO_CRF", "20"),
        "-pix_fmt", "yuv420p",
        "-vf", "scale=trunc(iw/2)*2:trunc(ih/2)*2",
        "-c:a", "aac", "-b:a", "192k", "-ar", "48000",
        "-movflags", "+faststart",
        "-metadata", "title=StoryForge production export",
        str(temporary),
    ]
    try:
        result = subprocess.run(command, capture_output=True, text=True, check=False, timeout=6 * 60 * 60)
    except Exception:
        temporary.unlink(missing_ok=True)
        raise
    if result.returncode != 0:
        temporary.unlink(missing_ok=True)
        detail = (result.stderr or result.stdout or "FFmpeg failed without diagnostic output.")[-3500:]
        raise RuntimeError(detail)
    if not temporary.is_file() or temporary.stat().st_size == 0:
        temporary.unlink(missing_ok=True)
        raise RuntimeError("FFmpeg completed without producing an MP4 file.")
    os.replace(temporary, output_path)


def _run_frame_sequence(frames_dir: Path, output_path: Path, fps: int, extension: str = "jpg") -> None:
    ffmpeg = shutil.which("ffmpeg")
    if not ffmpeg:
        raise RuntimeError("FFmpeg is not installed in the video renderer container.")
    output_path.parent.mkdir(parents=True, exist_ok=True)
    temporary = output_path.with_name(output_path.stem + ".part.mp4")
    command = [
        ffmpeg, "-hide_banner", "-loglevel", "error", "-nostdin", "-y",
        "-framerate", str(fps), "-i", str(frames_dir / f"frame-%06d.{extension}"),
        "-an", "-c:v", "libx264", "-preset", os.getenv("STORYFORGE_VIDEO_PRESET", "medium"),
        "-crf", os.getenv("STORYFORGE_VIDEO_CRF", "20"), "-pix_fmt", "yuv420p",
        "-movflags", "+faststart", str(temporary),
    ]
    try:
        result = subprocess.run(command, capture_output=True, text=True, check=False, timeout=6 * 60 * 60)
    except Exception:
        temporary.unlink(missing_ok=True)
        raise
    if result.returncode != 0:
        temporary.unlink(missing_ok=True)
        raise RuntimeError((result.stderr or result.stdout or "FFmpeg animatic encoding failed.")[-3500:])
    if not temporary.is_file() or temporary.stat().st_size == 0:
        temporary.unlink(missing_ok=True)
        raise RuntimeError("FFmpeg completed without producing an animatic MP4.")
    os.replace(temporary, output_path)


def _probe_video(path: Path) -> dict:
    ffprobe = shutil.which("ffprobe")
    if not ffprobe:
        raise RuntimeError("FFprobe is not installed in the video renderer container.")
    result = subprocess.run(
        [
            ffprobe, "-v", "error", "-show_entries",
            "format=duration:stream=codec_type,width,height",
            "-of", "json", str(path),
        ],
        capture_output=True, text=True, check=False, timeout=120,
    )
    if result.returncode != 0:
        raise RuntimeError((result.stderr or "FFprobe could not inspect the rendered MP4.")[-2500:])
    data = json.loads(result.stdout or "{}")
    video_stream = next((stream for stream in data.get("streams", []) if stream.get("codec_type") == "video"), None)
    if not video_stream:
        raise RuntimeError("The rendered file contains no video stream.")
    duration = float(data.get("format", {}).get("duration") or 0)
    width, height = int(video_stream.get("width") or 0), int(video_stream.get("height") or 0)
    if duration <= 0 or width <= 0 or height <= 0:
        raise RuntimeError("The rendered MP4 has invalid duration or dimensions.")
    return {"duration_ms": round(duration * 1000), "width": width, "height": height}


def _has_audio_stream(path: Path) -> bool:
    ffprobe = shutil.which("ffprobe")
    if not ffprobe:
        raise RuntimeError("FFprobe is not installed in the video renderer container.")
    result = subprocess.run(
        [ffprobe, "-v", "error", "-select_streams", "a:0", "-show_entries", "stream=index", "-of", "csv=p=0", str(path)],
        capture_output=True, text=True, check=False, timeout=120,
    )
    if result.returncode != 0:
        raise RuntimeError((result.stderr or "FFprobe could not inspect source audio.")[-2000:])
    return bool(result.stdout.strip())


def _filter_path(path: Path) -> str:
    return str(path).replace("\\", "\\\\").replace(":", "\\:").replace("'", "\\'")


def _effect_filters(effects: dict) -> list[str]:
    filters = []
    if not isinstance(effects, dict):
        return filters
    numeric = {}
    for key, low, high in (("brightness", -1.0, 1.0), ("contrast", 0.0, 3.0), ("saturation", 0.0, 3.0)):
        value = effects.get(key)
        if isinstance(value, (int, float)) and not isinstance(value, bool):
            numeric[key] = max(low, min(high, float(value)))
    if numeric:
        filters.append(
            "eq=" + ":".join(f"{key}={value:.4f}" for key, value in numeric.items())
        )
    # Secondary colour-grade controls are deliberately bounded: edit metadata is
    # user-authored JSON and must never be interpolated into an FFmpeg expression.
    gamma = effects.get("gamma")
    if isinstance(gamma, (int, float)) and not isinstance(gamma, bool):
        filters.append(f"eq=gamma={max(0.5, min(2.0, float(gamma))):.4f}")
    temperature = effects.get("temperature")
    if isinstance(temperature, (int, float)) and not isinstance(temperature, bool):
        amount = max(-1.0, min(1.0, float(temperature)))
        filters.append(f"colorbalance=rs={amount * 0.18:.4f}:bs={-amount * 0.18:.4f}")
    tint = effects.get("tint")
    if isinstance(tint, (int, float)) and not isinstance(tint, bool):
        amount = max(-1.0, min(1.0, float(tint)))
        filters.append(f"colorbalance=gs={amount * 0.14:.4f}:ms={amount * 0.08:.4f}")
    sharpen = effects.get("sharpen")
    if isinstance(sharpen, (int, float)) and not isinstance(sharpen, bool) and sharpen > 0:
        amount = max(0.0, min(2.0, float(sharpen)))
        filters.append(f"unsharp=5:5:{amount:.3f}:5:5:0")
    if effects.get("vignette") is True:
        filters.append("vignette=PI/5")
    blur = effects.get("blur")
    if isinstance(blur, (int, float)) and not isinstance(blur, bool) and blur > 0:
        filters.append(f"boxblur={max(1, min(10, int(blur)))}:1")
    if effects.get("grayscale") is True:
        filters.append("hue=s=0")
    return filters


def _loudness_target(profile: str | None) -> int:
    # Integrated loudness targets: web/social are consumer playback targets;
    # broadcast follows the common -23 LUFS programme target; archive stays conservative.
    return {
        "web_streaming": -16,
        "broadcast": -23,
        "archive": -18,
        "social": -14,
    }.get(str(profile or "web_streaming"), -16)


def _render_final_cut_manifest(manifest: dict, work_dir: Path, output_path: Path) -> None:
    ffmpeg = shutil.which("ffmpeg")
    if not ffmpeg:
        raise RuntimeError("FFmpeg is not installed in the video renderer container.")
    if manifest.get("format") != "storyforge-final-cut-render" or int(manifest.get("format_version", 0)) != 1:
        raise RuntimeError("Unsupported Final Cut render manifest.")
    clips = manifest.get("clips")
    if not isinstance(clips, list) or not clips:
        raise RuntimeError("Final Cut render manifest contains no rendered video clips.")
    width = max(320, min(3840, int(manifest.get("width", 1920))))
    height = max(180, min(2160, int(manifest.get("height", 1080))))
    fps = max(12, min(60, int(manifest.get("fps", 24))))
    duration_ms = int(manifest.get("duration_ms", 0))
    if duration_ms <= 0:
        raise RuntimeError("Final Cut render manifest has no positive duration.")

    work_dir.mkdir(parents=True, exist_ok=True)
    command = [ffmpeg, "-hide_banner", "-loglevel", "error", "-nostdin", "-y"]
    source_paths = []
    source_audio = []
    for index, clip in enumerate(clips):
        storage_key = str(clip.get("storage_key") or "")
        source_path = _safe_path(storage_key)
        if not source_path.is_file():
            raise RuntimeError(f'Rendered source "{clip.get("title", index + 1)}" is missing.')
        expected_hash = clip.get("sha256")
        if expected_hash and _sha256(source_path) != expected_hash:
            raise RuntimeError(f'Rendered source "{clip.get("title", index + 1)}" failed its SHA-256 integrity check.')
        source_in = int(clip.get("source_in_ms", -1))
        source_out = int(clip.get("source_out_ms", -1))
        if source_in < 0 or source_out <= source_in:
            raise RuntimeError("Final Cut contains an invalid source trim range.")
        source_paths.append(source_path)
        source_audio.append(_has_audio_stream(source_path))
        command.extend(["-i", str(source_path)])

    audio_manifest = {
        "duration_ms": duration_ms, "sample_rate": 48000, "channels": 2,
        "tracks": manifest.get("audio_tracks") or [],
    }
    audio_mix_path = None
    if audio_manifest["tracks"]:
        audio_mix_path = work_dir / "final-cut-audio.wav"
        render_audio_manifest(audio_manifest, audio_mix_path)
        command.extend(["-i", str(audio_mix_path)])

    filters = []
    clip_labels = []
    for index, clip in enumerate(clips):
        source_in = int(clip["source_in_ms"])
        duration = int(clip["source_out_ms"]) - source_in
        chain = [
            f"trim=start={source_in / 1000:.6f}:duration={duration / 1000:.6f}",
            "setpts=PTS-STARTPTS",
            f"scale={width}:{height}:force_original_aspect_ratio=decrease",
            f"pad={width}:{height}:(ow-iw)/2:(oh-ih)/2",
            f"fps={fps}", "setsar=1", "format=yuv420p", "settb=AVTB",
        ]
        chain.extend(_effect_filters(clip.get("effects") or {}))
        title = str(clip.get("title_overlay") or "").strip()
        if title:
            title_file = work_dir / f"title-{index:04d}.txt"
            title_file.write_text(title[:500], encoding="utf-8")
            chain.append(
                f"drawtext=textfile='{_filter_path(title_file)}':fontcolor=white:fontsize=42:"
                "box=1:boxcolor=black@0.55:boxborderw=18:"
                "x=(w-text_w)/2:y=h-text_h-64"
            )
        label = f"v{index}"
        filters.append(f"[{index}:v:0]{','.join(chain)}[{label}]")
        clip_labels.append(label)

    merged = clip_labels[0]
    elapsed_ms = int(clips[0]["duration_ms"])
    for index in range(1, len(clips)):
        clip = clips[index]
        incoming = clip_labels[index]
        transition = clip.get("transition", "cut")
        overlap_ms = max(0, int(clip.get("transition_duration_ms", 0)))
        next_label = f"vm{index}"
        if transition in ("fade", "dissolve", "wipeleft", "wiperight", "slideleft", "slideright", "smoothleft", "smoothright", "circleopen", "circleclose", "fadeblack", "fadewhite", "pixelize") and overlap_ms > 0:
            filters.append(
                f"[{merged}][{incoming}]xfade=transition={transition}:"
                f"duration={overlap_ms / 1000:.6f}:offset={int(clip['timeline_start_ms']) / 1000:.6f}[{next_label}]"
            )
            elapsed_ms += int(clip["duration_ms"]) - overlap_ms
        else:
            filters.append(f"[{merged}][{incoming}]concat=n=2:v=1:a=0[{next_label}]")
            elapsed_ms += int(clip["duration_ms"])
        merged = next_label
    subtitle_label = merged
    subtitles = manifest.get("subtitles") or []
    if not isinstance(subtitles, list):
        raise RuntimeError("Final Cut subtitles must be a list of timed cues.")
    for cue_index, cue in enumerate(subtitles):
        if not isinstance(cue, dict):
            continue
        start_ms = max(0, int(cue.get("start_ms", 0)))
        end_ms = min(duration_ms, int(cue.get("end_ms", 0)))
        text_value = str(cue.get("text") or "").strip()
        speaker = str(cue.get("speaker") or "").strip()
        if not text_value or end_ms <= start_ms:
            continue
        caption = f"{speaker}:\n{text_value}" if speaker else text_value
        caption_path = work_dir / f"subtitle-{cue_index:05d}.txt"
        caption_path.write_text(caption[:4000], encoding="utf-8")
        next_label = f"sub{cue_index}"
        subtitle_style = manifest.get("subtitle_style") or {}
        font_size = max(18, min(72, int(subtitle_style.get("font_size", max(22, min(64, int(height * 0.032)))))))
        position = subtitle_style.get("position", "bottom")
        y_position = {
            "bottom": "h-text_h-56",
            "middle": "(h-text_h)/2",
            "top": "56",
        }.get(position, "h-text_h-56")
        opacity = max(0.0, min(1.0, float(subtitle_style.get("box_opacity", 0.72))))
        text_color = str(subtitle_style.get("text_color", "#ffffff"))
        if not re.fullmatch(r"#[0-9a-fA-F]{6}", text_color):
            raise RuntimeError("Final Cut subtitle text color is invalid.")
        filters.append(
            f"[{subtitle_label}]drawtext=textfile='{_filter_path(caption_path)}':expansion=none:"
            f"fontcolor=0x{text_color[1:]}:fontsize={font_size}:line_spacing=8:"
            f"box=1:boxcolor=black@{opacity:.3f}:boxborderw=14:"
            f"x=(w-text_w)/2:y={y_position}:enable='between(t,{start_ms / 1000:.6f},{end_ms / 1000:.6f})'[{next_label}]"
        )
        subtitle_label = next_label

    title_cards = manifest.get("title_cards") or []
    if not isinstance(title_cards, list):
        raise RuntimeError("Final Cut title cards must be a list.")
    for card_index, card in enumerate(title_cards):
        if not isinstance(card, dict):
            continue
        start_ms = max(0, int(card.get("start_ms", 0)))
        end_ms = min(duration_ms, int(card.get("end_ms", 0)))
        title_text = str(card.get("title") or "").strip()
        subtitle_text = str(card.get("subtitle") or "").strip()
        if not title_text or end_ms <= start_ms:
            continue
        background = str(card.get("background_color", "#08090d"))
        text_color = str(card.get("text_color", "#ffffff"))
        if not re.fullmatch(r"#[0-9a-fA-F]{6}", background) or not re.fullmatch(r"#[0-9a-fA-F]{6}", text_color):
            raise RuntimeError("Final Cut title card colors must be six-digit hexadecimal values.")
        style = card.get("style", "cinematic")
        if style not in ("cinematic", "minimal", "credits"):
            raise RuntimeError("Final Cut title card style is invalid.")
        title_path = work_dir / f"title-card-{card_index:04d}.txt"
        title_path.write_text(title_text[:240], encoding="utf-8")
        subtitle_path = work_dir / f"title-card-subtitle-{card_index:04d}.txt"
        subtitle_path.write_text(subtitle_text[:500], encoding="utf-8")
        title_size = max(28, min(112, int(height * (0.055 if style == "cinematic" else 0.042 if style == "minimal" else 0.032))))
        subtitle_size = max(18, min(54, int(height * (0.026 if style != "credits" else 0.022))))
        start = start_ms / 1000
        end = end_ms / 1000
        next_label = f"titlecard{card_index}"
        filters.append(
            f"[{subtitle_label}]drawbox=x=0:y=0:w=iw:h=ih:color=0x{background[1:]}@1:t=fill:"
            f"enable='between(t,{start:.6f},{end:.6f})',"
            f"drawtext=textfile='{_filter_path(title_path)}':expansion=none:"
            f"fontcolor=0x{text_color[1:]}:fontsize={title_size}:"
            f"x=(w-text_w)/2:y=(h-text_h)/2-24:"
            f"enable='between(t,{start:.6f},{end:.6f})'[{next_label}]"
        )
        subtitle_label = next_label
        if subtitle_text:
            next_label = f"titlecardsub{card_index}"
            filters.append(
                f"[{subtitle_label}]drawtext=textfile='{_filter_path(subtitle_path)}':expansion=none:"
                f"fontcolor=0x{text_color[1:]}:fontsize={subtitle_size}:"
                f"x=(w-text_w)/2:y=(h-text_h)/2+{title_size}:"
                f"enable='between(t,{start:.6f},{end:.6f})'[{next_label}]"
            )
            subtitle_label = next_label
    filters.append(f"[{subtitle_label}]trim=duration={duration_ms / 1000:.6f},setpts=PTS-STARTPTS[vout]")

    audio_labels = []
    for index, clip in enumerate(clips):
        if not source_audio[index]:
            continue
        source_in = int(clip["source_in_ms"])
        duration = int(clip["source_out_ms"]) - source_in
        delay = max(0, int(clip.get("timeline_start_ms", 0)))
        label = f"va{index}"
        audio_chain = [
            f"atrim=start={source_in / 1000:.6f}:duration={duration / 1000:.6f}",
            "asetpts=PTS-STARTPTS", "aformat=sample_fmts=fltp:sample_rates=48000:channel_layouts=stereo",
        ]
        fade_in_ms = max(0, int(clip.get("transition_duration_ms", 0)))
        next_clip = clips[index + 1] if index + 1 < len(clips) else None
        fade_out_ms = (
            max(0, int(next_clip.get("transition_duration_ms", 0)))
            if next_clip and next_clip.get("transition") in ("fade", "dissolve") else 0
        )
        if fade_in_ms:
            audio_chain.append(f"afade=t=in:st=0:d={fade_in_ms / 1000:.6f}")
        if fade_out_ms:
            fade_out_ms = min(fade_out_ms, duration)
            audio_chain.append(
                f"afade=t=out:st={(duration - fade_out_ms) / 1000:.6f}:d={fade_out_ms / 1000:.6f}"
            )
        audio_chain.append(f"adelay={delay}|{delay}")
        filters.append(f"[{index}:a:0]{','.join(audio_chain)}[{label}]")
        audio_labels.append(label)

    if audio_mix_path is not None:
        mix_index = len(clips)
        filters.append(
            f"[{mix_index}:a:0]atrim=duration={duration_ms / 1000:.6f},asetpts=PTS-STARTPTS,"
            f"aformat=sample_fmts=fltp:sample_rates=48000:channel_layouts=stereo[externalmix]"
        )
        audio_labels.append("externalmix")
    if audio_labels:
        joined = "".join(f"[{label}]" for label in audio_labels)
        filters.append(
            f"{joined}amix=inputs={len(audio_labels)}:duration=longest:dropout_transition=0:normalize=0,"
            f"apad=whole_dur={duration_ms / 1000:.6f},atrim=duration={duration_ms / 1000:.6f},"
            "alimiter=limit=0.98:level=false,"
            f"loudnorm=I={_loudness_target(manifest.get('delivery_profile'))}:TP=-1.5:LRA=11,"
            "asetpts=PTS-STARTPTS[aout]"
        )

    command.extend([
        "-filter_complex", ";".join(filters), "-map", "[vout]",
    ])
    if audio_labels:
        command.extend(["-map", "[aout]", "-c:a", "aac", "-b:a", "256k", "-ar", "48000"])
    else:
        command.append("-an")
    output_path.parent.mkdir(parents=True, exist_ok=True)
    temporary = output_path.with_name(output_path.stem + ".part.mp4")
    command.extend([
        "-t", f"{duration_ms / 1000:.6f}",
        "-c:v", "libx264", "-preset", os.getenv("STORYFORGE_VIDEO_PRESET", "medium"),
        "-crf", str({"web_streaming": 19, "broadcast": 18, "archive": 16, "social": 21}.get(str(manifest.get("delivery_profile") or "web_streaming"), 19)),
        "-profile:v", "high", "-pix_fmt", "yuv420p",
        "-movflags", "+faststart", "-metadata", f"title={str(manifest.get('title') or 'StoryForge Final Cut')[:200]}",
        "-metadata", f"comment=StoryForge delivery profile: {str(manifest.get('delivery_profile') or 'web_streaming')}",
        str(temporary),
    ])
    try:
        result = subprocess.run(command, capture_output=True, text=True, check=False, timeout=8 * 60 * 60)
    except Exception:
        temporary.unlink(missing_ok=True)
        raise
    if result.returncode != 0:
        temporary.unlink(missing_ok=True)
        raise RuntimeError((result.stderr or result.stdout or "Final Cut FFmpeg assembly failed.")[-4000:])
    if not temporary.is_file() or temporary.stat().st_size == 0:
        temporary.unlink(missing_ok=True)
        raise RuntimeError("Final Cut FFmpeg assembly produced no MP4 output.")
    os.replace(temporary, output_path)


def claim_next_job() -> tuple[uuid.UUID, dict] | None:
    with SessionLocal() as db:
        job = db.scalar(
            select(VideoRenderJob)
            .where(VideoRenderJob.status == "queued")
            .order_by(VideoRenderJob.created_at, VideoRenderJob.id)
            .with_for_update(skip_locked=True)
            .limit(1)
        )
        if job is None:
            return None
        job.status = "running"
        job.started_at = datetime.now(timezone.utc)
        job.error_message = ""
        job_id = job.id
        snapshot = {
            "project_id": str(job.project_id), "sequence_id": str(job.sequence_id),
            "sequence_revision": job.sequence_revision, "title": job.title,
            "source_filename": job.source_filename, "render_source": job.render_source,
            "render_manifest": job.render_manifest,
            "input_storage_key": job.input_storage_key, "input_sha256": job.input_sha256,
            "created_by_user_id": str(job.created_by_user_id),
        }
        db.commit()
        return job_id, snapshot


def run_quality_control(output_path: Path, manifest: dict, expected_sha256: str | None = None) -> dict:
    """Inspect a completed master without mutating its immutable render snapshot."""
    from fractions import Fraction

    checks: list[dict] = []

    def add_check(key: str, label: str, status: str, detail: str, value=None):
        row = {"key": key, "label": label, "status": status, "detail": detail}
        if value is not None:
            row["value"] = value
        checks.append(row)

    if not output_path.is_file():
        add_check("master_file", "Master file", "fail", "The rendered MP4 is missing from storage.")
        return {"status": "failed", "checks": checks}

    digest = _sha256(output_path)
    if expected_sha256 and digest != expected_sha256:
        add_check("integrity", "Master integrity", "fail", "The stored master does not match its recorded SHA-256 checksum.")
    else:
        add_check("integrity", "Master integrity", "pass", "The master file exists and its SHA-256 checksum is valid.", digest)

    ffprobe = shutil.which("ffprobe")
    ffmpeg = shutil.which("ffmpeg")
    if not ffprobe or not ffmpeg:
        add_check("media_tools", "Media inspection tools", "fail", "FFmpeg and FFprobe must both be installed for full quality control.")
        return {"status": "failed", "checks": checks}

    probe = subprocess.run(
        [ffprobe, "-v", "error", "-show_entries",
         "format=duration,size:stream=codec_type,codec_name,width,height,avg_frame_rate,r_frame_rate,sample_rate,channels,pix_fmt",
         "-of", "json", str(output_path)],
        capture_output=True, text=True, check=False, timeout=180,
    )
    if probe.returncode != 0:
        add_check("container", "MP4 container", "fail", (probe.stderr or "FFprobe could not inspect the master.")[-1500:])
        return {"status": "failed", "checks": checks}

    data = json.loads(probe.stdout or "{}")
    streams = data.get("streams", [])
    video = next((stream for stream in streams if stream.get("codec_type") == "video"), None)
    audio = next((stream for stream in streams if stream.get("codec_type") == "audio"), None)
    duration_ms = round(float(data.get("format", {}).get("duration") or 0) * 1000)
    if not video or duration_ms <= 0:
        add_check("container", "MP4 container", "fail", "The master has no valid video stream or duration.")
        return {"status": "failed", "checks": checks}

    add_check("container", "MP4 container", "pass", "The MP4 is readable and contains a video stream.",
              {"duration_ms": duration_ms, "size_bytes": int(data.get("format", {}).get("size") or output_path.stat().st_size)})

    expected_width, expected_height = int(manifest.get("width", 0)), int(manifest.get("height", 0))
    actual_width, actual_height = int(video.get("width") or 0), int(video.get("height") or 0)
    dimensions_ok = actual_width == expected_width and actual_height == expected_height
    add_check("resolution", "Resolution", "pass" if dimensions_ok else "fail",
              f"Expected {expected_width}×{expected_height}; found {actual_width}×{actual_height}.",
              {"width": actual_width, "height": actual_height})

    expected_fps = int(manifest.get("fps", 0))
    try:
        actual_fps = float(Fraction(video.get("avg_frame_rate") or video.get("r_frame_rate") or "0/1"))
    except (ValueError, ZeroDivisionError):
        actual_fps = 0.0
    fps_ok = expected_fps > 0 and abs(actual_fps - expected_fps) < 0.05
    add_check("frame_rate", "Frame rate", "pass" if fps_ok else "fail",
              f"Expected {expected_fps} fps; found {actual_fps:.3f} fps.",
              {"expected_fps": expected_fps, "actual_fps": round(actual_fps, 3)})

    expected_duration = int(manifest.get("duration_ms", 0))
    duration_delta = abs(duration_ms - expected_duration)
    duration_ok = expected_duration > 0 and duration_delta <= max(1000, int(expected_duration * 0.02))
    add_check("duration", "Runtime", "pass" if duration_ok else "warning",
              f"Timeline estimate {expected_duration} ms; encoded master {duration_ms} ms (difference {duration_delta} ms).",
              {"expected_ms": expected_duration, "actual_ms": duration_ms})

    if audio:
        add_check("audio_stream", "Audio stream", "pass", "An audio stream is present.",
                  {"codec": audio.get("codec_name"), "sample_rate": audio.get("sample_rate"), "channels": audio.get("channels")})
    else:
        add_check("audio_stream", "Audio stream", "warning", "No audio stream is present; confirm that a silent master is intentional.")

    source_issues = []
    for index, clip in enumerate(manifest.get("clips") or []):
        key = str(clip.get("storage_key") or "")
        try:
            source_path = _safe_path(key)
            if not key or not source_path.is_file():
                source_issues.append(f"Clip {index + 1} ({clip.get('title') or 'untitled'}) is missing.")
            elif clip.get("sha256") and _sha256(source_path) != clip["sha256"]:
                source_issues.append(f"Clip {index + 1} ({clip.get('title') or 'untitled'}) failed its source checksum.")
        except (OSError, ValueError):
            source_issues.append(f"Clip {index + 1} has an invalid or inaccessible source path.")
    add_check("source_media", "Source media", "pass" if not source_issues else "fail",
              "All source clips are present and match their recorded checksums." if not source_issues else " ".join(source_issues),
              {"clips_checked": len(manifest.get("clips") or [])})

    subtitle_issues = []
    previous_end = -1
    subtitle_count = 0
    for cue in manifest.get("subtitles") or []:
        if not isinstance(cue, dict):
            subtitle_issues.append("A subtitle cue is malformed.")
            continue
        subtitle_count += 1
        start_ms, end_ms = int(cue.get("start_ms", -1)), int(cue.get("end_ms", -1))
        if start_ms < 0 or end_ms <= start_ms or end_ms > duration_ms:
            subtitle_issues.append(f"Subtitle cue {subtitle_count} has invalid or out-of-range timing.")
        if previous_end >= 0 and start_ms < previous_end:
            subtitle_issues.append(f"Subtitle cue {subtitle_count} overlaps the preceding cue.")
        previous_end = max(previous_end, end_ms)
    add_check("subtitles", "Subtitle timing", "pass" if not subtitle_issues else "warning",
              f"{subtitle_count} cues checked; timing is valid." if not subtitle_issues else " ".join(subtitle_issues),
              {"cues_checked": subtitle_count})

    video_scan = subprocess.run(
        [ffmpeg, "-hide_banner", "-loglevel", "info", "-nostats", "-i", str(output_path),
         "-map", "0:v:0", "-vf", "blackdetect=d=1.0:pix_th=0.10,freezedetect=n=-50dB:d=2.0",
         "-an", "-f", "null", "-"],
        capture_output=True, text=True, check=False, timeout=6 * 60 * 60,
    )
    if video_scan.returncode != 0:
        add_check("picture_scan", "Black/frozen-frame scan", "warning",
                  (video_scan.stderr or "FFmpeg could not complete the picture scan.")[-1500:])
    else:
        log = video_scan.stderr or ""
        black_events = len(re.findall(r"black_start:", log))
        freeze_events = len(re.findall(r"freeze_start:", log))
        scan_status = "warning" if black_events or freeze_events else "pass"
        add_check("picture_scan", "Black/frozen-frame scan", scan_status,
                  f"Detected {black_events} black segment(s) of at least 1 s and {freeze_events} frozen segment(s) of at least 2 s. Review flagged sections; intentional fades or still shots may be valid.",
                  {"black_segments": black_events, "frozen_segments": freeze_events})

    if audio:
        audio_scan = subprocess.run(
            [ffmpeg, "-hide_banner", "-loglevel", "info", "-nostats", "-i", str(output_path),
             "-map", "0:a:0", "-vn", "-af", "ebur128=peak=true", "-f", "null", "-"],
            capture_output=True, text=True, check=False, timeout=6 * 60 * 60,
        )
        if audio_scan.returncode != 0:
            add_check("audio_loudness", "Audio loudness", "warning",
                      (audio_scan.stderr or "FFmpeg could not complete the loudness scan.")[-1500:])
        else:
            log = audio_scan.stderr or ""
            integrated = re.findall(r"^\s*I:\s*(-?\d+(?:\.\d+)?)\s*LUFS", log, re.MULTILINE)
            true_peak = re.findall(r"^\s*Peak:\s*(-?\d+(?:\.\d+)?)\s*dBFS", log, re.MULTILINE)
            measured_i = float(integrated[-1]) if integrated else None
            measured_peak = float(true_peak[-1]) if true_peak else None
            target = _loudness_target(manifest.get("delivery_profile"))
            loudness_ok = measured_i is not None and abs(measured_i - target) <= 2.0
            peak_ok = measured_peak is None or measured_peak <= -0.1
            audio_status = "pass" if loudness_ok and peak_ok else "warning"
            details = f"Target {target} LUFS; measured {measured_i:.1f} LUFS." if measured_i is not None else "Integrated loudness measurement was unavailable."
            if measured_peak is not None:
                details += f" Measured peak {measured_peak:.1f} dBFS."
            add_check("audio_loudness", "Audio loudness and peak", audio_status, details,
                      {"target_lufs": target, "integrated_lufs": measured_i, "peak_dbfs": measured_peak})

    statuses = [item["status"] for item in checks]
    overall = "failed" if "fail" in statuses else ("review" if "warning" in statuses else "passed")
    return {
        "status": overall,
        "scanned_at": datetime.now(timezone.utc).isoformat(),
        "master": {"sha256": digest, "size_bytes": output_path.stat().st_size, "duration_ms": duration_ms,
                   "width": actual_width, "height": actual_height, "frame_rate": round(actual_fps, 3)},
        "checks": checks,
        "summary": {"passed": statuses.count("pass"), "warnings": statuses.count("warning"), "failed": statuses.count("fail")},
    }


def process_job(job_id: uuid.UUID, snapshot: dict) -> None:
    output_key = f"video-exports/final/{snapshot['project_id']}/{job_id}.mp4"
    output_path = _safe_path(output_key)
    input_path = _safe_path(snapshot["input_storage_key"]) if snapshot.get("input_storage_key") else None
    work_dir = _safe_path(f"video-exports/work/{job_id}")
    try:
        render_source = snapshot.get("render_source", "webm_upload")
        if render_source == "final_cut":
            manifest = snapshot.get("render_manifest")
            if not isinstance(manifest, dict):
                raise RuntimeError("Final Cut render job has no immutable render manifest.")
            if str(manifest.get("project_id")) != snapshot["project_id"] or str(manifest.get("sequence_id")) != snapshot["sequence_id"]:
                raise RuntimeError("Final Cut manifest project or sequence does not match its render job.")
            if int(manifest.get("sequence_revision", -1)) != int(snapshot["sequence_revision"]):
                raise RuntimeError("Final Cut manifest revision does not match its render job.")
            _render_final_cut_manifest(manifest, work_dir, output_path)
            print(f"Assembled rendered-only Final Cut {job_id}.", flush=True)
        elif render_source == "headless_animatic":
            manifest = snapshot.get("render_manifest")
            if not isinstance(manifest, dict):
                raise RuntimeError("Headless render job has no immutable scene manifest.")
            if str(manifest.get("project_id")) != snapshot["project_id"]:
                raise RuntimeError("Headless scene manifest project does not match its render job.")
            if str(manifest.get("sequence_id")) != snapshot["sequence_id"]:
                raise RuntimeError("Headless scene manifest sequence does not match its render job.")
            if int(manifest.get("sequence_revision", -1)) != int(snapshot["sequence_revision"]):
                raise RuntimeError("Headless scene manifest revision does not match its render job.")
            work_dir.mkdir(parents=True, exist_ok=True)
            frame_count = render_manifest_frames(manifest, work_dir)
            _run_frame_sequence(work_dir, output_path, int(manifest.get("fps", 24)))
            print(f"Rendered {frame_count} headless animatic frames for {job_id}.", flush=True)
        elif render_source == "headless_3d":
            manifest = snapshot.get("render_manifest")
            if not isinstance(manifest, dict):
                raise RuntimeError("Headless 3D render job has no immutable scene manifest.")
            if str(manifest.get("project_id")) != snapshot["project_id"] or str(manifest.get("sequence_id")) != snapshot["sequence_id"]:
                raise RuntimeError("Headless 3D manifest project or sequence does not match its render job.")
            if int(manifest.get("sequence_revision", -1)) != int(snapshot["sequence_revision"]):
                raise RuntimeError("Headless 3D manifest revision does not match its render job.")
            work_dir.mkdir(parents=True, exist_ok=True)
            frame_count = render_headless_3d_frames(manifest, work_dir)
            _run_frame_sequence(work_dir, output_path, int(manifest.get("fps", 24)), extension="png")
            print(f"Rendered {frame_count} headless Three.js frames for {job_id}.", flush=True)
        elif render_source == "webm_upload":
            if input_path is None or not input_path.is_file():
                raise RuntimeError("Uploaded WebM source is missing from shared storage.")
            if _sha256(input_path) != snapshot["input_sha256"]:
                raise RuntimeError("Uploaded WebM source failed its SHA-256 integrity check.")
            _run_ffmpeg(input_path, output_path)
        else:
            raise RuntimeError(f"Unsupported video render source: {render_source}")
        metadata = _probe_video(output_path)
        size = output_path.stat().st_size
        digest = _sha256(output_path)
        with SessionLocal() as db:
            job = db.get(VideoRenderJob, job_id)
            if job is None:
                output_path.unlink(missing_ok=True)
                return
            asset = ProductionVideoAsset(
                project_id=job.project_id, sequence_id=job.sequence_id,
                render_job_id=job.id, sequence_revision=job.sequence_revision,
                title=job.title, original_filename=f"storyforge-{job.id}.mp4",
                content_type="video/mp4", size_bytes=size, sha256=digest,
                storage_key=output_key, duration_ms=metadata["duration_ms"],
                width=metadata["width"], height=metadata["height"],
                created_by_user_id=job.created_by_user_id,
            )
            db.add(asset)
            job.status = "completed"
            job.output_size_bytes = size
            job.output_sha256 = digest
            job.output_storage_key = output_key
            job.output_content_type = "video/mp4"
            job.duration_ms = metadata["duration_ms"]
            job.width = metadata["width"]
            job.height = metadata["height"]
            job.error_message = ""
            job.completed_at = datetime.now(timezone.utc)
            db.commit()
        if input_path is not None:
            input_path.unlink(missing_ok=True)
    except Exception as error:
        output_path.unlink(missing_ok=True)
        with SessionLocal() as db:
            job = db.get(VideoRenderJob, job_id)
            if job is not None:
                job.status = "failed"
                job.error_message = str(error)[-4000:]
                job.completed_at = datetime.now(timezone.utc)
                db.commit()
    finally:
        shutil.rmtree(work_dir, ignore_errors=True)


def recover_stale_jobs(stale_after_hours: int = 12) -> int:
    cutoff = datetime.now(timezone.utc) - timedelta(hours=stale_after_hours)
    recovered = 0
    with SessionLocal() as db:
        stale = db.scalars(
            select(VideoRenderJob)
            .where(VideoRenderJob.status == "running", VideoRenderJob.started_at < cutoff)
            .with_for_update(skip_locked=True)
        ).all()
        for job in stale:
            if job.render_source in ("headless_animatic", "headless_3d", "final_cut") or (
                job.input_storage_key and _safe_path(job.input_storage_key).is_file()
            ):
                job.status = "queued"
                job.started_at = None
                job.error_message = "Render was re-queued after an interrupted worker process."
            else:
                job.status = "failed"
                job.error_message = "Render worker stopped and the uploaded source is missing."
                job.completed_at = datetime.now(timezone.utc)
            recovered += 1
        db.commit()
    return recovered


def run_worker(poll_seconds: float = 2.0) -> None:
    recovered = recover_stale_jobs()
    print(f"StoryForge video renderer started. Re-queued or failed {recovered} interrupted jobs.", flush=True)
    while True:
        claimed = claim_next_job()
        if claimed is None:
            time.sleep(poll_seconds)
            continue
        job_id, snapshot = claimed
        print(f"Encoding video job {job_id}.", flush=True)
        process_job(job_id, snapshot)
        print(f"Finished video job {job_id}.", flush=True)


if __name__ == "__main__":
    run_worker()
