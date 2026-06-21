from __future__ import annotations

import shutil
import subprocess
from pathlib import Path


MUSESCORE_CANDIDATES = [
    "musescore",
    "mscore",
    "mscore4",
    "MuseScore",
    "/Applications/MuseScore 4.app/Contents/MacOS/mscore",
    "/Applications/MuseScore 4.app/Contents/MacOS/MuseScore",
]


def render_staff_with_musescore(midi_path: Path, output_dir: Path, base_name: str) -> list[Path]:
    """Render staff notation through MusicXML and MuseScore when the CLI is available."""
    executable = _find_musescore()
    if executable is None:
        return []

    musicxml_path = output_dir / f"{base_name}-staff.musicxml"
    pdf_path = output_dir / f"{base_name}-staff.pdf"

    try:
        _midi_to_musicxml(midi_path, musicxml_path)
        _run_musescore(executable, musicxml_path, pdf_path)
    except Exception:
        return []

    return [pdf_path] if pdf_path.exists() else []


def _midi_to_musicxml(midi_path: Path, musicxml_path: Path) -> None:
    from music21 import converter

    score = converter.parse(str(midi_path))
    score.write("musicxml", fp=str(musicxml_path))


def _find_musescore() -> str | None:
    for candidate in MUSESCORE_CANDIDATES:
        if candidate.startswith("/"):
            if Path(candidate).exists():
                return candidate
            continue
        resolved = shutil.which(candidate)
        if resolved:
            return resolved
    return None


def _run_musescore(executable: str, input_path: Path, output_path: Path) -> None:
    subprocess.run(
        [executable, "-o", str(output_path), str(input_path)],
        check=True,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        text=True,
    )

