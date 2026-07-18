from __future__ import annotations

from collections import Counter
from pathlib import Path

import pretty_midi

from app.models import KeyMode, NoteEvent, ScoreData


PITCH_CLASS_NAMES = ["C", "C#", "D", "Eb", "E", "F", "F#", "G", "Ab", "A", "Bb", "B"]
MAJOR_PROFILE = [6.35, 2.23, 3.48, 2.33, 4.38, 4.09, 2.52, 5.19, 2.39, 3.66, 2.29, 2.88]
MINOR_PROFILE = [6.33, 2.68, 3.52, 5.38, 2.60, 3.53, 2.54, 4.75, 3.98, 2.69, 3.34, 3.17]


def midi_to_score_data(
    midi_path: Path,
    key_mode: KeyMode,
    source_key_override: str | None = None,
    leading_rest_beats: int = 0,
    tempo_override_bpm: float | None = None,
) -> ScoreData:
    """Load MIDI notes, estimate key, optionally transpose into a C-based score."""
    midi = pretty_midi.PrettyMIDI(str(midi_path))
    tempo = _sanitize_tempo(tempo_override_bpm) if tempo_override_bpm else _estimate_tempo(midi)
    notes = _clean_notes(_assign_hands(_collect_piano_notes(midi), tempo), tempo)
    leading_rest_beats = max(0, min(32, int(leading_rest_beats)))
    if source_key_override and source_key_override in PITCH_CLASS_NAMES:
        source_key, tonic_pc, scale_mode = f"{source_key_override} major", PITCH_CLASS_NAMES.index(source_key_override), "major"
    else:
        source_key, tonic_pc, scale_mode = _estimate_key(notes)
    transpose = 0
    if transpose:
        notes = [_transpose_note(note, transpose) for note in notes]
    if leading_rest_beats:
        beat_seconds = 60.0 / max(40.0, min(220.0, tempo))
        notes = [_shift_note(note, leading_rest_beats * beat_seconds) for note in notes]
    notation_tonic_pc = 0 if key_mode == KeyMode.C_BASED else tonic_pc
    return ScoreData(
        notes=notes,
        tempo=tempo,
        source_key=source_key,
        transpose_semitones=transpose,
        notation_tonic_pc=notation_tonic_pc,
        leading_rest_beats=leading_rest_beats,
    )


def _collect_piano_notes(midi: pretty_midi.PrettyMIDI) -> list[NoteEvent]:
    notes: list[NoteEvent] = []
    for instrument in midi.instruments:
        if instrument.is_drum:
            continue
        for note in instrument.notes:
            pitch = min(108, max(21, int(note.pitch)))
            notes.append(
                NoteEvent(
                    pitch=pitch,
                    start=float(note.start),
                    end=float(note.end),
                    velocity=int(note.velocity),
                    hand="left" if pitch < 60 else "right",
                )
            )
    return sorted(notes, key=lambda item: (item.start, item.pitch))


def _estimate_tempo(midi: pretty_midi.PrettyMIDI) -> float:
    _, tempi = midi.get_tempo_changes()
    valid_tempi = [float(tempo) for tempo in tempi if 40.0 <= float(tempo) <= 220.0]
    if not valid_tempi:
        return 120.0
    return valid_tempi[0]


def _sanitize_tempo(tempo: float) -> float:
    return max(40.0, min(220.0, float(tempo)))


def _clean_notes(notes: list[NoteEvent], tempo: float) -> list[NoteEvent]:
    """Quantize and thin raw transcription notes into a more readable piano score."""
    if not notes:
        return []

    beat_seconds = 60.0 / max(40.0, min(220.0, tempo))
    grid = beat_seconds / 4.0
    minimum_duration = max(0.09, beat_seconds / 6.0)

    quantized = []
    for note in notes:
        if note.duration < minimum_duration:
            continue
        start = round(note.start / grid) * grid
        end = max(start + grid, round(note.end / grid) * grid)
        quantized.append(
            NoteEvent(
                pitch=note.pitch,
                start=start,
                end=end,
                velocity=note.velocity,
                hand=note.hand,
            )
        )

    deduplicated = _remove_octave_doubles(sorted(quantized, key=lambda item: item.start), grid)
    merged = _merge_repeated_notes(sorted(deduplicated, key=lambda item: (item.pitch, item.start)), grid)
    return _limit_chord_density(sorted(merged, key=lambda item: (item.start, item.pitch)), grid)


def _remove_octave_doubles(notes: list[NoteEvent], grid: float) -> list[NoteEvent]:
    """Drop spurious octave copies that basic-pitch adds for strong harmonic overtones.

    A single loud piano note's overtone energy often crosses the model's detection
    threshold at +12/+24 semitones with an almost identical onset, which then shows up
    as an extra simultaneous note the pianist never actually played. Keep only the
    louder/longer note of each such near-simultaneous octave pair.

    Only pairs within the *same* hand are considered: a left-hand note doubling the
    right-hand melody an octave (or two) down at the same instant is completely normal
    piano voicing, not an artifact, and must never be dropped just because it lines up
    with the other hand's note.
    """
    keep = [True] * len(notes)
    for i, note in enumerate(notes):
        if not keep[i]:
            continue
        for j in range(i + 1, len(notes)):
            other = notes[j]
            if other.start - note.start > grid * 0.5:
                break
            if not keep[j] or other.pitch == note.pitch:
                continue
            if other.hand != note.hand:
                continue
            if other.pitch % 12 != note.pitch % 12:
                continue
            if abs(other.pitch - note.pitch) not in (12, 24):
                continue
            if (other.velocity, other.duration) <= (note.velocity, note.duration):
                keep[j] = False
            else:
                keep[i] = False
                break
    return [note for note, kept in zip(notes, keep) if kept]


def _assign_hands(notes: list[NoteEvent], tempo: float) -> list[NoteEvent]:
    """Split notes into left/right hands by local pitch gaps instead of one fixed cutoff."""
    if not notes:
        return []

    beat_seconds = 60.0 / max(40.0, min(220.0, tempo))
    grid = beat_seconds / 4.0
    grouped: dict[int, list[NoteEvent]] = {}
    for note in notes:
        slot = int(round(note.start / grid))
        grouped.setdefault(slot, []).append(note)

    assigned: list[NoteEvent] = []
    last_split = 60.0
    for slot in sorted(grouped):
        slot_notes = sorted(grouped[slot], key=lambda note: note.pitch)
        split = _hand_split_for_slot(slot_notes, last_split)
        if split is not None:
            last_split = split
        multi_note_slot = len(slot_notes) > 1
        for note in slot_notes:
            if note.pitch <= 55:
                hand = "left"
            elif note.pitch >= 76:
                hand = "right"
            elif multi_note_slot:
                hand = "left" if note.pitch <= last_split else "right"
            else:
                hand = "left" if note.pitch <= last_split else "right"
            assigned.append(
                NoteEvent(
                    pitch=note.pitch,
                    start=note.start,
                    end=note.end,
                    velocity=note.velocity,
                    hand=hand,
                )
            )
    return sorted(assigned, key=lambda item: (item.start, item.pitch))


def _hand_split_for_slot(notes: list[NoteEvent], fallback_split: float) -> float | None:
    if len(notes) < 2:
        pitch = notes[0].pitch
        if pitch <= 55:
            return 58.0
        if pitch >= 67:
            return 62.0
        return fallback_split

    if len(notes) >= 3 and notes[-1].pitch - notes[-2].pitch >= 3:
        return (notes[-2].pitch + notes[-1].pitch) / 2.0

    gaps = [(notes[index + 1].pitch - notes[index].pitch, index) for index in range(len(notes) - 1)]
    largest_gap, gap_index = max(gaps, key=lambda item: item[0])
    if largest_gap >= 5:
        return (notes[gap_index].pitch + notes[gap_index + 1].pitch) / 2.0

    low = notes[0].pitch
    high = notes[-1].pitch
    if high <= 62:
        return 64.0
    if low >= 58:
        return 56.0
    return fallback_split


def _merge_repeated_notes(notes: list[NoteEvent], grid: float) -> list[NoteEvent]:
    merged: list[NoteEvent] = []
    for note in notes:
        if (
            merged
            and merged[-1].pitch == note.pitch
            and merged[-1].hand == note.hand
            and note.start - merged[-1].end <= grid * 0.5
        ):
            previous = merged[-1]
            merged[-1] = NoteEvent(
                pitch=previous.pitch,
                start=previous.start,
                end=max(previous.end, note.end),
                velocity=max(previous.velocity, note.velocity),
                hand=previous.hand,
            )
        else:
            merged.append(note)
    return merged


def _limit_chord_density(notes: list[NoteEvent], grid: float) -> list[NoteEvent]:
    grouped: dict[tuple[int, str], list[NoteEvent]] = {}
    for note in notes:
        slot = int(round(note.start / grid))
        grouped.setdefault((slot, note.hand), []).append(note)

    readable: list[NoteEvent] = []
    for (_, hand), chord_notes in grouped.items():
        if hand == "right":
            selected = sorted(chord_notes, key=lambda item: (item.pitch, item.velocity), reverse=True)[:4]
        else:
            selected = sorted(chord_notes, key=lambda item: (item.pitch, -item.velocity))[:4]
        readable.extend(sorted(selected, key=lambda item: item.pitch))
    return sorted(readable, key=lambda item: (item.start, item.pitch))


def _estimate_key(notes: list[NoteEvent]) -> tuple[str, int, str]:
    """Estimate the most likely tonal center with a duration-weighted key profile."""
    if not notes:
        return "C major", 0, "major"

    histogram = [0.0] * 12
    for note in notes:
        histogram[note.pitch % 12] += note.duration

    scored_keys: list[tuple[float, int, str]] = []
    for tonic in range(12):
        for mode, profile in (("major", MAJOR_PROFILE), ("minor", MINOR_PROFILE)):
            rotated = profile[-tonic:] + profile[:-tonic]
            score = sum(a * b for a, b in zip(histogram, rotated))
            score += _cadence_score(notes, tonic, mode)
            if mode == "major":
                score *= 1.03
            scored_keys.append((score, tonic, mode))

    scored_keys.sort(reverse=True)
    _, tonic, mode = _prefer_relative_major_when_ambiguous(scored_keys)
    return f"{PITCH_CLASS_NAMES[tonic]} {mode}", tonic, mode


def _cadence_score(notes: list[NoteEvent], tonic: int, mode: str) -> float:
    end_time = max(note.end for note in notes)
    final_window_start = max(0.0, end_time - 3.0)
    final_notes = [note for note in notes if note.start >= final_window_start]
    if not final_notes:
        return 0.0

    dominant = (tonic + 7) % 12
    mediant = (tonic + (4 if mode == "major" else 3)) % 12
    score = 0.0
    for note in final_notes:
        weight = note.duration * (1.3 if note.hand == "left" else 1.0)
        pitch_class = note.pitch % 12
        if pitch_class == tonic:
            score += weight * 8.0
        elif pitch_class == dominant:
            score += weight * 2.5
        elif pitch_class == mediant:
            score += weight * 1.5
    return score


def _prefer_relative_major_when_ambiguous(scored_keys: list[tuple[float, int, str]]) -> tuple[float, int, str]:
    best_score, tonic, mode = scored_keys[0]
    if mode != "minor":
        return scored_keys[0]

    relative_major_tonic = (tonic + 3) % 12
    relative_major = next(
        item for item in scored_keys if item[1] == relative_major_tonic and item[2] == "major"
    )
    if relative_major[0] >= best_score * 0.92:
        return relative_major
    return scored_keys[0]


def _transpose_to_c(tonic_pc: int, scale_mode: str) -> int:
    target = 0
    interval = target - tonic_pc
    while interval > 6:
        interval -= 12
    while interval < -6:
        interval += 12
    return interval


def _transpose_note(note: NoteEvent, semitones: int) -> NoteEvent:
    pitch = min(108, max(21, note.pitch + semitones))
    return NoteEvent(
        pitch=pitch,
        start=note.start,
        end=note.end,
        velocity=note.velocity,
        hand="left" if pitch < 60 else "right",
    )


def _shift_note(note: NoteEvent, offset_seconds: float) -> NoteEvent:
    return NoteEvent(
        pitch=note.pitch,
        start=note.start + offset_seconds,
        end=note.end + offset_seconds,
        velocity=note.velocity,
        hand=note.hand,
    )


def summarize_pitch_classes(notes: list[NoteEvent]) -> dict[str, int]:
    """Return a compact pitch-class count used by tests or diagnostics."""
    counts = Counter(PITCH_CLASS_NAMES[note.pitch % 12] for note in notes)
    return dict(sorted(counts.items()))
