"""Grading scales as editable data.

A scale maps a marks percentage (or a letter grade) to grade points.
Universities in Pakistan differ here -- the same 72 marks can be worth
different points at different institutions -- so scales ship as data
you can copy and edit, never as hard-coded truth.  The built-ins are
common 4.0 patterns, labelled as estimates: always check your own
university handbook before trusting a number.
"""
from __future__ import annotations

from dataclasses import dataclass, field


@dataclass(frozen=True)
class Band:
    min_marks: float          # inclusive lower bound, percent
    letter: str
    points: float


@dataclass
class Scale:
    name: str
    max_points: float = 4.0
    bands: list[Band] = field(default_factory=list)  # sorted desc by min_marks
    note: str = ""

    def __post_init__(self):
        self.bands = sorted(self.bands, key=lambda b: -b.min_marks)
        if not self.bands:
            raise ValueError(f"scale {self.name!r} has no bands")
        letters = [b.letter for b in self.bands]
        if len(set(letters)) != len(letters):
            raise ValueError(f"scale {self.name!r} has duplicate letters")
        for b in self.bands:
            if not (0 <= b.min_marks <= 100):
                raise ValueError(f"band {b.letter}: min_marks out of range")
            if not (0 <= b.points <= self.max_points):
                raise ValueError(f"band {b.letter}: points out of range")

    def from_marks(self, marks: float) -> Band:
        if not (0 <= marks <= 100):
            raise ValueError(f"marks {marks} outside 0-100")
        for band in self.bands:
            if marks >= band.min_marks:
                return band
        return self.bands[-1]

    def from_letter(self, letter: str) -> Band:
        want = letter.strip().upper()
        for band in self.bands:
            if band.letter.upper() == want:
                return band
        raise ValueError(
            f"letter {letter!r} not in scale {self.name!r} "
            f"(has: {', '.join(b.letter for b in self.bands)})")

    def next_band_up(self, marks: float) -> Band | None:
        """The band just above the one `marks` falls in, if any."""
        current = self.from_marks(marks)
        idx = self.bands.index(current)
        return self.bands[idx - 1] if idx > 0 else None

    def to_dict(self) -> dict:
        return {"name": self.name, "max_points": self.max_points,
                "note": self.note,
                "bands": [{"min_marks": b.min_marks, "letter": b.letter,
                           "points": b.points} for b in self.bands]}

    @classmethod
    def from_dict(cls, data: dict) -> "Scale":
        return cls(name=data["name"],
                   max_points=float(data.get("max_points", 4.0)),
                   note=data.get("note", ""),
                   bands=[Band(float(b["min_marks"]), str(b["letter"]),
                               float(b["points"])) for b in data["bands"]])


def _bands(rows):
    return [Band(m, l, p) for m, l, p in rows]


# Common patterns only -- editable estimates, not official tables.
BUILTIN_SCALES: dict[str, Scale] = {
    "pk-standard-4.0": Scale(
        name="pk-standard-4.0",
        note="Common Pakistani 4.0 pattern (A>=85). Verify with your handbook.",
        bands=_bands([(85, "A", 4.0), (80, "A-", 3.7), (75, "B+", 3.3),
                      (70, "B", 3.0), (65, "B-", 2.7), (61, "C+", 2.3),
                      (58, "C", 2.0), (55, "C-", 1.7), (50, "D", 1.0),
                      (0, "F", 0.0)])),
    "pk-strict-4.0": Scale(
        name="pk-strict-4.0",
        note="Stricter variant (A>=90) used by some institutions. Estimate.",
        bands=_bands([(90, "A", 4.0), (85, "A-", 3.7), (80, "B+", 3.3),
                      (75, "B", 3.0), (70, "B-", 2.7), (65, "C+", 2.3),
                      (60, "C", 2.0), (55, "C-", 1.7), (50, "D", 1.0),
                      (0, "F", 0.0)])),
    "letter-4.0": Scale(
        name="letter-4.0",
        note="Letter-only entry; marks bounds are nominal midpoints.",
        bands=_bands([(93, "A", 4.0), (90, "A-", 3.7), (87, "B+", 3.3),
                      (83, "B", 3.0), (80, "B-", 2.7), (77, "C+", 2.3),
                      (73, "C", 2.0), (70, "C-", 1.7), (67, "D+", 1.3),
                      (63, "D", 1.0), (0, "F", 0.0)])),
}


def get_scale(name: str, custom: dict[str, Scale] | None = None) -> Scale:
    if custom and name in custom:
        return custom[name]
    if name in BUILTIN_SCALES:
        return BUILTIN_SCALES[name]
    known = sorted(set(BUILTIN_SCALES) | set(custom or {}))
    raise ValueError(f"unknown scale {name!r}; known: {', '.join(known)}")
