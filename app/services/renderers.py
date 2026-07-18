from __future__ import annotations

import math
from pathlib import Path

from PIL import Image, ImageDraw, ImageFont
from reportlab.lib import colors
from reportlab.lib.pagesizes import A4, landscape
from reportlab.pdfgen import canvas

from app.models import NoteEvent, ScoreData
from app.services.engraving import render_staff_with_musescore


NOTE_NAMES = ["C", "C#", "D", "Eb", "E", "F", "F#", "G", "Ab", "A", "Bb", "B"]
SLOTS_PER_BAR = 16
SLOTS_PER_BEAT = 4
# Sixteenth-note counts for durations a jianpu reader actually recognizes: 16th, 8th,
# dotted-8th, quarter, dotted-quarter, half, dotted-half, whole. Anything else (5, 7, 9...)
# renders as an off-grid rhythm that looks unplayable, so raw durations snap to this set.
STANDARD_NOTE_LENGTHS = (1, 2, 3, 4, 6, 8, 12, 16)
DIATONIC_IN_C = {
    0: "1",
    2: "2",
    4: "3",
    5: "4",
    7: "5",
    9: "6",
    11: "7",
}


def render_score_files(
    score: ScoreData, output_dir: Path, notation: str, base_name: str, midi_path: Path | None = None
) -> list[Path]:
    """Render the requested notation variants and return all downloadable files."""
    output_dir.mkdir(parents=True, exist_ok=True)
    files: list[Path] = []
    variants = ["staff", "jianpu"] if notation == "both" else [notation]
    for variant in variants:
        pdf_path = output_dir / f"{base_name}-{variant}.pdf"
        if variant == "staff":
            engraved = render_staff_with_musescore(midi_path, output_dir, base_name) if midi_path else []
            if engraved:
                files.extend(engraved)
                continue
            _render_staff_pdf(score, pdf_path)
            files.append(pdf_path)
            continue

        _render_jianpu_pdf(score, pdf_path)
        files.append(pdf_path)
    return files


def pitch_name(pitch: int) -> str:
    return f"{NOTE_NAMES[pitch % 12]}{pitch // 12 - 1}"


def jianpu_symbol(pitch: int, tonic_pc: int = 0) -> str:
    relative_pc = (pitch - tonic_pc) % 12
    degree = DIATONIC_IN_C.get(relative_pc)
    if degree is None:
        lower = DIATONIC_IN_C.get((relative_pc - 1) % 12)
        upper = DIATONIC_IN_C.get((relative_pc + 1) % 12)
        degree = f"#{lower}" if lower else f"b{upper}"
    octave = pitch // 12 - 5
    if octave > 0:
        return f"{degree}{'.' * octave}"
    if octave < 0:
        return f"{',' * abs(octave)}{degree}"
    return degree


def _render_staff_pdf(score: ScoreData, path: Path) -> None:
    page_width, page_height = A4
    doc = canvas.Canvas(str(path), pagesize=A4)
    seconds_per_bar = _seconds_per_bar(score.tempo)
    systems_per_page = 4
    bars_per_system = 2
    total_systems = max(1, math.ceil(score.duration / (seconds_per_bar * bars_per_system)))
    for page_start_system in range(0, total_systems, systems_per_page):
        _draw_staff_page_reportlab(doc, score, page_width, page_height, page_start_system)
        if page_start_system + systems_per_page < total_systems:
            doc.showPage()
    doc.save()


def _render_jianpu_pdf(score: ScoreData, path: Path) -> None:
    page_width, page_height = A4
    doc = canvas.Canvas(str(path), pagesize=A4)
    _draw_jianpu_title_reportlab(doc, score, page_width, page_height)
    y = page_height - 115
    systems = _jianpu_systems(score)
    for system in systems:
        if y < 150:
            doc.showPage()
            _draw_jianpu_title_reportlab(doc, score, page_width, page_height)
            y = page_height - 115
        _draw_jianpu_system_reportlab(doc, system, 40, y, page_width - 80)
        y -= 120
    doc.save()


def _render_staff_png(score: ScoreData, path: Path) -> None:
    width, height = 1600, 1100
    image = Image.new("RGB", (width, height), "white")
    draw = ImageDraw.Draw(image)
    font = _font(18)
    small = _font(13)
    _draw_title_pillow(draw, score, "Grand staff", width, font)
    _draw_staff_page_pillow(draw, score, width, height, font, small)
    image.save(path)


def _render_jianpu_png(score: ScoreData, path: Path) -> None:
    systems = _jianpu_systems(score)
    width, height = 1600, max(1100, 180 + len(systems) * 190)
    image = Image.new("RGB", (width, height), "white")
    draw = ImageDraw.Draw(image)
    font = _font(18)
    _draw_jianpu_title_pillow(draw, score, width, font)
    y = 145
    for system in systems:
        _draw_jianpu_system_pillow(draw, system, 55, y, width - 110, font)
        y += 190
    image.save(path)


def _draw_staff_page_reportlab(
    doc: canvas.Canvas, score: ScoreData, width: float, height: float, start_system: int
) -> None:
    _draw_title_reportlab(doc, score, "Grand staff", width, height)
    margin_x = 48
    top_y = height - 125
    system_height = 155
    seconds_per_bar = _seconds_per_bar(score.tempo)
    bars_per_system = 2
    total_systems = max(1, math.ceil(score.duration / (seconds_per_bar * bars_per_system)))
    for page_system, system in enumerate(range(start_system, min(total_systems, start_system + 4))):
        start = system * bars_per_system * seconds_per_bar
        end = start + bars_per_system * seconds_per_bar
        y = top_y - page_system * system_height
        _draw_grand_staff_reportlab(doc, margin_x, y, width - margin_x * 2)
        _draw_bar_lines_reportlab(doc, margin_x, y, width - margin_x * 2, bars_per_system)
        for note in _notes_in_range(score.notes, start, end):
            x = margin_x + ((note.start - start) / (end - start)) * (width - margin_x * 2)
            note_y = _staff_y_reportlab(note.pitch, y, note.hand)
            doc.setFillColor(colors.black)
            doc.ellipse(x - 4, note_y - 3, x + 8, note_y + 5, fill=1)


def _draw_grand_staff_reportlab(doc: canvas.Canvas, x: float, y: float, width: float) -> None:
    for offset in (0, -62):
        for line in range(5):
            line_y = y + offset - line * 8
            doc.line(x, line_y, x + width, line_y)
    doc.setFont("Helvetica-Bold", 16)
    doc.drawString(x - 24, y - 19, "R")
    doc.drawString(x - 24, y - 81, "L")


def _draw_bar_lines_reportlab(doc: canvas.Canvas, x: float, y: float, width: float, bars: int) -> None:
    for bar in range(bars + 1):
        bar_x = x + width * bar / bars
        doc.line(bar_x, y + 4, bar_x, y - 98)


def _draw_staff_page_pillow(
    draw: ImageDraw.ImageDraw,
    score: ScoreData,
    width: int,
    height: int,
    font: ImageFont.ImageFont,
    small: ImageFont.ImageFont,
) -> None:
    margin_x = 70
    top_y = 180
    system_height = 200
    seconds_per_bar = _seconds_per_bar(score.tempo)
    bars_per_system = 4
    systems = max(1, math.ceil(score.duration / (seconds_per_bar * bars_per_system)))
    for system in range(min(systems, 4)):
        start = system * bars_per_system * seconds_per_bar
        end = start + bars_per_system * seconds_per_bar
        y = top_y + system * system_height
        _draw_grand_staff_pillow(draw, margin_x, y, width - margin_x * 2, font)
        for bar in range(bars_per_system + 1):
            x = margin_x + (width - margin_x * 2) * bar / bars_per_system
            draw.line((x, y - 8, x, y + 126), fill=(0, 0, 0), width=1)
        for note in _notes_in_range(score.notes, start, end):
            x = margin_x + ((note.start - start) / (end - start)) * (width - margin_x * 2)
            note_y = _staff_y_pillow(note.pitch, y, note.hand)
            draw.ellipse((x - 6, note_y - 5, x + 11, note_y + 6), fill=(0, 0, 0))


def _draw_grand_staff_pillow(
    draw: ImageDraw.ImageDraw, x: int, y: int, width: int, font: ImageFont.ImageFont
) -> None:
    for offset in (0, 78):
        for line in range(5):
            line_y = y + offset + line * 11
            draw.line((x, line_y, x + width, line_y), fill=(0, 0, 0), width=2)
    draw.text((x - 40, y + 13), "R", fill=(0, 0, 0), font=font)
    draw.text((x - 40, y + 91), "L", fill=(0, 0, 0), font=font)


def _jianpu_lines(score: ScoreData) -> list[str]:
    lines: list[str] = []
    for bar_no, headers, right_slots, left_slots in _jianpu_bars(score):
        header = " ".join(f"{label:^9}" for label in headers)
        right = " ".join(f"{token:^9}" for token in right_slots)
        left = " ".join(f"{token:^9}" for token in left_slots)
        lines.append(f"| {bar_no:02d}      {header}")
        lines.append(f"|     RH  {right}")
        lines.append(f"|     LH  {left}")
        lines.append("")
    return lines or ["No notes were detected."]


def _jianpu_bars(score: ScoreData) -> list[tuple[int, list[str], list[str], list[str]]]:
    tonic_pc = _jianpu_tonic(score)
    seconds_per_bar = _seconds_per_bar(score.tempo)
    slot_seconds = seconds_per_bar / SLOTS_PER_BAR
    slot_labels = ["1", "1&", "2", "2&", "3", "3&", "4", "4&"]
    bars: list[tuple[int, list[str], list[str], list[str]]] = []
    total_bars = max(1, math.ceil(score.duration / seconds_per_bar))
    for bar in range(total_bars):
        start = bar * seconds_per_bar
        end = start + seconds_per_bar
        notes = _notes_in_range(score.notes, start, end)
        right_slots = _jianpu_slots(notes, start, slot_seconds, "right", tonic_pc)
        left_slots = _jianpu_slots(notes, start, slot_seconds, "left", tonic_pc)
        bars.append((bar + 1, slot_labels, right_slots, left_slots))
    return bars


def _jianpu_systems(score: ScoreData) -> list[list[tuple[int, list[list[str]], list[list[str]]]]]:
    tonic_pc = _jianpu_tonic(score)
    seconds_per_bar = _seconds_per_bar(score.tempo)
    slot_seconds = seconds_per_bar / SLOTS_PER_BAR
    systems: list[list[tuple[int, list[list[str]], list[list[str]]]]] = []
    current: list[tuple[int, list[list[str]], list[list[str]]]] = []
    current_density = 0
    total_bars = max(1, math.ceil(score.duration / seconds_per_bar))
    for bar in range(total_bars):
        start = bar * seconds_per_bar
        end = start + seconds_per_bar
        notes = _notes_in_range(score.notes, start, end)
        right_slots, left_slots = _jianpu_arranged_slots(notes, start, slot_seconds, tonic_pc)
        _apply_leading_rest_markers(right_slots, bar, score.leading_rest_beats)
        bar_item = (bar + 1, right_slots, left_slots)
        bar_density = _jianpu_bar_density(bar_item)
        should_wrap = current and (
            current_density + bar_density > 42 or len(current) >= 6
        )
        if should_wrap:
            systems.append(current)
            current = []
            current_density = 0
        current.append(bar_item)
        current_density += bar_density
    if current:
        systems.append(current)
    return systems


def _apply_leading_rest_markers(right_slots: list[list[str]], bar_index: int, leading_rest_beats: int) -> None:
    """Draw explicit opening rest beats that are not present as audio notes."""
    if leading_rest_beats <= 0:
        return
    first_beat = bar_index * 4
    for beat in range(4):
        absolute_beat = first_beat + beat
        if absolute_beat >= leading_rest_beats:
            break
        slot = beat * SLOTS_PER_BEAT
        if not right_slots[slot]:
            right_slots[slot].append("0|1")


def _jianpu_bar_density(bar: tuple[int, list[list[str]], list[list[str]]]) -> int:
    _, right_slots, left_slots = bar
    density = 0
    for slot in right_slots + left_slots:
        if not slot:
            continue
        density += 1 + max(0, len(slot) - 1)
    return density


def _jianpu_symbol_lists(
    notes: list[NoteEvent], bar_start: float, slot_seconds: float, hand: str, tonic_pc: int
) -> list[list[str]]:
    grouped: list[list[NoteEvent]] = [[] for _ in range(SLOTS_PER_BAR)]
    for note in notes:
        if note.hand != hand:
            continue
        slot = min(SLOTS_PER_BAR - 1, max(0, int((note.start - bar_start) / slot_seconds)))
        grouped[slot].append(note)

    values: list[list[str]] = []
    for slot_notes in grouped:
        if not slot_notes:
            values.append([])
            continue
        selected = _select_readable_chord(slot_notes, hand)
        values.append([
            _duration_symbol(jianpu_symbol(note.pitch, tonic_pc), note, slot_seconds, slot)
            for note in selected
        ])
    return values


def _jianpu_arranged_slots(
    notes: list[NoteEvent], bar_start: float, slot_seconds: float, tonic_pc: int
) -> tuple[list[list[str]], list[list[str]]]:
    grouped: list[list[NoteEvent]] = [[] for _ in range(SLOTS_PER_BAR)]
    for note in notes:
        slot = min(SLOTS_PER_BAR - 1, max(0, int((note.start - bar_start) / slot_seconds)))
        grouped[slot].append(note)

    has_right, has_left = _slot_hand_membership(grouped)
    right_next = _next_occupied_slot(has_right)
    left_next = _next_occupied_slot(has_left)

    right_slots: list[list[str]] = [[] for _ in range(SLOTS_PER_BAR)]
    left_slots: list[list[str]] = [[] for _ in range(SLOTS_PER_BAR)]
    for slot, slot_notes in enumerate(grouped):
        if not slot_notes:
            continue

        sorted_notes = sorted(slot_notes, key=lambda note: note.pitch)
        if len(sorted_notes) == 1:
            note = sorted_notes[0]
            if note.pitch >= 60:
                symbol = _duration_symbol(jianpu_symbol(note.pitch, tonic_pc), note, slot_seconds, right_next[slot] - slot)
                _place_symbol_with_hold(right_slots, symbol, slot)
            else:
                symbol = _duration_symbol(jianpu_symbol(note.pitch, tonic_pc), note, slot_seconds, left_next[slot] - slot)
                _place_symbol_with_hold(left_slots, symbol, slot)
            continue

        melody = _select_melody_note(sorted_notes)
        bass_candidates = [
            note
            for note in sorted_notes
            if note is not melody and not _is_upper_overtone_of(note, melody)
        ]
        bass_notes = []
        if bass_candidates:
            bass_notes.append(bass_candidates[0])
            if len(bass_candidates) > 1 and _should_keep_left_dyad(bass_candidates[0], bass_candidates[1]):
                bass_notes.append(bass_candidates[1])
        _place_symbol_with_hold(
            right_slots,
            _duration_symbol(jianpu_symbol(melody.pitch, tonic_pc), melody, slot_seconds, right_next[slot] - slot),
            slot,
        )
        for note in bass_notes:
            _place_symbol_with_hold(
                left_slots,
                _duration_symbol(jianpu_symbol(note.pitch, tonic_pc), note, slot_seconds, left_next[slot] - slot),
                slot,
            )
    return right_slots, left_slots


def _slot_hand_membership(grouped: list[list[NoteEvent]]) -> tuple[list[bool], list[bool]]:
    """Mirror `_jianpu_arranged_slots`'s melody/bass split to know which slots each hand uses.

    Needed up front so a note's hold can be capped at the next real note *in its own hand*,
    instead of at the end of the bar - otherwise its held dashes run into the slot where the
    next note starts, and that slot ends up rendering a stray dash stacked above the note.
    """
    has_right = [False] * len(grouped)
    has_left = [False] * len(grouped)
    for slot, slot_notes in enumerate(grouped):
        if not slot_notes:
            continue
        sorted_notes = sorted(slot_notes, key=lambda note: note.pitch)
        if len(sorted_notes) == 1:
            if sorted_notes[0].pitch >= 60:
                has_right[slot] = True
            else:
                has_left[slot] = True
            continue
        melody = _select_melody_note(sorted_notes)
        has_right[slot] = True
        if any(note is not melody and not _is_upper_overtone_of(note, melody) for note in sorted_notes):
            has_left[slot] = True
    return has_right, has_left


def _next_occupied_slot(occupied: list[bool]) -> list[int]:
    """For each slot, the index of the next later slot with a note, else `SLOTS_PER_BAR`."""
    result = [len(occupied)] * len(occupied)
    upcoming = len(occupied)
    for slot in range(len(occupied) - 1, -1, -1):
        result[slot] = upcoming
        if occupied[slot]:
            upcoming = slot
    return result


def _duration_symbol(symbol: str, note: NoteEvent, slot_seconds: float, max_slots: int) -> str:
    raw_slots = max(1, int(round(note.duration / slot_seconds)))
    max_slots = max(1, max_slots)
    duration_slots = _snap_to_standard_length(raw_slots, max_slots)
    return f"{symbol}|{duration_slots}"


def _snap_to_standard_length(raw_slots: int, max_slots: int) -> int:
    candidates = [length for length in STANDARD_NOTE_LENGTHS if length <= max_slots]
    if not candidates:
        return 1
    return min(candidates, key=lambda length: (abs(length - raw_slots), length))


def _place_symbol_with_hold(slots: list[list[str]], symbol: str, slot: int) -> None:
    slots[slot].append(symbol)
    _, duration_slots = _split_duration(symbol)
    for hold_slot in range(slot + 1, min(SLOTS_PER_BAR, slot + duration_slots)):
        if not slots[hold_slot]:
            slots[hold_slot].append("-")


def _bar_widths(
    system: list[tuple[int, list[list[str]], list[list[str]]]], total_width: float
) -> list[float]:
    """Give dense bars (fast runs) more horizontal room instead of splitting evenly.

    An equal split crams a bar full of sixteenth notes into the same width as a bar of
    rests, so its symbols overlap and the passage becomes unreadable. Weighting by note
    density keeps a floor for sparse bars while letting busy bars claim more space.
    """
    densities = [max(6, _jianpu_bar_density(bar)) for bar in system]
    total_density = sum(densities)
    return [total_width * density / total_density for density in densities]


def _draw_jianpu_system_reportlab(
    doc: canvas.Canvas,
    system: list[tuple[int, list[list[str]], list[list[str]]]],
    x: float,
    y: float,
    width: float,
) -> None:
    label_width = 70
    bar_widths = _bar_widths(system, width - label_width)
    right_y = y - 18
    left_y = y - 62
    top = y
    bottom = y - 100

    doc.setStrokeColor(colors.black)
    doc.setLineWidth(1.2)
    doc.setFont("Helvetica", 9)
    doc.drawString(x, top - 4, f"({system[0][0]})")
    _draw_system_brace_reportlab(doc, x + 18, top - 14, bottom + 4)

    bar_x = x + label_width
    for (bar_no, right_slots, left_slots), bar_width in zip(system, bar_widths):
        doc.line(bar_x, top - 10, bar_x, bottom)
        _draw_jianpu_slots_reportlab(doc, right_slots, bar_x, right_y, bar_width)
        _draw_jianpu_slots_reportlab(doc, left_slots, bar_x, left_y, bar_width)
        bar_x += bar_width
    doc.line(bar_x, top - 10, bar_x, bottom)


CHORD_STACK_STEP = 15.0


def _draw_jianpu_slots_reportlab(
    doc: canvas.Canvas, slots: list[list[str]], x: float, y: float, width: float
) -> None:
    """Draw one hand's row, keeping every slot's primary digit on the shared baseline `y`.

    A chord's extra tones stack strictly below the primary digit (never above it) so the
    row reads as one steady line of numbers instead of digits floating above/below it.
    """
    inner_padding = 6
    slot_width = (width - inner_padding * 2) / len(slots)
    for idx, symbols in enumerate(slots):
        center_x = x + inner_padding + idx * slot_width + slot_width / 2
        if not symbols:
            continue
        doc.setFont("Helvetica-Bold", 11)
        underline_count = _slot_underline_count(slots, idx)
        symbol_y = y
        for symbol in symbols:
            is_real_note = _split_duration(symbol)[0] != "-"
            note_underline_count = underline_count if is_real_note else 0
            _draw_jianpu_symbol_reportlab(doc, symbol, center_x, symbol_y, note_underline_count)
            if note_underline_count:
                _draw_jianpu_note_underline_reportlab(doc, center_x, symbol_y, note_underline_count)
            symbol_y -= CHORD_STACK_STEP


def _draw_system_brace_reportlab(doc: canvas.Canvas, x: float, top: float, bottom: float) -> None:
    mid = (top + bottom) / 2
    width = 14
    neck = 10
    path = doc.beginPath()
    path.moveTo(x + width, top)
    path.curveTo(x + 2, top, x + 2, top - neck, x + 2, top - neck * 1.8)
    path.lineTo(x + 2, mid + neck)
    path.curveTo(x + 2, mid + 3, x, mid + 3, x, mid)
    path.curveTo(x, mid - 3, x + 2, mid - 3, x + 2, mid - neck)
    path.lineTo(x + 2, bottom + neck * 1.8)
    path.curveTo(x + 2, bottom + neck, x + 2, bottom, x + width, bottom)
    doc.setLineWidth(3.0)
    doc.drawPath(path, stroke=1, fill=0)
    doc.setLineWidth(1.2)


def _draw_jianpu_system_pillow(
    draw: ImageDraw.ImageDraw,
    system: list[tuple[int, list[list[str]], list[list[str]]]],
    x: int,
    y: int,
    width: int,
    font: ImageFont.ImageFont,
) -> None:
    label_width = 112
    bar_width = (width - label_width) / max(1, len(system))
    right_y = y + 46
    left_y = y + 135
    top = y + 12
    bottom = y + 170
    text = (18, 20, 23)

    draw.text((x, y), f"({system[0][0]})", fill=text, font=font)
    draw.text((x + 22, y + 4), "{", fill=text, font=_font(126))

    start_x = x + label_width
    for bar_index, (bar_no, right_slots, left_slots) in enumerate(system):
        bar_x = start_x + bar_index * bar_width
        draw.line((bar_x, top, bar_x, bottom), fill=text, width=2)
        _draw_jianpu_slots_pillow(draw, right_slots, bar_x, right_y, bar_width, font)
        _draw_jianpu_slots_pillow(draw, left_slots, bar_x, left_y, bar_width, font)
    end_x = start_x + len(system) * bar_width
    draw.line((end_x, top, end_x, bottom), fill=text, width=2)


def _draw_jianpu_slots_pillow(
    draw: ImageDraw.ImageDraw,
    slots: list[list[str]],
    x: float,
    y: float,
    width: float,
    font: ImageFont.ImageFont,
) -> None:
    inner_padding = 14
    slot_width = (width - inner_padding * 2) / len(slots)
    text = (18, 20, 23)
    for idx, symbols in enumerate(slots):
        center_x = x + inner_padding + idx * slot_width + slot_width / 2
        if not symbols:
            continue
        start_y = y - (len(symbols) - 1) * 14
        for symbol_index, symbol in enumerate(reversed(symbols)):
            _draw_jianpu_symbol_pillow(draw, symbol, center_x, start_y + symbol_index * 26, font)
    _draw_jianpu_underlines_pillow(draw, slots, x, y, width)


def _draw_jianpu_underlines_reportlab(
    doc: canvas.Canvas, slots: list[list[str]], x: float, y: float, width: float
) -> None:
    inner_padding = 8
    slot_width = (width - inner_padding * 2) / len(slots)
    doc.setLineWidth(0.8)
    for beat in range(4):
        first = beat * SLOTS_PER_BEAT
        second = first + 2
        occupied_first = _slot_has_note(slots[first])
        occupied_second = _slot_has_note(slots[second])
        if occupied_first and occupied_second:
            first_x = x + inner_padding + first * slot_width + slot_width / 2
            second_x = x + inner_padding + second * slot_width + slot_width / 2
            doc.line(first_x - 4, y - 6, first_x + 4, y - 6)
            doc.line(second_x - 4, y - 6, second_x + 4, y - 6)
        elif occupied_second:
            center_x = x + inner_padding + second * slot_width + slot_width / 2
            doc.line(center_x - 4, y - 6, center_x + 4, y - 6)


def _slot_underline_count(slots: list[list[str]], slot: int) -> int:
    if not _slot_has_note(slots[slot]):
        return 0
    beat_start = slot - (slot % SLOTS_PER_BEAT)
    beat_slots = slots[beat_start : beat_start + SLOTS_PER_BEAT]
    occupied = [_slot_has_note(symbols) for symbols in beat_slots]
    if any(occupied[index] for index in (1, 3) if index < len(occupied)):
        return 2
    if slot % SLOTS_PER_BEAT == 2 or occupied.count(True) > 1:
        return 1
    return 0


def _draw_jianpu_note_underline_reportlab(doc: canvas.Canvas, x: float, y: float, count: int) -> None:
    doc.setLineWidth(0.8)
    for index in range(count):
        line_y = y - 3.0 - index * 3.0
        doc.line(x - 3.2, line_y, x + 3.2, line_y)


def _draw_jianpu_duration_lines_reportlab(
    doc: canvas.Canvas, slots: list[list[str]], x: float, y: float, width: float
) -> None:
    inner_padding = 8
    slot_width = (width - inner_padding * 2) / len(slots)
    doc.setLineWidth(0.8)
    for idx, symbols in enumerate(slots):
        if not symbols:
            continue
        duration_slots = max(_split_duration(symbol)[1] for symbol in symbols)
        if duration_slots <= 1:
            continue
        start_x = x + inner_padding + idx * slot_width + slot_width / 2 + 13
        end_x = min(x + width - 6, start_x + (duration_slots - 1) * slot_width)
        doc.line(start_x, y + 1, end_x, y + 1)


def _draw_jianpu_underlines_pillow(
    draw: ImageDraw.ImageDraw, slots: list[list[str]], x: float, y: float, width: float
) -> None:
    inner_padding = 14
    slot_width = (width - inner_padding * 2) / len(slots)
    text = (18, 20, 23)
    for beat in range(4):
        first = beat * SLOTS_PER_BEAT
        second = first + 2
        occupied_first = _slot_has_note(slots[first])
        occupied_second = _slot_has_note(slots[second])
        if occupied_first and occupied_second:
            first_x = x + inner_padding + first * slot_width + slot_width / 2
            second_x = x + inner_padding + second * slot_width + slot_width / 2
            draw.line((first_x - 5, y + 42, first_x + 5, y + 42), fill=text, width=2)
            draw.line((second_x - 5, y + 42, second_x + 5, y + 42), fill=text, width=2)
        elif occupied_second:
            center_x = x + inner_padding + second * slot_width + slot_width / 2
            draw.line((center_x - 5, y + 42, center_x + 5, y + 42), fill=text, width=2)


def _draw_jianpu_duration_lines_pillow(
    draw: ImageDraw.ImageDraw, slots: list[list[str]], x: float, y: float, width: float
) -> None:
    inner_padding = 14
    slot_width = (width - inner_padding * 2) / len(slots)
    text = (18, 20, 23)
    for idx, symbols in enumerate(slots):
        if not symbols:
            continue
        duration_slots = max(_split_duration(symbol)[1] for symbol in symbols)
        if duration_slots <= 1:
            continue
        start_x = x + inner_padding + idx * slot_width + slot_width / 2 + 16
        end_x = min(x + width - 8, start_x + (duration_slots - 1) * slot_width)
        draw.line((start_x, y + 16, end_x, y + 16), fill=text, width=2)


def _draw_jianpu_symbol_reportlab(
    doc: canvas.Canvas, symbol: str, x: float, y: float, underline_count: int = 0
) -> None:
    symbol, duration_slots = _split_duration(symbol)
    core, upper_dots, lower_dots = _split_jianpu_symbol(symbol)
    doc.drawCentredString(x, y, core)
    if duration_slots in (3, 6):
        doc.circle(x + 8, y + 3, 1.0, stroke=0, fill=1)
    for index in range(upper_dots):
        doc.circle(x, y + 11 + index * 4, 1.1, stroke=0, fill=1)
    # Octave-down dots sit under the duration underline(s) when there are any, instead of
    # a fixed gap that leaves an inconsistent gap once the underline count changes.
    lower_gap = 3.0 * underline_count + 4.5 if underline_count else 7.0
    for index in range(lower_dots):
        doc.circle(x, y - lower_gap - index * 4, 1.1, stroke=0, fill=1)


def _draw_jianpu_symbol_pillow(
    draw: ImageDraw.ImageDraw, symbol: str, x: float, y: float, font: ImageFont.ImageFont
) -> None:
    symbol, duration_slots = _split_duration(symbol)
    core, upper_dots, lower_dots = _split_jianpu_symbol(symbol)
    text = (18, 20, 23)
    bbox = draw.textbbox((0, 0), core, font=font)
    text_width = bbox[2] - bbox[0]
    draw.text((x - text_width / 2, y), core, fill=text, font=font)
    if duration_slots in (3, 6):
        draw.ellipse((x + text_width / 2 + 5, y + 11, x + text_width / 2 + 9, y + 15), fill=text)
    for index in range(upper_dots):
        dot_y = y - 7 - index * 5
        draw.ellipse((x - 2, dot_y, x + 2, dot_y + 4), fill=text)
    for index in range(lower_dots):
        dot_y = y + 23 + index * 5
        draw.ellipse((x - 2, dot_y, x + 2, dot_y + 4), fill=text)


def _split_jianpu_symbol(symbol: str) -> tuple[str, int, int]:
    lower_dots = len(symbol) - len(symbol.lstrip(","))
    upper_dots = len(symbol) - len(symbol.rstrip("."))
    core = symbol.strip(".,")
    return core, upper_dots, lower_dots


def _split_duration(symbol: str) -> tuple[str, int]:
    if "|" not in symbol:
        return symbol, 1
    base, duration = symbol.rsplit("|", 1)
    try:
        return base, max(1, int(duration))
    except ValueError:
        return base, 1


def _slot_has_note(symbols: list[str]) -> bool:
    return any(_split_duration(symbol)[0] != "-" for symbol in symbols)


def _draw_jianpu_bar_reportlab(
    doc: canvas.Canvas, bar: tuple[int, list[str], list[str], list[str]], x: float, y: float, width: float
) -> None:
    bar_no, headers, right_slots, left_slots = bar
    label_width = 52
    row_height = 18
    table_height = row_height * 3
    cell_width = (width - label_width) / 8

    doc.setFont("Helvetica-Bold", 9)
    doc.drawString(x, y + 8, f"Bar {bar_no:02d}")
    top = y - 8
    doc.setStrokeColor(colors.HexColor("#6f7378"))
    doc.rect(x, top - table_height, width, table_height, stroke=1, fill=0)
    for row in range(1, 3):
        line_y = top - row * row_height
        doc.line(x, line_y, x + width, line_y)
    doc.line(x + label_width, top, x + label_width, top - table_height)
    for slot in range(1, 8):
        line_x = x + label_width + slot * cell_width
        doc.line(line_x, top, line_x, top - table_height)

    doc.setFont("Helvetica-Bold", 8)
    doc.drawCentredString(x + label_width / 2, top - row_height * 1.7, "Part")
    for row_index, (label, values) in enumerate((("Beat", headers), ("RH", right_slots), ("LH", left_slots))):
        row_y = top - row_height * (row_index + 0.68)
        doc.setFont("Helvetica-Bold", 8)
        doc.drawCentredString(x + label_width / 2, row_y, label)
        doc.setFont("Helvetica", 8)
        for idx, value in enumerate(values):
            center_x = x + label_width + idx * cell_width + cell_width / 2
            doc.drawCentredString(center_x, row_y, value)


def _draw_jianpu_bar_pillow(
    draw: ImageDraw.ImageDraw,
    bar: tuple[int, list[str], list[str], list[str]],
    x: int,
    y: int,
    width: int,
    font: ImageFont.ImageFont,
) -> None:
    bar_no, headers, right_slots, left_slots = bar
    label_width = 90
    row_height = 24
    table_height = row_height * 3
    cell_width = (width - label_width) / 8
    line = (96, 101, 108)
    text = (18, 20, 23)

    draw.text((x, y), f"Bar {bar_no:02d}", fill=text, font=font)
    top = y + 28
    draw.rectangle((x, top, x + width, top + table_height), outline=line, width=2)
    for row in range(1, 3):
        line_y = top + row * row_height
        draw.line((x, line_y, x + width, line_y), fill=line, width=1)
    draw.line((x + label_width, top, x + label_width, top + table_height), fill=line, width=1)
    for slot in range(1, 8):
        line_x = x + label_width + slot * cell_width
        draw.line((line_x, top, line_x, top + table_height), fill=line, width=1)

    for row_index, (label, values) in enumerate((("Beat", headers), ("RH", right_slots), ("LH", left_slots))):
        row_y = top + row_index * row_height + 4
        draw.text((x + 18, row_y), label, fill=text, font=font)
        for idx, value in enumerate(values):
            cell_x = x + label_width + idx * cell_width
            draw.text((cell_x + 8, row_y), value, fill=text, font=font)


def _jianpu_slots(
    notes: list[NoteEvent], bar_start: float, slot_seconds: float, hand: str, tonic_pc: int
) -> list[str]:
    grouped: list[list[NoteEvent]] = [[] for _ in range(SLOTS_PER_BAR)]
    for note in notes:
        if note.hand != hand:
            continue
        slot = min(SLOTS_PER_BAR - 1, max(0, int((note.start - bar_start) / slot_seconds)))
        grouped[slot].append(note)

    tokens = []
    for slot_notes in grouped:
        if not slot_notes:
            tokens.append("-")
            continue
        selected = _select_readable_chord(slot_notes, hand)
        symbols = [jianpu_symbol(note.pitch, tonic_pc) for note in selected]
        if len(symbols) == 1:
            tokens.append(symbols[0])
        else:
            tokens.append("[" + ".".join(symbols) + "]")
    return tokens


def _select_readable_chord(notes: list[NoteEvent], hand: str) -> list[NoteEvent]:
    if hand == "right":
        return [_select_melody_note(sorted(notes, key=lambda note: note.pitch))]
    low_notes = sorted(notes, key=lambda note: (note.pitch, -note.velocity, -note.duration))
    selected = [low_notes[0]]
    if len(low_notes) > 1 and _should_keep_left_dyad(low_notes[0], low_notes[1]):
        selected.append(low_notes[1])
    return selected


def _select_melody_note(notes: list[NoteEvent]) -> NoteEvent:
    highest = notes[-1]
    for lower in reversed(notes[:-1]):
        if _is_upper_overtone_of(highest, lower) and lower.velocity >= highest.velocity * 0.45:
            return lower
    return highest


def _is_upper_overtone_of(note: NoteEvent, possible_fundamental: NoteEvent) -> bool:
    interval = note.pitch - possible_fundamental.pitch
    return interval in (12, 24) and note.pitch % 12 == possible_fundamental.pitch % 12


def _should_keep_left_dyad(root: NoteEvent, candidate: NoteEvent) -> bool:
    interval = candidate.pitch - root.pitch
    if interval < 3 or interval > 12:
        return False
    if candidate.pitch % 12 == root.pitch % 12:
        return candidate.velocity >= root.velocity * 0.8 and candidate.duration >= root.duration * 0.75
    if candidate.velocity < root.velocity * 0.65:
        return False
    if candidate.duration < root.duration * 0.55:
        return False
    return True


def _jianpu_tonic(score: ScoreData) -> int:
    return score.notation_tonic_pc


def _draw_title_reportlab(
    doc: canvas.Canvas, score: ScoreData, title: str, width: float, height: float
) -> None:
    doc.setFont("Helvetica-Bold", 20)
    doc.drawString(40, height - 45, title)
    doc.setFont("Helvetica", 11)
    transpose = (
        "original pitch"
        if score.transpose_semitones == 0
        else f"C-based score, set keyboard transpose {-score.transpose_semitones:+d} semitones"
    )
    doc.drawString(40, height - 65, f"Detected key: {score.source_key} | Tempo: {score.tempo:.0f} BPM | {transpose}")


def _draw_title_pillow(
    draw: ImageDraw.ImageDraw, score: ScoreData, title: str, width: int, font: ImageFont.ImageFont
) -> None:
    transpose = (
        "original pitch"
        if score.transpose_semitones == 0
        else f"C-based score, set keyboard transpose {-score.transpose_semitones:+d} semitones"
    )
    draw.text((55, 35), title, fill=(0, 0, 0), font=font)
    draw.text(
        (55, 68),
        f"Detected key: {score.source_key} | Tempo: {score.tempo:.0f} BPM | {transpose}",
        fill=(50, 50, 50),
        font=_font(16),
    )


def _draw_jianpu_title_reportlab(
    doc: canvas.Canvas, score: ScoreData, width: float, height: float
) -> None:
    doc.setFont("Helvetica-Bold", 18)
    doc.drawCentredString(width / 2, height - 42, "Numbered notation")
    doc.setFont("Helvetica", 10)
    tonic = NOTE_NAMES[score.notation_tonic_pc]
    doc.drawString(45, height - 72, f"1={tonic}  4/4  q={score.tempo:.0f}")
    transpose = (
        "original pitch"
        if score.transpose_semitones == 0
        else f"set keyboard transpose {-score.transpose_semitones:+d}"
    )
    doc.drawRightString(width - 45, height - 72, transpose)


def _draw_jianpu_title_pillow(
    draw: ImageDraw.ImageDraw, score: ScoreData, width: int, font: ImageFont.ImageFont
) -> None:
    title = "Numbered notation"
    title_font = _font(24)
    bbox = draw.textbbox((0, 0), title, font=title_font)
    draw.text(((width - (bbox[2] - bbox[0])) / 2, 35), title, fill=(18, 20, 23), font=title_font)
    tonic = NOTE_NAMES[score.notation_tonic_pc]
    draw.text((55, 82), f"1={tonic}  4/4  q={score.tempo:.0f}", fill=(18, 20, 23), font=font)
    transpose = (
        "original pitch"
        if score.transpose_semitones == 0
        else f"set keyboard transpose {-score.transpose_semitones:+d}"
    )
    transpose_bbox = draw.textbbox((0, 0), transpose, font=font)
    draw.text((width - 55 - (transpose_bbox[2] - transpose_bbox[0]), 82), transpose, fill=(18, 20, 23), font=font)


def _notes_in_range(notes: list[NoteEvent], start: float, end: float) -> list[NoteEvent]:
    return [note for note in notes if start <= note.start < end]


def _seconds_per_bar(tempo: float) -> float:
    return 240.0 / max(40.0, tempo)


def _staff_y_reportlab(pitch: int, system_y: float, hand: str) -> float:
    if hand == "right":
        return system_y + (pitch - 77) * 2.5
    return system_y - 62 + (pitch - 57) * 2.0


def _staff_y_pillow(pitch: int, system_y: float, hand: str) -> float:
    if hand == "right":
        return system_y - (pitch - 77) * 3.4
    return system_y + 78 - (pitch - 57) * 2.75


def _font(size: int) -> ImageFont.ImageFont:
    try:
        return ImageFont.truetype("Arial.ttf", size)
    except OSError:
        return ImageFont.load_default()
