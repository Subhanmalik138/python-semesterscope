"""Local JSON storage (atomic), CSV import/export, transcript rendering.

Everything stays in one file on the student's own machine -- no
account, no upload.  Writes go to a temp file in the same folder and
are renamed over the original, so a crash mid-save cannot corrupt
the grade book.
"""
from __future__ import annotations

import csv
import io
import json
import os
import tempfile

from .models import Course, GradeBook, Semester


def save(book: GradeBook, path: str) -> None:
    folder = os.path.dirname(os.path.abspath(path))
    os.makedirs(folder, exist_ok=True)
    fd, tmp = tempfile.mkstemp(dir=folder, suffix=".tmp")
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as fh:
            json.dump(book.to_dict(), fh, indent=2, ensure_ascii=False)
            fh.write("\n")
        os.replace(tmp, path)
    except BaseException:
        if os.path.exists(tmp):
            os.unlink(tmp)
        raise


def load(path: str) -> GradeBook:
    with open(path, encoding="utf-8") as fh:
        return GradeBook.from_dict(json.load(fh))


CSV_FIELDS = ["semester", "code", "title", "credits", "marks", "letter",
              "repeat_of"]


def export_csv(book: GradeBook) -> str:
    out = io.StringIO()
    writer = csv.DictWriter(out, fieldnames=CSV_FIELDS)
    writer.writeheader()
    for sem in book.semesters:
        for c in sem.courses:
            writer.writerow({
                "semester": sem.name, "code": c.code, "title": c.title,
                "credits": c.credits,
                "marks": "" if c.marks is None else c.marks,
                "letter": c.letter or "", "repeat_of": c.repeat_of or ""})
    return out.getvalue()


def import_csv(text: str) -> list[Semester]:
    reader = csv.DictReader(io.StringIO(text))
    missing = [f for f in ("semester", "code", "credits")
               if f not in (reader.fieldnames or [])]
    if missing:
        raise ValueError(f"CSV missing columns: {', '.join(missing)}")
    semesters: dict[str, Semester] = {}
    order: list[str] = []
    for line, row in enumerate(reader, start=2):
        try:
            course = Course(
                code=row["code"], title=(row.get("title") or "").strip(),
                credits=float(row["credits"]),
                marks=(float(row["marks"]) if (row.get("marks") or "").strip()
                       else None),
                letter=(row.get("letter") or "").strip() or None,
                repeat_of=(row.get("repeat_of") or "").strip() or None)
        except (ValueError, TypeError) as exc:
            raise ValueError(f"CSV line {line}: {exc}") from exc
        name = (row["semester"] or "").strip() or "Semester"
        if name not in semesters:
            semesters[name] = Semester(name=name)
            order.append(name)
        semesters[name].courses.append(course)
    return [semesters[n] for n in order]


def render_transcript(book: GradeBook) -> str:
    scale = book.scale
    lines = ["SemesterScope transcript (unofficial estimate)",
             f"Student: {book.student or '-'}   "
             f"University: {book.university or '-'}",
             f"Scale: {book.scale_name}   Repeat rule: {book.repeat_rule}",
             ""]
    counted = {(id(c)) for _, c in book.counted_courses()}
    for sem in book.semesters:
        lines.append(f"== {sem.name} ==")
        lines.append(f"{'Code':<10} {'Title':<34} {'Cr':>4} {'Marks':>6} "
                     f"{'Grade':>6} {'QP':>7}")
        for c in sem.courses:
            mark = "-" if c.marks is None else f"{c.marks:g}"
            flag = "" if id(c) in counted else "  (not counted: repeat rule)"
            lines.append(
                f"{c.code:<10} {c.title[:34]:<34} {c.credits:>4g} "
                f"{mark:>6} {c.resolved_letter(scale):>6} "
                f"{c.quality_points(scale):>7.2f}{flag}")
        gpa = sem.gpa(scale)
        lines.append(f"Semester GPA: {'-' if gpa is None else f'{gpa:.2f}'}"
                     f"   Credits: {sem.totals(scale)[1]:g}")
        lines.append("")
    qp, cr = book.totals()
    cgpa = book.cgpa()
    lines.append(f"CGPA: {'-' if cgpa is None else f'{cgpa:.2f}'}  "
                 f"(quality points {qp:.2f} / counted credits {cr:g})")
    lines.append(f"Standing: {book.standing()}")
    lines.append("Estimate only -- your university's official result "
                 "is the authority.")
    return "\n".join(lines) + "\n"
