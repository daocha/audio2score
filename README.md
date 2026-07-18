# Audio2Score

Audio2Score is a small web application that converts piano MP3 recordings into downloadable score files. The MP3 does not need to come from a MIDI source; it can be normal recorded audio from YouTube, a music player, a phone recording, or another audio source. The app uses a Python FastAPI backend, a plain JavaScript upload page, Spotify's `basic-pitch` model for polyphonic audio-to-MIDI transcription, and local renderers for staff notation and numbered notation.

The generated scores are intended to be readable practice material. Audio-to-score transcription is still an imperfect ML task, especially for dense piano passages, heavy reverb, noisy recordings, or rubato performances. For best results, upload a clean solo piano recording.

## Features

- Upload a real piano audio MP3 file from an HTML page.
- Drag or choose an MP3 file to upload it, then press `Convert` after selecting notation and pitch options.
- Preprocess compressed MP3 audio into normalized mono WAV before transcription.
- Choose between Basic Pitch and an optional high-resolution piano transcription backend.
- Generate PDF downloads.
- Choose staff notation, numbered notation, or both.
- Choose original-key numbered notation or fixed-C numbered notation for electric-piano transpose playing.
- Add explicit leading `0` beats when the performance starts after opening rests.
- Override the notation BPM when the transcribed MIDI tempo does not match the intended score grid.
- Display detected key, estimated tempo, and the keyboard transpose setting.
- Keep transcription, MIDI processing, and rendering code in separate reusable modules.

## Requirements

- Python 3.9 or newer. Python 3.9 to 3.11 is recommended for the current ML dependency stack.
- Node.js 18 or newer, used only for convenient `npm` scripts.
- FFmpeg available on your system path. The audio stack used by `basic-pitch` needs it for common MP3 decoding workflows.
- MuseScore Studio 4 is recommended for professional staff-notation engraving. If MuseScore is not installed, the app falls back to its built-in renderer.

Install FFmpeg on macOS with:

```bash
brew install ffmpeg
```

Install MuseScore Studio on macOS with:

```bash
brew install --cask musescore
```

## Installation

Create and activate a virtual environment:

```bash
python -m venv .venv
source .venv/bin/activate
```

Install Python dependencies:

```bash
pip install -r requirements.txt
```

Install the optional piano-specific transcription backend if you want to use `High-resolution piano` in the UI:

```bash
pip install -r requirements-piano.txt
```

The repository also includes `requirement.txt`, which forwards to `requirements.txt` for compatibility with singular-file workflows:

```bash
pip install -r requirement.txt
```

Install Node metadata dependencies if your workflow expects `npm install`. There are currently no frontend packages:

```bash
npm install
```

## Run

Start the development server:

```bash
npm run dev
```

Or run FastAPI directly:

```bash
python -m uvicorn app.main:app --reload --host 127.0.0.1 --port 8000
```

Open:

```text
http://127.0.0.1:8000
```

## Usage

1. Choose a solo piano MP3 file.
2. Select `Staff`, `Numbered`, or `Both`.
3. Select `Original key` or `Fixed C notation`.
4. Select a transcription backend. `Basic Pitch` is lighter; `High-resolution piano` is piano-specific and requires the optional dependency.
5. Set `Leading 0 beats` if the original score starts with silent beats before the first note.
6. Set `Override BPM` only when the score grid is clearly too fast or too slow.
7. Drag or choose a file. The app uploads it and stores a temporary job ID.
8. Click `Convert`.
9. Change notation or pitch options and click `Convert` again to reuse the already uploaded MP3.
10. Download the generated PDF files.

## Temporary Files

Uploaded MP3 files are stored under:

```text
app/uploads/{job_id}/
```

Generated PDFs, prepared WAV files, and intermediate MIDI files are stored under:

```text
app/outputs/{job_id}/
```

These directories are ignored by Git. The current version keeps files so downloads remain available after conversion. Add a scheduled cleanup job or delete old job folders manually if disk usage matters.

For fixed-C numbered notation, note numbers are written against `1=C` without transposing the detected MIDI pitches. This is useful when you want to read C-position numbered notation and use an electric piano's transpose function separately.

## Project Structure

```text
app/
  main.py                    FastAPI routes and job orchestration
  models.py                  Shared score and option models
  services/
    transcription.py         MP3-to-MIDI transcription wrapper
    midi_processing.py       MIDI loading, key detection, and transposition
    engraving.py             Optional MusicXML -> MuseScore staff engraving
    renderers.py             PDF fallback and numbered-notation rendering
  static/
    index.html               Upload UI
    app.js                   Browser interaction and API calls
    styles.css               Page styling
requirements.txt            Python dependencies
requirement.txt              Compatibility alias
package.json                 Convenience scripts
```

## Notes on Accuracy

The default transcription pipeline uses `basic-pitch` because piano recordings are polyphonic and hand-written spectral analysis is not reliable enough for playable notation. Uploaded MP3 files are decoded, converted to mono WAV, trimmed, and normalized before inference, which helps with YouTube/player recordings and other compressed audio sources.

The optional `High-resolution piano` backend uses `piano-transcription-inference`, which is specialized for piano onset, offset, velocity, and pedal transcription. It is a heavier dependency, so it is installed through `requirements-piano.txt` instead of the default requirements file.

For staff notation, the app first tries to convert MIDI to MusicXML and render it with MuseScore Studio's command-line exporter. This produces better engraving than the built-in drawing code. If MuseScore is not available, the app falls back to the local renderer.

The numbered-notation renderer is still local code. It now renders octave marks as dots above or below numbers instead of punctuation, draws basic rhythm underlines, and lays out right-hand and left-hand systems. A future upgrade can replace this local numbered renderer with a Jianpu-ly plus LilyPond pipeline.

For best recognition accuracy, use solo piano audio with limited background noise, vocals, drums, or reverb. If the source has multiple instruments, the model may still detect pitched notes, but the output will not be a clean piano arrangement without an additional source-separation stage.
