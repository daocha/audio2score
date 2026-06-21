from __future__ import annotations

from pathlib import Path


class TranscriptionError(RuntimeError):
    pass


def transcribe_mp3_to_midi(input_path: Path, output_dir: Path) -> Path:
    """Preprocess real-world MP3 audio, run transcription, and return the MIDI path."""
    output_dir.mkdir(parents=True, exist_ok=True)
    cached_midi = _find_midi(output_dir)
    if cached_midi:
        return cached_midi

    prepared_audio = _prepare_audio_for_transcription(input_path, output_dir)

    try:
        from basic_pitch import ICASSP_2022_MODEL_PATH
        from basic_pitch.inference import predict_and_save
    except Exception as exc:  # pragma: no cover - depends on optional ML stack import.
        raise TranscriptionError(
            "basic-pitch is not installed correctly. Install dependencies with "
            "`pip install -r requirements.txt`."
        ) from exc

    try:
        predict_and_save(
            [str(prepared_audio)],
            str(output_dir),
            save_midi=True,
            sonify_midi=False,
            save_model_outputs=False,
            save_notes=False,
            model_or_model_path=ICASSP_2022_MODEL_PATH,
            onset_threshold=0.55,
            frame_threshold=0.35,
            minimum_note_length=120.0,
        )
    except Exception as exc:  # pragma: no cover - model/runtime errors are environment-specific.
        raise TranscriptionError(f"Audio transcription failed: {exc}") from exc

    midi_path = _find_midi(output_dir)
    if not midi_path:
        raise TranscriptionError("Transcription completed but no MIDI file was produced.")
    return midi_path


def _prepare_audio_for_transcription(input_path: Path, output_dir: Path) -> Path:
    """Decode compressed audio into normalized mono WAV for more stable ML inference."""
    try:
        import librosa
        import numpy as np
        import soundfile as sf
    except Exception as exc:  # pragma: no cover - depends on optional audio stack import.
        raise TranscriptionError(
            "Audio preprocessing dependencies are missing. Install with "
            "`pip install -r requirements.txt`."
        ) from exc

    try:
        audio, sample_rate = librosa.load(str(input_path), sr=22050, mono=True)
    except Exception as exc:
        raise TranscriptionError(
            "Could not decode the MP3 file. Make sure FFmpeg is installed and the file is valid audio."
        ) from exc

    if audio.size == 0:
        raise TranscriptionError("The uploaded MP3 did not contain decodable audio.")

    audio, _ = librosa.effects.trim(audio, top_db=35)
    peak = float(np.max(np.abs(audio))) if audio.size else 0.0
    if peak > 0:
        audio = 0.95 * audio / peak

    prepared_path = output_dir / f"{input_path.stem}-prepared.wav"
    sf.write(str(prepared_path), audio, sample_rate)
    return prepared_path


def _find_midi(output_dir: Path) -> Path | None:
    midi_candidates = sorted(output_dir.glob("*.mid")) + sorted(output_dir.glob("*.midi"))
    return midi_candidates[0] if midi_candidates else None
