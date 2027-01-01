"""Target planning, final-exam marks estimator and what-if analysis."""
from __future__ import annotations

from dataclasses import dataclass

from .models import Course, GradeBook, Semester
from .scales import Scale


@dataclass
class TargetPlan:
    current_cgpa: float | None
    current_credits: float
    target: float
    remaining_credits: float
    needed_gpa: float | None     # average GPA needed over remaining credits
    feasible: bool
    verdict: str


def plan_target(book: GradeBook, target: float,
                remaining_credits: float) -> TargetPlan:
    """Average GPA needed across `remaining_credits` to finish at `target`."""
    scale_max = book.scale.max_points
    if not (0 < target <= scale_max):
        raise ValueError(f"target must be within 0-{scale_max}")
    if remaining_credits <= 0:
        raise ValueError("remaining_credits must be positive")
    qp, cr = book.totals()
    current = qp / cr if cr else None
    needed = (target * (cr + remaining_credits) - qp) / remaining_credits
    if needed <= 0:
        verdict = (f"already safe: even 0.0 over the next "
                   f"{remaining_credits:g} credits keeps you at/above "
                   f"{target:.2f}")
        return TargetPlan(current, cr, target, remaining_credits,
                          needed, True, verdict)
    if needed > scale_max:
        best = (qp + scale_max * remaining_credits) / (cr + remaining_credits)
        verdict = (f"not reachable in {remaining_credits:g} credits: needs "
                   f"{needed:.2f} average, above the {scale_max:.1f} scale; "
                   f"best possible finish is {best:.2f}")
        return TargetPlan(current, cr, target, remaining_credits,
                          needed, False, verdict)
    verdict = (f"average {needed:.2f} GPA over the next "
               f"{remaining_credits:g} credits to finish at {target:.2f}")
    return TargetPlan(current, cr, target, remaining_credits,
                      needed, True, verdict)


def semesters_needed(book: GradeBook, target: float,
                     credits_per_semester: float,
                     assumed_gpa: float) -> int | None:
    """Whole semesters at `assumed_gpa` to reach `target`; None if never."""
    if credits_per_semester <= 0 or assumed_gpa <= 0:
        raise ValueError("credits_per_semester and assumed_gpa must be positive")
    qp, cr = book.totals()
    if cr and qp / cr >= target:
        return 0
    if assumed_gpa <= target:
        return None  # average can approach but never cross the target
    # (qp + n*c*g) / (cr + n*c) >= target  ->  n >= (target*cr-qp)/(c*(g-target))
    import math
    n = (target * cr - qp) / (credits_per_semester * (assumed_gpa - target))
    return max(1, math.ceil(n - 1e-9))


@dataclass
class FinalEstimate:
    current_percent: float       # marks secured so far, of total course marks
    needed_in_final: float | None  # marks needed in the final, of final weight
    final_weight: float
    target_letter: str
    reachable: bool
    verdict: str


def marks_needed_in_final(scale: Scale, secured: float, done_weight: float,
                          final_weight: float,
                          target_letter: str) -> FinalEstimate:
    """'I have X of the 60 non-final marks -- what do I need in the final?'

    secured: marks already earned (out of done_weight).
    Weights are percentages of the course total and must sum to <= 100;
    any remainder is treated as already lost.
    """
    if done_weight < 0 or final_weight <= 0:
        raise ValueError("weights must be non-negative / positive")
    if done_weight + final_weight > 100:
        raise ValueError("done_weight + final_weight cannot exceed 100")
    if not (0 <= secured <= done_weight):
        raise ValueError("secured marks cannot exceed done_weight")
    band = scale.from_letter(target_letter)
    need_total = band.min_marks
    needed = need_total - secured
    if needed <= 0:
        return FinalEstimate(secured, 0.0, final_weight, band.letter, True,
                             f"{band.letter} already secured with "
                             f"{secured:g} marks before the final")
    if needed > final_weight:
        best = scale.from_marks(secured + final_weight).letter
        return FinalEstimate(secured, needed, final_weight, band.letter,
                             False,
                             f"{band.letter} unreachable: needs {needed:g} of "
                             f"{final_weight:g} final marks; best possible "
                             f"is {best}")
    pct = needed / final_weight * 100
    return FinalEstimate(secured, needed, final_weight, band.letter, True,
                         f"need {needed:g} of {final_weight:g} in the final "
                         f"({pct:.0f}% of the paper) for {band.letter}")


def what_if(book: GradeBook, semester_name: str,
            hypothetical: list[Course]) -> dict:
    """CGPA if a planned semester lands with the given grades. Pure:
    the book itself is not modified."""
    clone = GradeBook.from_dict(book.to_dict())
    clone.semesters.append(Semester(name=semester_name, courses=hypothetical))
    scale = book.scale
    sem = Semester(name=semester_name, courses=hypothetical)
    return {"semester": semester_name,
            "semester_gpa": sem.gpa(scale),
            "cgpa_before": book.cgpa(),
            "cgpa_after": clone.cgpa(),
            "credits_after": clone.totals()[1]}


def repeat_advice(book: GradeBook, assume_marks: float) -> list[dict]:
    """Which counted courses are worth repeating, ranked by CGPA gain.

    Simulates repeating each counted course once and scoring
    `assume_marks`, under the book's own repeat rule -- so the same
    repeat is worth a lot under `latest`/`better` (the old attempt
    drops out) and much less under `both` (it just dilutes).  Under
    `latest` a repeat scored below the original attempt honestly
    shows a negative gain: repeating can hurt."""
    scale = book.scale
    assumed = scale.from_marks(assume_marks)  # validates 0-100
    base = book.cgpa()
    if base is None:
        return []
    rows = []
    for sem_name, course in book.counted_courses():
        clone = GradeBook.from_dict(book.to_dict())
        clone.semesters.append(Semester(
            name="Repeat (simulated)",
            courses=[Course(code=course.code, title=course.title,
                            credits=course.credits, marks=assume_marks,
                            repeat_of=course.code)]))
        after = clone.cgpa()
        rows.append({"semester": sem_name, "code": course.code,
                     "credits": course.credits,
                     "current_letter": course.resolved_letter(scale),
                     "assumed_letter": assumed.letter,
                     "cgpa_before": base, "cgpa_after": after,
                     "cgpa_gain": after - base,
                     "worth_it": after - base >= 0.01})
    return sorted(rows, key=lambda r: -r["cgpa_gain"])


def compare_scales(book: GradeBook) -> list[dict]:
    """The same transcript under every known scale.

    For transfer students and anyone checking a result: the same
    marks are worth different points at different universities, so
    this shows the CGPA each scale would produce, with the delta
    against the book's own scale.  A scale that cannot resolve a
    letter-only course is reported with its error, not hidden."""
    from .scales import BUILTIN_SCALES
    names = list(BUILTIN_SCALES) + [n for n in book.custom_scales
                                    if n not in BUILTIN_SCALES]
    base = book.cgpa()
    rows = []
    for name in names:
        clone = GradeBook.from_dict(book.to_dict())
        clone.scale_name = name
        try:
            cgpa = clone.cgpa()
            rows.append({"scale": name, "cgpa": cgpa,
                         "delta": (None if cgpa is None or base is None
                                   else cgpa - base),
                         "current": name == book.scale_name,
                         "error": None})
        except ValueError as exc:
            rows.append({"scale": name, "cgpa": None, "delta": None,
                         "current": name == book.scale_name,
                         "error": str(exc)})
    return rows


def grade_sensitivity(book: GradeBook) -> list[dict]:
    """Which counted courses drag the CGPA most: CGPA gain if that one
    course had been one band higher. Sorted biggest gain first."""
    scale = book.scale
    base = book.cgpa()
    if base is None:
        return []
    rows = []
    for sem_name, course in book.counted_courses():
        if course.marks is None:
            continue
        up = scale.next_band_up(course.marks)
        if up is None:
            continue
        gain_qp = (up.points - course.points(scale)) * course.credits
        qp, cr = book.totals()
        rows.append({"semester": sem_name, "code": course.code,
                     "marks": course.marks, "letter": course.resolved_letter(scale),
                     "next_letter": up.letter, "marks_to_next": up.min_marks,
                     "cgpa_gain": (qp + gain_qp) / cr - base})
    return sorted(rows, key=lambda r: -r["cgpa_gain"])


def cgpa_trend(book: GradeBook) -> dict:
    """Cumulative CGPA after each semester, in book order.

    Each point is computed from a sub-book holding only the semesters
    up to that one, so a repeat in a later semester does not rewrite
    history: the trend shows the CGPA as it stood at the time, under
    the book's own repeat rule.  Also reports the best/worst semester
    GPA and whether the last move was up, down or flat."""
    scale = book.scale
    rows = []
    previous = None
    for i, sem in enumerate(book.semesters):
        upto = GradeBook.from_dict(book.to_dict())
        upto.semesters = upto.semesters[:i + 1]
        cgpa = upto.cgpa()
        rows.append({"semester": sem.name, "semester_gpa": sem.gpa(scale),
                     "credits": sem.totals(scale)[1],
                     "cumulative_cgpa": cgpa,
                     "counted_credits": upto.totals()[1],
                     "cgpa_delta": (None if cgpa is None or previous is None
                                    else cgpa - previous)})
        if cgpa is not None:
            previous = cgpa
    graded = [r for r in rows if r["semester_gpa"] is not None]
    best = max(graded, key=lambda r: r["semester_gpa"], default=None)
    worst = min(graded, key=lambda r: r["semester_gpa"], default=None)
    deltas = [r["cgpa_delta"] for r in rows if r["cgpa_delta"] is not None]
    if not deltas or abs(deltas[-1]) < 0.005:
        direction = "flat"
    else:
        direction = "rising" if deltas[-1] > 0 else "falling"
    return {"rows": rows, "best_semester": best, "worst_semester": worst,
            "direction": direction, "current_cgpa": book.cgpa()}


def grade_distribution(book: GradeBook) -> dict:
    """Where the counted credits actually sit, by letter grade.

    Counts only courses that count toward the CGPA (repeat rule
    applied), so a replaced F does not inflate the F row.  The
    credit-weighted average marks uses only courses entered with
    marks; letter-only courses are reported separately instead of
    being guessed into a marks figure."""
    scale = book.scale
    counted = book.counted_courses()
    total_credits = sum(c.credits for _, c in counted)
    by_letter: dict[str, dict] = {}
    for _, course in counted:
        letter = course.resolved_letter(scale)
        row = by_letter.setdefault(letter, {"letter": letter, "courses": 0,
                                            "credits": 0.0,
                                            "points": course.points(scale)})
        row["courses"] += 1
        row["credits"] += course.credits
    rows = []
    for band in scale.bands:  # best band first, scale order
        row = by_letter.get(band.letter)
        if row:
            row = dict(row)
            row["credit_share"] = (row["credits"] / total_credits
                                   if total_credits else 0.0)
            rows.append(row)
    with_marks = [c for _, c in counted if c.marks is not None]
    marks_credits = sum(c.credits for c in with_marks)
    weighted_marks = (sum(c.marks * c.credits for c in with_marks)
                      / marks_credits if marks_credits else None)
    return {"rows": rows, "counted_courses": len(counted),
            "counted_credits": total_credits,
            "weighted_average_marks": weighted_marks,
            "marks_credits": marks_credits,
            "letter_only_courses": len(counted) - len(with_marks),
            "cgpa": book.cgpa()}


def honors_check(book: GradeBook, deans_list_gpa: float = 3.5,
                 min_semester_credits: float = 12,
                 distinction_cgpa: float = 3.7) -> dict:
    """Dean's-list semesters and distinction standing, honestly labelled.

    Thresholds differ by university (and some require a minimum load
    and no F), so they are parameters with common defaults -- the
    report always restates the lines it used, and a semester below
    the credit minimum is flagged rather than silently counted."""
    scale_max = book.scale.max_points
    for name, value in (("deans_list_gpa", deans_list_gpa),
                        ("distinction_cgpa", distinction_cgpa)):
        if not (0 < value <= scale_max):
            raise ValueError(f"{name} must be within 0-{scale_max}")
    if min_semester_credits < 0:
        raise ValueError("min_semester_credits cannot be negative")
    scale = book.scale
    semesters = []
    for sem in book.semesters:
        gpa, credits = sem.gpa(scale), sem.totals(scale)[1]
        has_f = any(c.points(scale) == 0 for c in sem.courses)
        semesters.append({
            "semester": sem.name, "gpa": gpa, "credits": credits,
            "has_f": has_f,
            "deans_list": bool(gpa is not None
                               and gpa >= deans_list_gpa
                               and credits >= min_semester_credits
                               and not has_f),
            "below_min_credits": credits < min_semester_credits})
    cgpa = book.cgpa()
    return {"deans_list_gpa": deans_list_gpa,
            "min_semester_credits": min_semester_credits,
            "distinction_cgpa": distinction_cgpa,
            "semesters": semesters,
            "deans_list_semesters": [s["semester"] for s in semesters
                                     if s["deans_list"]],
            "cgpa": cgpa,
            "distinction_now": bool(cgpa is not None
                                    and cgpa >= distinction_cgpa),
            "standing": book.standing()}
