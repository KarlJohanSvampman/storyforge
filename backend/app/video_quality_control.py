import hashlib
import json
import os
import re
import shutil
import subprocess
from datetime import datetime, timezone
from pathlib import Path


def _media_root() -> Path:
    return Path(os.getenv("STORYFORGE_PRODUCTION_MEDIA_DIR", "/app/storage/production-audio")).resolve()


def _safe_path(storage_key: str) -> Path:
    root = _media_root()
    candidate = (root / storage_key).resolve()
    if root != candidate and root not in candidate.parents:
        raise ValueError("Quality-control manifest contains an unsafe storage key.")
    return candidate


def _sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as source:
        for chunk in iter(lambda: source.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def _loudness_target(profile: str | None) -> int:
    return {
        "web_streaming": -16,
        "broadcast": -23,
        "archive": -18,
        "social": -14,
    }.get(str(profile or "web_streaming"), -16)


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
         "-map", "0:v:0", "-vf", "blackdetect=d=0.01:pix_th=0.10,freezedetect=n=-50dB:d=2.0",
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
                  f"Detected {black_events} black segment(s) of at least 0.01 s and {freeze_events} frozen segment(s) of at least 2 s. Review flagged sections; intentional fades or still shots may be valid.",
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


