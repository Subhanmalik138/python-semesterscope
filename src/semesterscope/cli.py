"""SemesterScope command line.

  semesterscope init book.json --student "Ali" --scale pk-standard-4.0
  semesterscope add book.json --semester "Semester 1" --code CS101 \
      --title "Intro to Computing" --credits 3 --marks 82
  semesterscope show book.json [--json]
  semesterscope target book.json --target 3.5 --remaining-credits 60
  semesterscope final book.json --secured 41 --done-weight 60 \
      --final-weight 40 --want A
  semesterscope what-if book.json --course CS201:3:88 --course MA201:3:B+
  semesterscope transcript book.json [--out transcript.txt]
  semesterscope export-csv book.json / import-csv book.json courses.csv
  semesterscope scales
"""
from __future__ import annotations

import argparse
import json
import sys

from .models import Course, GradeBook, Semester
from .planner import (cgpa_trend, compare_scales, grade_distribution,
                      grade_sensitivity,
                      honors_check, marks_needed_in_final, plan_target,
                      repeat_advice, what_if)
from .scales import BUILTIN_SCALES
from .store import (backup_book, export_csv, import_csv, load,
                    render_markdown, render_transcript, save, verify_book)


def _emit(data, as_json: bool, text: str) -> None:
    print(json.dumps(data, indent=2) if as_json else text)


def _parse_course_spec(spec: str) -> Course:
    """CODE:CREDITS:MARKS_OR_LETTER, e.g. CS201:3:88 or MA201:3:B+"""
    parts = spec.split(":")
    if len(parts) != 3:
        raise ValueError(f"course spec {spec!r} must be CODE:CREDITS:GRADE")
    code, credits, grade = parts
    try:
        return Course(code=code, title="", credits=float(credits),
                      marks=float(grade))
    except ValueError:
        return Course(code=code, title="", credits=float(credits),
                      letter=grade)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        prog="semesterscope",
        description="Offline CGPA planner: credit-weighted CGPA, repeat "
                    "rules, target planning, final-exam marks estimator.")
    sub = parser.add_subparsers(dest="cmd", required=True)

    p = sub.add_parser("init", help="create a new grade book")
    p.add_argument("book")
    p.add_argument("--student", default="")
    p.add_argument("--university", default="")
    p.add_argument("--scale", default="pk-standard-4.0")
    p.add_argument("--repeat-rule", default="latest",
                   choices=["latest", "better", "both"])
    p.add_argument("--degree-credits", type=float,
                   help="total credits your degree requires, e.g. 130")

    p = sub.add_parser("settings", help="show or change book settings")
    p.add_argument("book")
    p.add_argument("--student")
    p.add_argument("--university")
    p.add_argument("--scale")
    p.add_argument("--repeat-rule", choices=["latest", "better", "both"])
    p.add_argument("--degree-credits", type=float)
    p.add_argument("--json", action="store_true")

    p = sub.add_parser("progress", help="degree progress: earned vs required")
    p.add_argument("book")
    p.add_argument("--json", action="store_true")

    p = sub.add_parser("add", help="add a course to a semester")
    p.add_argument("book")
    p.add_argument("--semester", required=True)
    p.add_argument("--code", required=True)
    p.add_argument("--title", default="")
    p.add_argument("--credits", type=float, required=True)
    p.add_argument("--marks", type=float)
    p.add_argument("--letter")
    p.add_argument("--repeat-of")

    p = sub.add_parser("show", help="semester GPAs + CGPA")
    p.add_argument("book")
    p.add_argument("--json", action="store_true")

    p = sub.add_parser("target", help="GPA needed to reach a target CGPA")
    p.add_argument("book")
    p.add_argument("--target", type=float, required=True)
    p.add_argument("--remaining-credits", type=float, required=True)
    p.add_argument("--json", action="store_true")

    p = sub.add_parser("final", help="marks needed in the final exam")
    p.add_argument("book")
    p.add_argument("--secured", type=float, required=True)
    p.add_argument("--done-weight", type=float, required=True)
    p.add_argument("--final-weight", type=float, required=True)
    p.add_argument("--want", required=True)
    p.add_argument("--json", action="store_true")

    p = sub.add_parser("what-if", help="projected CGPA for a planned semester")
    p.add_argument("book")
    p.add_argument("--semester", default="Planned semester")
    p.add_argument("--course", action="append", required=True,
                   help="CODE:CREDITS:MARKS_OR_LETTER (repeatable)")
    p.add_argument("--json", action="store_true")

    p = sub.add_parser("sensitivity", help="courses one band from a CGPA gain")
    p.add_argument("book")
    p.add_argument("--json", action="store_true")

    p = sub.add_parser("repeat-advice",
                       help="rank courses worth repeating by CGPA gain")
    p.add_argument("book")
    p.add_argument("--assume-marks", type=float, default=75,
                   help="marks you expect on the repeat (default 75)")
    p.add_argument("--json", action="store_true")

    p = sub.add_parser("transcript", help="printable transcript-style report")
    p.add_argument("book")
    p.add_argument("--out")

    p = sub.add_parser("verify", help="audit the book for data mistakes")
    p.add_argument("book")
    p.add_argument("--json", action="store_true")

    p = sub.add_parser("backup", help="timestamped copy of the book file")
    p.add_argument("book")

    p = sub.add_parser("export-md", help="Markdown transcript export")
    p.add_argument("book")
    p.add_argument("--out")

    p = sub.add_parser("export-csv")
    p.add_argument("book")
    p.add_argument("--out")

    p = sub.add_parser("import-csv")
    p.add_argument("book")
    p.add_argument("csv")

    p = sub.add_parser("compare-scales",
                       help="same transcript under every grading scale")
    p.add_argument("book")
    p.add_argument("--json", action="store_true")

    p = sub.add_parser("trend",
                       help="cumulative CGPA after each semester")
    p.add_argument("book")
    p.add_argument("--json", action="store_true")

    p = sub.add_parser("distribution",
                       help="counted credits by letter grade")
    p.add_argument("book")
    p.add_argument("--json", action="store_true")

    p = sub.add_parser("honors",
                       help="dean's-list semesters + distinction check")
    p.add_argument("book")
    p.add_argument("--deans-list-gpa", type=float, default=3.5)
    p.add_argument("--min-semester-credits", type=float, default=12)
    p.add_argument("--distinction-cgpa", type=float, default=3.7)
    p.add_argument("--json", action="store_true")

    sub.add_parser("scales", help="list built-in grading scales")

    args = parser.parse_args(argv)
    try:
        return _run(args)
    except (ValueError, FileNotFoundError, KeyError) as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 2


def _run(args) -> int:
    if args.cmd == "scales":
        for name, scale in BUILTIN_SCALES.items():
            bands = ", ".join(f"{b.letter}>={b.min_marks:g} ({b.points:g})"
                              for b in scale.bands)
            print(f"{name}\n  {scale.note}\n  {bands}")
        return 0

    if args.cmd == "init":
        book = GradeBook(student=args.student, university=args.university,
                         scale_name=args.scale, repeat_rule=args.repeat_rule,
                         degree_credits=args.degree_credits)
        _ = book.scale  # validate scale name now, not later
        save(book, args.book)
        print(f"created {args.book} (scale {args.scale}, "
              f"repeat rule {args.repeat_rule})")
        return 0

    book = load(args.book)

    if args.cmd == "settings":
        changed = False
        for attr, value in (("student", args.student),
                            ("university", args.university),
                            ("scale_name", args.scale),
                            ("repeat_rule", args.repeat_rule),
                            ("degree_credits", args.degree_credits)):
            if value is not None:
                setattr(book, attr, value)
                changed = True
        if book.degree_credits is not None and book.degree_credits <= 0:
            raise ValueError("degree_credits must be positive")
        _ = book.scale  # validate the (possibly new) scale before saving
        if changed:
            save(book, args.book)
        data = {"student": book.student, "university": book.university,
                "scale": book.scale_name, "repeat_rule": book.repeat_rule,
                "degree_credits": book.degree_credits}
        text = "\n".join(f"{k}: {v if v not in (None, '') else '-'}"
                         for k, v in data.items())
        _emit(data, args.json, text)
        return 0

    if args.cmd == "progress":
        data = book.progress()
        if data["degree_credits"]:
            text = (f"Earned {data['earned_credits']:g} of "
                    f"{data['degree_credits']:g} degree credits "
                    f"({data['percent_complete']:.0f}%), "
                    f"{data['remaining_credits']:g} remaining")
        else:
            text = (f"Earned {data['earned_credits']:g} credits; set your "
                    f"degree total with: settings {args.book} "
                    f"--degree-credits 130")
        if data["failed_credits"]:
            text += (f"\n{data['failed_credits']:g} counted credits are "
                     f"failed (F) -- in the CGPA, but not earned")
        _emit(data, args.json, text)
        return 0

    if args.cmd == "add":
        course = Course(code=args.code, title=args.title,
                        credits=args.credits, marks=args.marks,
                        letter=args.letter, repeat_of=args.repeat_of)
        course.points(book.scale)  # validate against the scale early
        for sem in book.semesters:
            if sem.name == args.semester:
                sem.courses.append(course)
                break
        else:
            book.semesters.append(Semester(name=args.semester,
                                           courses=[course]))
        save(book, args.book)
        cgpa = book.cgpa()
        print(f"added {course.code} to {args.semester}; "
              f"CGPA now {'-' if cgpa is None else f'{cgpa:.2f}'}")
        return 0

    if args.cmd == "show":
        scale = book.scale
        data = {"student": book.student, "scale": book.scale_name,
                "repeat_rule": book.repeat_rule,
                "semesters": [{"name": s.name, "gpa": s.gpa(scale),
                               "credits": s.totals(scale)[1],
                               "courses": len(s.courses)}
                              for s in book.semesters],
                "cgpa": book.cgpa(), "counted_credits": book.totals()[1],
                "quality_points": round(book.totals()[0], 2),
                "standing": book.standing()}
        lines = [f"{s['name']}: GPA "
                 f"{'-' if s['gpa'] is None else format(s['gpa'], '.2f')} "
                 f"({s['credits']:g} credits, {s['courses']} courses)"
                 for s in data["semesters"]]
        lines.append(f"CGPA: {'-' if data['cgpa'] is None else format(data['cgpa'], '.2f')} "
                      f"over {data['counted_credits']:g} counted credits")
        lines.append(f"Standing: {data['standing']}")
        _emit(data, args.json, "\n".join(lines))
        return 0

    if args.cmd == "target":
        plan = plan_target(book, args.target, args.remaining_credits)
        _emit({"current_cgpa": plan.current_cgpa,
               "current_credits": plan.current_credits,
               "target": plan.target,
               "remaining_credits": plan.remaining_credits,
               "needed_gpa": plan.needed_gpa, "feasible": plan.feasible,
               "verdict": plan.verdict}, args.json, plan.verdict)
        return 0 if plan.feasible else 1

    if args.cmd == "final":
        est = marks_needed_in_final(book.scale, args.secured,
                                    args.done_weight, args.final_weight,
                                    args.want)
        _emit({"secured": est.current_percent,
               "needed_in_final": est.needed_in_final,
               "final_weight": est.final_weight,
               "target_letter": est.target_letter,
               "reachable": est.reachable, "verdict": est.verdict},
              args.json, est.verdict)
        return 0 if est.reachable else 1

    if args.cmd == "what-if":
        courses = [_parse_course_spec(s) for s in args.course]
        result = what_if(book, args.semester, courses)
        fmt = lambda v: "-" if v is None else f"{v:.2f}"
        _emit(result, args.json,
              f"{args.semester}: GPA {fmt(result['semester_gpa'])}, "
              f"CGPA {fmt(result['cgpa_before'])} -> "
              f"{fmt(result['cgpa_after'])}")
        return 0

    if args.cmd == "sensitivity":
        rows = grade_sensitivity(book)
        text = "\n".join(
            f"{r['code']} ({r['semester']}): {r['marks']:g} = {r['letter']}, "
            f"{r['marks_to_next'] - r['marks']:g} marks short of "
            f"{r['next_letter']} (+{r['cgpa_gain']:.3f} CGPA)"
            for r in rows) or "no course is one band below a gain"
        _emit(rows, args.json, text)
        return 0

    if args.cmd == "repeat-advice":
        rows = repeat_advice(book, args.assume_marks)
        lines = [f"Repeat rule: {book.repeat_rule}; assuming "
                 f"{args.assume_marks:g} marks on the repeat"]
        for r in rows:
            flag = "worth it" if r["worth_it"] else "not worth it"
            lines.append(
                f"{r['code']} ({r['semester']}, {r['credits']:g} cr, "
                f"now {r['current_letter']}): CGPA "
                f"{r['cgpa_before']:.2f} -> {r['cgpa_after']:.2f} "
                f"({r['cgpa_gain']:+.3f}) -- {flag}")
        _emit(rows, args.json, "\n".join(lines) if rows
              else "no counted courses to repeat")
        return 0

    if args.cmd == "transcript":
        text = render_transcript(book)
        if args.out:
            with open(args.out, "w", encoding="utf-8") as fh:
                fh.write(text)
            print(f"wrote {args.out}")
        else:
            print(text, end="")
        return 0

    if args.cmd == "verify":
        issues = verify_book(book)
        text = "\n".join(f"{i['level']}: {i['message']}" for i in issues) \
            or "clean: no issues found"
        _emit(issues, args.json, text)
        return 1 if any(i["level"] == "error" for i in issues) else 0

    if args.cmd == "backup":
        print(f"backup written to {backup_book(args.book)}")
        return 0

    if args.cmd == "export-md":
        text = render_markdown(book)
        if args.out:
            with open(args.out, "w", encoding="utf-8") as fh:
                fh.write(text)
            print(f"wrote {args.out}")
        else:
            print(text, end="")
        return 0

    if args.cmd == "export-csv":
        text = export_csv(book)
        if args.out:
            with open(args.out, "w", encoding="utf-8") as fh:
                fh.write(text)
            print(f"wrote {args.out}")
        else:
            print(text, end="")
        return 0

    if args.cmd == "compare-scales":
        rows = compare_scales(book)
        lines = []
        for r in rows:
            mark = " (your scale)" if r["current"] else ""
            if r["error"]:
                lines.append(f"{r['scale']}{mark}: cannot compute -- "
                             f"{r['error']}")
            elif r["cgpa"] is None:
                lines.append(f"{r['scale']}{mark}: no courses yet")
            else:
                lines.append(f"{r['scale']}{mark}: CGPA {r['cgpa']:.2f} "
                             f"({r['delta']:+.2f} vs your scale)")
        _emit(rows, args.json, "\n".join(lines))
        return 0

    if args.cmd == "trend":
        data = cgpa_trend(book)
        fmt = lambda v: "-" if v is None else f"{v:.2f}"
        lines = []
        for r in data["rows"]:
            delta = ("" if r["cgpa_delta"] is None
                     else f" ({r['cgpa_delta']:+.2f})")
            lines.append(f"{r['semester']}: GPA {fmt(r['semester_gpa'])}, "
                         f"cumulative CGPA {fmt(r['cumulative_cgpa'])}"
                         f"{delta} over {r['counted_credits']:g} "
                         f"counted credits")
        if data["best_semester"]:
            lines.append(f"Best semester: {data['best_semester']['semester']} "
                         f"({data['best_semester']['semester_gpa']:.2f}); "
                         f"weakest: {data['worst_semester']['semester']} "
                         f"({data['worst_semester']['semester_gpa']:.2f}); "
                         f"trend {data['direction']}")
        _emit(data, args.json, "\n".join(lines) or "no semesters yet")
        return 0

    if args.cmd == "distribution":
        data = grade_distribution(book)
        lines = [f"{r['letter']}: {r['courses']} course(s), "
                 f"{r['credits']:g} credits "
                 f"({r['credit_share'] * 100:.0f}% of counted)"
                 for r in data["rows"]]
        if data["weighted_average_marks"] is not None:
            lines.append(f"Credit-weighted average marks: "
                         f"{data['weighted_average_marks']:.1f} "
                         f"(over {data['marks_credits']:g} credits "
                         f"entered with marks)")
        if data["letter_only_courses"]:
            lines.append(f"{data['letter_only_courses']} counted "
                         f"course(s) entered by letter only -- not in "
                         f"the marks average")
        _emit(data, args.json, "\n".join(lines) or "no counted courses yet")
        return 0

    if args.cmd == "honors":
        data = honors_check(book, args.deans_list_gpa,
                            args.min_semester_credits,
                            args.distinction_cgpa)
        lines = [f"Lines used: dean's list GPA >= "
                 f"{data['deans_list_gpa']:g} on >= "
                 f"{data['min_semester_credits']:g} credits with no F; "
                 f"distinction CGPA >= {data['distinction_cgpa']:g} "
                 f"(check your handbook -- these vary)"]
        for s in data["semesters"]:
            flag = " -- dean's list" if s["deans_list"] else ""
            if s["below_min_credits"] and not s["deans_list"]:
                flag += " (below credit minimum)"
            if s["has_f"]:
                flag += " (has an F)"
            gpa = "-" if s["gpa"] is None else f"{s['gpa']:.2f}"
            lines.append(f"{s['semester']}: GPA {gpa} on "
                         f"{s['credits']:g} credits{flag}")
        cgpa = "-" if data["cgpa"] is None else f"{data['cgpa']:.2f}"
        lines.append(f"CGPA {cgpa}: distinction "
                     f"{'yes' if data['distinction_now'] else 'not yet'}; "
                     f"standing: {data['standing']}")
        _emit(data, args.json, "\n".join(lines))
        return 0

    if args.cmd == "import-csv":
        with open(args.csv, encoding="utf-8") as fh:
            book.semesters.extend(import_csv(fh.read()))
        save(book, args.book)
        print(f"imported into {args.book}; CGPA "
              f"{'-' if book.cgpa() is None else format(book.cgpa(), '.2f')}")
        return 0

    return 2


if __name__ == "__main__":
    raise SystemExit(main())
