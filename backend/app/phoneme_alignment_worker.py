"""Isolated MFA worker. Requires language models installed in its container."""
import json
import os
import shutil
import subprocess
import tempfile
import time
import uuid
from datetime import datetime, timezone
from pathlib import Path

from sqlalchemy import select
from .database import SessionLocal
from .models import PhonemeAlignmentJob


def _media_root() -> Path:
    return Path(os.getenv("STORYFORGE_PRODUCTION_MEDIA_DIR", "/app/storage/production-audio")).resolve()


def _safe_media_path(key: str) -> Path:
    root = _media_root()
    path = (root / key).resolve()
    if root not in path.parents:
        raise ValueError("Alignment job contains an unsafe media storage key.")
    return path


def _model(language: str) -> tuple[str, str]:
    if language == "sv":
        return (
            os.getenv("MFA_SWEDISH_DICTIONARY", "swedish"),
            os.getenv("MFA_SWEDISH_ACOUSTIC_MODEL", "swedish"),
        )
    return (
        os.getenv("MFA_ENGLISH_DICTIONARY", "english_us_arpa"),
        os.getenv("MFA_ENGLISH_ACOUSTIC_MODEL", "english_us_arpa"),
    )


def _extract_phones(value):
    """Normalize MFA JSON interval structures into millisecond phoneme marks."""
    found = []
    def visit(node):
        if isinstance(node, dict):
            label = node.get("label") or node.get("phone") or node.get("phoneme")
            start = node.get("begin", node.get("start"))
            end = node.get("end")
            if label and isinstance(start, (int, float)) and isinstance(end, (int, float)) and end > start:
                found.append({
                    "phoneme": str(label),
                    "start_ms": round(float(start) * 1000),
                    "end_ms": round(float(end) * 1000),
                })
            for child in node.values():
                if isinstance(child, (dict, list)):
                    visit(child)
        elif isinstance(node, list):
            for child in node:
                visit(child)
    visit(value)
    # MFA output may contain the same interval nested in parent and child objects.
    unique = {(p["phoneme"], p["start_ms"], p["end_ms"]): p for p in found}
    return sorted(unique.values(), key=lambda p: (p["start_ms"], p["end_ms"]))


def _align(job: PhonemeAlignmentJob) -> tuple[list[dict], str, str]:
    source = _safe_media_path(job.voice_storage_key)
    if not source.is_file():
        raise RuntimeError("The voice recording file is missing from production media storage.")
    dictionary, acoustic = _model(job.language_code)
    mfa = shutil.which("mfa")
    ffmpeg = shutil.which("ffmpeg")
    if not mfa or not ffmpeg:
        raise RuntimeError("The isolated aligner worker requires both Montreal Forced Aligner (mfa) and FFmpeg.")
    with tempfile.TemporaryDirectory(prefix="storyforge-align-") as directory:
        work = Path(directory)
        audio = work / "voice.wav"
        text = work / "dialogue.txt"
        output = work / "alignment.json"
        subprocess.run(
            [ffmpeg, "-hide_banner", "-loglevel", "error", "-nostdin", "-y", "-i", str(source),
             "-vn", "-ac", "1", "-ar", "16000", "-c:a", "pcm_s16le", str(audio)],
            check=True, capture_output=True, text=True, timeout=600,
        )
        text.write_text(job.dialogue_text.strip(), encoding="utf-8")
        command = [
            mfa, "align_one", str(audio), str(text), dictionary, acoustic,
            str(output), "--output_format", "json", "--clean",
        ]
        result = subprocess.run(command, capture_output=True, text=True, timeout=3600)
        if result.returncode:
            raise RuntimeError((result.stderr or result.stdout or "MFA alignment failed.")[-4000:])
        if not output.is_file():
            raise RuntimeError("MFA completed without producing its JSON alignment.")
        parsed = json.loads(output.read_text(encoding="utf-8"))
        phones = _extract_phones(parsed)
        if not phones:
            raise RuntimeError("MFA output contained no timed phoneme intervals; check the selected language models and dictionary.")
        return phones, "Montreal Forced Aligner", acoustic


def process_one() -> bool:
    with SessionLocal() as db:
        job = db.scalar(
            select(PhonemeAlignmentJob)
            .where(PhonemeAlignmentJob.status == "queued")
            .order_by(PhonemeAlignmentJob.created_at)
            .with_for_update(skip_locked=True)
            .limit(1)
        )
        if job is None:
            db.rollback()
            return False
        job.status = "processing"
        job.started_at = datetime.now(timezone.utc)
        db.commit()
        job_id = job.id
    try:
        with SessionLocal() as db:
            job = db.get(PhonemeAlignmentJob, job_id)
            phones, aligner, model = _align(job)
            job.phonemes = phones
            job.aligner_name = aligner
            job.model_name = model
            job.status = "completed"
            job.error_message = ""
            job.completed_at = datetime.now(timezone.utc)
            db.commit()
    except Exception as exc:
        with SessionLocal() as db:
            job = db.get(PhonemeAlignmentJob, job_id)
            if job:
                job.status = "failed"
                job.error_message = str(exc)[:4000]
                job.completed_at = datetime.now(timezone.utc)
                db.commit()
    return True


def main():
    while True:
        if not process_one():
            time.sleep(float(os.getenv("STORYFORGE_ALIGNER_POLL_SECONDS", "2")))


if __name__ == "__main__":
    main()
