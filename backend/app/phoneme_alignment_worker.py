"""Isolated English MFA worker for screenplay-to-voice phoneme alignment."""
import json
import os
import shutil
import subprocess
import tempfile
import time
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


def _model(language: str) -> str:
    if language != "en":
        raise ValueError(f"Unsupported phoneme alignment language: {language}")
    # MFA 3.4+ Hugging Face bundles include the acoustic model, dictionary and G2P.
    return os.getenv("MFA_ENGLISH_MODEL", "MontrealCorpusTools/english_mfa")


def _alignment_command(mfa: str, audio: Path, text: Path, model: str, output: Path) -> list[str]:
    """Build a command using options documented for MFA 3.4+ align_one_hf."""
    return [
        mfa, "align_one_hf", str(audio), str(text), model, str(output),
        "--output_format", "json", "--use_g2p", "--num_jobs", "1",
    ]


def _run(command: list[str], *, timeout: int, label: str) -> subprocess.CompletedProcess:
    try:
        result = subprocess.run(command, capture_output=True, text=True, timeout=timeout)
    except subprocess.TimeoutExpired as exc:
        raise RuntimeError(f"{label} timed out after {timeout} seconds.") from exc
    if result.returncode:
        detail = (result.stderr or result.stdout or f"exit code {result.returncode}").strip()
        raise RuntimeError(f"{label} failed: {detail[-4000:]}")
    return result


def _extract_phones(value):
    """Normalize MFA's JSON TextGrid tiers (and compatible interval objects)."""
    found = []

    def add(start, end, label):
        if not isinstance(label, str) or not label.strip():
            return
        if not isinstance(start, (int, float)) or not isinstance(end, (int, float)) or end <= start:
            return
        found.append({
            "phoneme": label.strip(),
            "start_ms": round(float(start) * 1000),
            "end_ms": round(float(end) * 1000),
        })

    # MFA's documented JSON exporter writes:
    # {"tiers": {"phones": {"type": "interval", "entries": [[begin, end, label], ...]}}}
    tiers = value.get("tiers") if isinstance(value, dict) else None
    if isinstance(tiers, dict):
        for tier_name, tier in tiers.items():
            normalized_name = tier_name.rsplit(" - ", 1)[-1].strip().lower()
            if normalized_name not in {"phone", "phones"} or not isinstance(tier, dict):
                continue
            entries = tier.get("entries", [])
            if not isinstance(entries, list):
                continue
            for entry in entries:
                if isinstance(entry, (list, tuple)) and len(entry) >= 3:
                    add(entry[0], entry[1], entry[2])
                elif isinstance(entry, dict):
                    add(
                        entry.get("begin", entry.get("start", entry.get("xmin"))),
                        entry.get("end", entry.get("xmax")),
                        entry.get("label", entry.get("phone", entry.get("phoneme", entry.get("text")))),
                    )
        unique = {(p["phoneme"], p["start_ms"], p["end_ms"]): p for p in found}
        return sorted(unique.values(), key=lambda p: (p["start_ms"], p["end_ms"]))

    # Also accept common aligner-adapter interval structures for forward compatibility.
    if not found:
        def visit(node):
            if isinstance(node, dict):
                label = node.get("label") or node.get("phone") or node.get("phoneme") or node.get("text")
                start = node.get("begin", node.get("start", node.get("xmin")))
                end = node.get("end", node.get("xmax"))
                add(start, end, label)
                for child in node.values():
                    if isinstance(child, (dict, list)):
                        visit(child)
            elif isinstance(node, list):
                for child in node:
                    if isinstance(child, (dict, list)):
                        visit(child)
        visit(value)

    unique = {(p["phoneme"], p["start_ms"], p["end_ms"]): p for p in found}
    return sorted(unique.values(), key=lambda p: (p["start_ms"], p["end_ms"]))


def _align(job: PhonemeAlignmentJob) -> tuple[list[dict], str, str]:
    source = _safe_media_path(job.voice_storage_key)
    if not source.is_file():
        raise RuntimeError("The voice recording file is missing from production media storage.")
    model_id = _model(job.language_code)
    mfa = shutil.which("mfa")
    ffmpeg = shutil.which("ffmpeg")
    if not mfa or not ffmpeg:
        raise RuntimeError("The isolated aligner worker requires both Montreal Forced Aligner (mfa) and FFmpeg.")
    with tempfile.TemporaryDirectory(prefix="storyforge-align-") as directory:
        work = Path(directory)
        audio = work / "voice.wav"
        text = work / "dialogue.txt"
        output = work / "alignment.json"
        _run(
            [ffmpeg, "-hide_banner", "-loglevel", "error", "-nostdin", "-y", "-i", str(source),
             "-vn", "-ac", "1", "-ar", "16000", "-c:a", "pcm_s16le", str(audio)],
            timeout=600,
            label="Voice audio conversion",
        )
        text.write_text(job.dialogue_text.strip(), encoding="utf-8")
        command = _alignment_command(mfa, audio, text, model_id, output)
        _run(command, timeout=3600, label="Montreal Forced Aligner")
        if not output.is_file():
            raise RuntimeError("MFA completed without producing its JSON alignment.")
        parsed = json.loads(output.read_text(encoding="utf-8"))
        phones = _extract_phones(parsed)
        if not phones:
            raise RuntimeError("MFA output contained no timed phoneme intervals; check the selected language models and dictionary.")
        return phones, "Montreal Forced Aligner", model_id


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
            if job is None:
                return True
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
