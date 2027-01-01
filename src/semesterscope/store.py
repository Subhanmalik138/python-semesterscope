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


def verify_book(book: GradeBook) -> list[dict]:
    """Audit a grade book for data mistakes students actually make:
    duplicate codes in one semester, marks/letter mismatches, repeat
    links pointing nowhere, letters the scale does not know.  Returns
    issues as {level: error|warning|info, message}; empty = clean."""
    issues: list[dict] = []

    def add(level, message):
        issues.append({"level": level, "message": message})

    scale = book.scale
    seen_codes: set[str] = set()
    total_courses = 0
    for sem in book.semesters:
        if not sem.courses:
            add("warning", f"{sem.name}: empty semester")
        in_semester: set[str] = set()
        for c in sem.courses:
            total_courses += 1
            if c.code in in_semester:
                add("error", f"{sem.name}: {c.code} appears twice in the "
                             f"same semester")
            in_semester.add(c.code)
            if c.marks is not None and not (0 <= c.marks <= 100):
                add("error", f"{sem.name} {c.code}: marks {c.marks:g} "
                             f"outside 0-100")
            if c.letter:
                try:
                    letter_band = scale.from_letter(c.letter)
                except ValueError:
                    add("error", f"{sem.name} {c.code}: letter {c.letter!r} "
                                 f"not in scale {book.scale_name!r}")
                    letter_band = None
                if (letter_band and c.marks is not None
                        and 0 <= c.marks <= 100
                        and scale.from_marks(c.marks).letter
                        != letter_band.letter):
                    add("warning",
                        f"{sem.name} {c.code}: marks {c.marks:g} = "
                        f"{scale.from_marks(c.marks).letter} on this scale, "
                        f"but letter says {letter_band.letter} "
                        f"(marks win)")
            if c.credits > 6:
                add("warning", f"{sem.name} {c.code}: {c.credits:g} credits "
                               f"is unusually high -- typo?")
            if c.repeat_of and c.repeat_of not in seen_codes:
                add("warning", f"{sem.name} {c.code}: repeat_of "
                               f"{c.repeat_of} not found in earlier "
                               f"semesters")
            elif c.code in seen_codes and not c.repeat_of:
                add("info", f"{sem.name} {c.code}: same code as an earlier "
                            f"semester -- treated as a repeat by the "
                            f"{book.repeat_rule!r} rule")
            seen_codes.add(c.code)
    if total_courses == 0:
        add("warning", "no courses yet")
    if book.degree_credits:
        earned = book.progress()["earned_credits"]
        if earned > book.degree_credits:
            add("warning", f"earned {earned:g} credits exceeds the degree "
                           f"total {book.degree_credits:g}")
    return issues


def backup_book(path: str) -> str:
    """Timestamped copy next to the book; never overwrites a backup."""
    import datetime
    import shutil
    stamp = datetime.datetime.now().strftime("%Y%m%d-%H%M%S")
    base, ext = os.path.splitext(path)
    dest = f"{base}.bak-{stamp}{ext or '.json'}"
    counter = 1
    while os.path.exists(dest):
        counter += 1
        dest = f"{base}.bak-{stamp}-{counter}{ext or '.json'}"
    shutil.copyfile(path, dest)
    return dest


def render_markdown(book: GradeBook) -> str:
    """Shareable Markdown transcript (paste into notes/GitHub/WhatsApp
    docs).  Same numbers as the text transcript, estimate labelled."""
    scale = book.scale
    counted = {id(c) for _, c in book.counted_courses()}
    lines = ["# SemesterScope transcript (unofficial estimate)", "",
             f"- **Student:** {book.student or '-'}",
             f"- **University:** {book.university or '-'}",
             f"- **Scale:** {book.scale_name} · "
             f"**Repeat rule:** {book.repeat_rule}", ""]
    for sem in book.semesters:
        lines += [f"## {sem.name}", "",
                  "| Code | Title | Credits | Marks | Grade | Counted |",
                  "|---|---|---:|---:|---|---|"]
        for c in sem.courses:
            mark = "-" if c.marks is None else f"{c.marks:g}"
            lines.append(
                f"| {c.code} | {c.title.replace('|', '/')} | "
                f"{c.credits:g} | {mark} | {c.resolved_letter(scale)} | "
                f"{'yes' if id(c) in counted else 'no (repeat rule)'} |")
        gpa = sem.gpa(scale)
        lines += ["", f"Semester GPA: "
                      f"{'-' if gpa is None else f'{gpa:.2f}'}", ""]
    qp, cr = book.totals()
    cgpa = book.cgpa()
    lines += [f"**CGPA: {'-' if cgpa is None else f'{cgpa:.2f}'}** "
              f"(quality points {qp:.2f} / counted credits {cr:g})",
              f"Standing: {book.standing()}", "",
              "_Estimate only -- your university's official result is "
              "the authority._", ""]
    return "\n".join(lines)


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
