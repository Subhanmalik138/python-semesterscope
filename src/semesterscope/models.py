"""Course / semester records and credit-weighted GPA maths.

The one rule students get wrong: CGPA is total quality points divided
by total credit hours -- never the average of semester GPAs.  A 3.5 in
an 18-credit semester and a 3.0 in a 12-credit semester is not 3.25.

Repeat-course handling also differs by university, so it is a setting:
  latest  -- only the most recent attempt counts (e.g. UET Lahore, FAST)
  better  -- only the better attempt counts (e.g. PU, NUST style)
  both    -- every attempt counts
"""
from __future__ import annotations

from dataclasses import dataclass, field

from .scales import Scale, get_scale

REPEAT_RULES = ("latest", "better", "both")


@dataclass
class Course:
    code: str
    title: str
    credits: float
    marks: float | None = None     # percent, if known
    letter: str | None = None      # letter grade, if marks unknown
    repeat_of: str | None = None   # code of the earlier attempt, if a repeat

    def __post_init__(self):
        self.code = self.code.strip().upper()
        if not self.code:
            raise ValueError("course code is empty")
        if self.credits <= 0:
            raise ValueError(f"{self.code}: credits must be positive")
        if self.marks is None and not self.letter:
            raise ValueError(f"{self.code}: give marks or a letter grade")
        if self.repeat_of:
            self.repeat_of = self.repeat_of.strip().upper()

    def points(self, scale: Scale) -> float:
        if self.marks is not None:
            return scale.from_marks(self.marks).points
        return scale.from_letter(self.letter).points

    def resolved_letter(self, scale: Scale) -> str:
        if self.marks is not None:
            return scale.from_marks(self.marks).letter
        return scale.from_letter(self.letter).letter

    def quality_points(self, scale: Scale) -> float:
        return self.points(scale) * self.credits

    def to_dict(self) -> dict:
        d = {"code": self.code, "title": self.title, "credits": self.credits}
        if self.marks is not None:
            d["marks"] = self.marks
        if self.letter:
            d["letter"] = self.letter
        if self.repeat_of:
            d["repeat_of"] = self.repeat_of
        return d

    @classmethod
    def from_dict(cls, d: dict) -> "Course":
        return cls(code=d["code"], title=d.get("title", ""),
                   credits=float(d["credits"]),
                   marks=(None if d.get("marks") is None else float(d["marks"])),
                   letter=d.get("letter"), repeat_of=d.get("repeat_of"))


@dataclass
class Semester:
    name: str
    courses: list[Course] = field(default_factory=list)

    def totals(self, scale: Scale) -> tuple[float, float]:
        """(quality points, credit hours) for this semester as taken."""
        qp = sum(c.quality_points(scale) for c in self.courses)
        cr = sum(c.credits for c in self.courses)
        return qp, cr

    def gpa(self, scale: Scale) -> float | None:
        qp, cr = self.totals(scale)
        return qp / cr if cr else None

    def to_dict(self) -> dict:
        return {"name": self.name,
                "courses": [c.to_dict() for c in self.courses]}

    @classmethod
    def from_dict(cls, d: dict) -> "Semester":
        return cls(name=d["name"],
                   courses=[Course.from_dict(c) for c in d.get("courses", [])])


@dataclass
class GradeBook:
    student: str = ""
    university: str = ""
    scale_name: str = "pk-standard-4.0"
    repeat_rule: str = "latest"
    degree_credits: float | None = None  # total credits the degree needs
    semesters: list[Semester] = field(default_factory=list)
    custom_scales: dict[str, Scale] = field(default_factory=dict)

    def __post_init__(self):
        if self.repeat_rule not in REPEAT_RULES:
            raise ValueError(f"repeat_rule must be one of {REPEAT_RULES}")
        if self.degree_credits is not None and self.degree_credits <= 0:
            raise ValueError("degree_credits must be positive")

    @property
    def scale(self) -> Scale:
        return get_scale(self.scale_name, self.custom_scales)

    def counted_courses(self) -> list[tuple[str, Course]]:
        """(semester name, course) pairs that count toward the CGPA,
        after applying the repeat rule.  A repeat is linked either by
        an explicit repeat_of or by sharing the same course code."""
        flat = [(s.name, c) for s in self.semesters for c in s.courses]
        if self.repeat_rule == "both":
            return flat
        groups: dict[str, list[int]] = {}
        for i, (_, c) in enumerate(flat):
            key = c.repeat_of or c.code
            groups.setdefault(key, []).append(i)
        keep: set[int] = set()
        scale = self.scale
        for idxs in groups.values():
            if len(idxs) == 1:
                keep.add(idxs[0])
            elif self.repeat_rule == "latest":
                keep.add(idxs[-1])
            else:  # better; ties keep the latest
                keep.add(max(idxs, key=lambda i: (flat[i][1].points(scale), i)))
        return [flat[i] for i in sorted(keep)]

    def totals(self) -> tuple[float, float]:
        scale = self.scale
        qp = sum(c.quality_points(scale) for _, c in self.counted_courses())
        cr = sum(c.credits for _, c in self.counted_courses())
        return qp, cr

    def cgpa(self) -> float | None:
        qp, cr = self.totals()
        return qp / cr if cr else None

    def progress(self) -> dict:
        """Degree progress from counted courses.

        Earned credits are counted courses you passed (points > 0);
        a counted F still sits in the CGPA but earns nothing toward
        the degree, which is exactly the gap students miss when they
        plan their final semesters."""
        scale = self.scale
        counted = self.counted_courses()
        earned = sum(c.credits for _, c in counted if c.points(scale) > 0)
        failed = sum(c.credits for _, c in counted if c.points(scale) == 0)
        remaining = None
        percent = None
        if self.degree_credits:
            remaining = max(0.0, self.degree_credits - earned)
            percent = min(100.0, earned / self.degree_credits * 100)
        return {"degree_credits": self.degree_credits,
                "earned_credits": earned, "failed_credits": failed,
                "counted_credits": self.totals()[1],
                "remaining_credits": remaining, "percent_complete": percent,
                "semesters_done": len(self.semesters)}

    def standing(self) -> str:
        cgpa = self.cgpa()
        if cgpa is None:
            return "no courses yet"
        if cgpa >= 3.5:
            return "excellent (dean's-list range at most universities)"
        if cgpa >= 3.0:
            return "good"
        if cgpa >= 2.5:
            return "satisfactory"
        if cgpa >= 2.0:
            return "at risk -- near the usual 2.0 probation line"
        return "below 2.0 -- probation range at most universities"

    def to_dict(self) -> dict:
        d = {"version": 1, "student": self.student,
             "university": self.university, "scale": self.scale_name,
             "repeat_rule": self.repeat_rule}
        if self.degree_credits is not None:
            d["degree_credits"] = self.degree_credits
        d.update({
                "custom_scales": {k: v.to_dict()
                                  for k, v in self.custom_scales.items()},
                "semesters": [s.to_dict() for s in self.semesters]})
        return d

    @classmethod
    def from_dict(cls, d: dict) -> "GradeBook":
        return cls(student=d.get("student", ""),
                   university=d.get("university", ""),
                   scale_name=d.get("scale", "pk-standard-4.0"),
                   repeat_rule=d.get("repeat_rule", "latest"),
                   degree_credits=(None if d.get("degree_credits") is None
                                   else float(d["degree_credits"])),
                   custom_scales={k: Scale.from_dict(v) for k, v in
                                  d.get("custom_scales", {}).items()},
                   semesters=[Semester.from_dict(s)
                              for s in d.get("semesters", [])])
