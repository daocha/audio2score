from __future__ import annotations

import re
import shutil
import uuid
import logging
from pathlib import Path
from typing import Optional

from fastapi import Cookie, FastAPI, File, Form, HTTPException, Response, UploadFile
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles

from app.models import KeyMode, NotationType, TranscriptionBackend
from app.services.midi_processing import midi_to_score_data
from app.services.renderers import render_score_files
from app.services.transcription import TranscriptionError, transcribe_mp3_to_midi


BASE_DIR = Path(__file__).resolve().parent
PROJECT_ROOT = BASE_DIR.parent
STATIC_DIR = BASE_DIR / "static"
UPLOAD_DIR = BASE_DIR / "uploads"
OUTPUT_DIR = BASE_DIR / "outputs"

app = FastAPI(title="Audio2Score", version="0.1.0")
app.mount("/static", StaticFiles(directory=STATIC_DIR), name="static")
logger = logging.getLogger(__name__)


@app.get("/")
def index() -> FileResponse:
    return FileResponse(STATIC_DIR / "index.html")


@app.post("/api/convert")
async def convert_audio(
    file: Optional[UploadFile] = File(None),
    job_id: Optional[str] = Form(None),
    notation: NotationType = Form(NotationType.STAFF),
    key_mode: KeyMode = Form(KeyMode.ORIGINAL),
    transcription_backend: TranscriptionBackend = Form(TranscriptionBackend.BASIC_PITCH),
    source_key_override: Optional[str] = Form(None),
    leading_rest_beats: int = Form(0),
    tempo_override_bpm: Optional[float] = Form(None),
    audio2score_job_id: Optional[str] = Cookie(None),
) -> dict[str, object]:
    """Convert an already uploaded or newly posted MP3 into score files."""
    job_id = job_id or audio2score_job_id
    if job_id:
        input_path = _input_path_for_job(job_id)
        safe_name = input_path.stem
    elif file:
        upload = _store_upload(file)
        job_id = upload["job_id"]
        input_path = upload["input_path"]
        safe_name = upload["safe_name"]
    else:
        input_path = _latest_uploaded_input_path()
        job_id = input_path.parent.name
        safe_name = input_path.stem

    job_output_dir = OUTPUT_DIR / job_id
    job_output_dir.mkdir(parents=True, exist_ok=True)

    try:
        midi_path = transcribe_mp3_to_midi(input_path, job_output_dir, backend=transcription_backend)
        score = midi_to_score_data(
            midi_path,
            key_mode,
            source_key_override=source_key_override,
            leading_rest_beats=leading_rest_beats,
            tempo_override_bpm=tempo_override_bpm,
        )
        files = render_score_files(score, job_output_dir, notation.value, safe_name, midi_path=midi_path)
    except TranscriptionError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    except Exception as exc:
        logger.exception("Score generation failed")
        raise HTTPException(status_code=500, detail=f"Score generation failed: {exc}") from exc

    downloads = [
        {
            "filename": path.name,
            "url": f"/api/download/{job_id}/{path.name}",
        }
        for path in files
    ]
    return {
        "job_id": job_id,
        "detected_key": score.source_key,
        "tempo": round(score.tempo),
        "transpose_semitones": score.transpose_semitones,
        "keyboard_transpose_semitones": -score.transpose_semitones,
        "leading_rest_beats": score.leading_rest_beats,
        "transcription_backend": transcription_backend.value,
        "downloads": downloads,
    }


@app.post("/api/upload")
async def upload_audio(response: Response, file: UploadFile = File(...)) -> dict[str, str]:
    """Store an MP3 file for later conversion with selectable parameters."""
    upload = _store_upload(file)
    response.set_cookie(
        key="audio2score_job_id",
        value=upload["job_id"],
        httponly=False,
        samesite="lax",
    )
    return {
        "job_id": upload["job_id"],
        "filename": upload["input_path"].name,
    }


@app.get("/api/download/{job_id}/{filename}")
def download_file(job_id: str, filename: str) -> FileResponse:
    """Return a generated file from a conversion job."""
    if not re.fullmatch(r"[a-f0-9]{32}", job_id):
        raise HTTPException(status_code=404, detail="File not found.")
    if "/" in filename or "\\" in filename:
        raise HTTPException(status_code=404, detail="File not found.")

    path = OUTPUT_DIR / job_id / filename
    if not path.exists() or not path.is_file():
        raise HTTPException(status_code=404, detail="File not found.")
    return FileResponse(path, filename=filename)


def _safe_stem(filename: str) -> str:
    stem = Path(filename).stem
    cleaned = re.sub(r"[^A-Za-z0-9._-]+", "-", stem).strip("-._")
    return cleaned[:80] or "piano-score"


def _store_upload(file: UploadFile) -> dict[str, object]:
    if not file.filename or not file.filename.lower().endswith(".mp3"):
        raise HTTPException(status_code=400, detail="Please upload an MP3 file.")

    job_id = uuid.uuid4().hex
    job_upload_dir = UPLOAD_DIR / job_id
    job_output_dir = OUTPUT_DIR / job_id
    job_upload_dir.mkdir(parents=True, exist_ok=True)
    job_output_dir.mkdir(parents=True, exist_ok=True)
    safe_name = _safe_stem(file.filename)
    input_path = job_upload_dir / f"{safe_name}.mp3"
    with input_path.open("wb") as output:
        shutil.copyfileobj(file.file, output)
    return {"job_id": job_id, "input_path": input_path, "safe_name": safe_name}


def _input_path_for_job(job_id: str) -> Path:
    if not re.fullmatch(r"[a-f0-9]{32}", job_id):
        raise HTTPException(status_code=404, detail="Uploaded file not found.")
    job_upload_dir = UPLOAD_DIR / job_id
    candidates = sorted(job_upload_dir.glob("*.mp3"))
    if not candidates:
        raise HTTPException(status_code=404, detail="Uploaded file not found.")
    return candidates[0]


def _latest_uploaded_input_path() -> Path:
    candidates = []
    for path in UPLOAD_DIR.glob("*/*.mp3"):
        if re.fullmatch(r"[a-f0-9]{32}", path.parent.name):
            candidates.append(path)
    if not candidates:
        raise HTTPException(status_code=400, detail="Upload an MP3 before converting.")
    return max(candidates, key=lambda path: path.stat().st_mtime)
