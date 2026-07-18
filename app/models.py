from dataclasses import dataclass
from enum import Enum


class NotationType(str, Enum):
    STAFF = "staff"
    JIANPU = "jianpu"
    BOTH = "both"


class KeyMode(str, Enum):
    ORIGINAL = "original"
    C_BASED = "c_based"


class TranscriptionBackend(str, Enum):
    BASIC_PITCH = "basic_pitch"
    PIANO_HIGH_RESOLUTION = "piano_high_resolution"


@dataclass(frozen=True)
class NoteEvent:
    pitch: int
    start: float
    end: float
    velocity: int
    hand: str

    @property
    def duration(self) -> float:
        return max(0.05, self.end - self.start)


@dataclass(frozen=True)
class ScoreData:
    notes: list[NoteEvent]
    tempo: float
    source_key: str
    transpose_semitones: int
    notation_tonic_pc: int
    leading_rest_beats: int = 0

    @property
    def duration(self) -> float:
        if not self.notes:
            return 0.0
        return max(note.end for note in self.notes)
