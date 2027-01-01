# SemesterScope — Offline CGPA Calculator & Target Planner for Pakistani University Students

![SemesterScope terminal demo: semester GPAs, credit-weighted CGPA, target plan and grade sensitivity](demo.png)

Most students compute their CGPA wrong: they average their semester GPAs.
CGPA is **total quality points ÷ total credit hours** — a 3.15 in an
11-credit semester and a 3.33 in a 9-credit semester do not average to
3.24. Add per-university grade scales (the same 72 marks can be a B at
one institution and a B− at another) and repeat-course rules that differ
by university, and a generic online calculator quietly gives you a
number your transcript will not match.

SemesterScope is a small offline Python tool that keeps your whole degree
in one local JSON file and answers the questions students actually ask:
What is my real CGPA? What GPA do I need in the remaining semesters to
finish at 3.60? How many marks do I need in this final? Which course was
2 marks away from lifting my CGPA?

## Features

- **Credit-weighted SGPA/CGPA** from quality points — never an average of averages
- **Per-university grade scales as editable data** (`pk-standard-4.0`,
  `pk-strict-4.0`, `letter-4.0` built in; add your own scale in the JSON)
- **Repeat-course rules**: `latest` (UET Lahore / FAST style), `better`
  (PU / NUST style), or `both` — uncounted attempts are flagged, not hidden
- **Target planner**: average GPA needed over remaining credits, with an
  honest "not reachable" verdict and best-possible finish
- **Final-exam marks estimator**: "I have 44 of the 60 non-final marks —
  what do I need in the final for an A?" (including "already secured")
- **What-if semesters**: projected CGPA for a planned semester, without
  touching your saved book
- **Grade sensitivity**: which counted courses sit one band below a CGPA
  gain, and by how many marks
- **Degree progress**: earned vs required credits — a counted F sits in
  your CGPA but earns nothing toward the degree, and the report shows
  that gap; change scale/repeat rule/degree total any time with
  `settings`
- **Repeat advisor**: which courses are worth repeating, ranked by CGPA
  gain at the marks you expect — under your own repeat rule, including
  the honest "repeating this can hurt you" case under `latest`
- **Scale comparison**: the same transcript under every grading scale,
  for transfer students checking what their marks are worth elsewhere
- **Verify + backup**: an audit for data mistakes (duplicate codes,
  marks/letter mismatches, dangling repeat links) and timestamped
  backups that never overwrite each other
- **CGPA trend**: cumulative CGPA after each semester as it stood at
  the time (a later repeat does not rewrite history), best/weakest
  semester, rising/falling direction
- **Grade distribution**: counted credits by letter grade and the
  credit-weighted average marks (letter-only courses reported
  separately, never guessed into a marks figure)
- **Honors check**: dean's-list semesters and distinction standing
  with your university's own thresholds (`--deans-list-gpa`,
  `--min-semester-credits`, `--distinction-cgpa`) — the lines used
  are always restated, because they vary
- **Transcript-style report** (text and Markdown), CSV import/export,
  `--json` on every reporting command, atomic saves (a crash mid-write
  cannot corrupt your grade book)
- **Fully offline**: no account, no upload, zero dependencies

## Install

```bash
git clone https://github.com/Subhanmalik138/python-semesterscope
cd python-semesterscope
pip install .          # or just use PYTHONPATH=src python3 -m semesterscope
```

Requires Python 3.10+. No third-party packages.

## Usage

```bash
semesterscope init book.json --student "Ali" --university "UET Lahore" \
    --scale pk-standard-4.0 --repeat-rule latest

semesterscope add book.json --semester "Semester 1" --code CS101 \
    --title "Intro to Computing" --credits 3 --marks 82
semesterscope add book.json --semester "Semester 1" --code MA101 \
    --title "Calculus I" --credits 3 --letter B+

semesterscope show book.json
# Semester 1: GPA 3.50 (6 credits, 2 courses)
# CGPA: 3.50 over 6 counted credits

semesterscope target book.json --target 3.6 --remaining-credits 45
semesterscope final book.json --secured 44 --done-weight 60 \
    --final-weight 40 --want A
semesterscope what-if book.json --course CS201:3:88 --course MA201:3:B+
semesterscope sensitivity book.json
semesterscope settings book.json --degree-credits 130
semesterscope progress book.json
semesterscope repeat-advice book.json --assume-marks 75
semesterscope compare-scales book.json
semesterscope trend book.json
semesterscope distribution book.json
semesterscope honors book.json --deans-list-gpa 3.5 --min-semester-credits 12
semesterscope verify book.json
semesterscope backup book.json
semesterscope transcript book.json --out transcript.txt
semesterscope export-md book.json --out transcript.md
semesterscope export-csv book.json --out courses.csv
semesterscope scales
```

A worked example book lives in `examples/example-book.json` (3 semesters,
one repeated course, CGPA 3.41 over 23 counted credits).

### Your university's scale

Built-in scales are common patterns, labelled as estimates. If your
handbook differs, add a `custom_scales` entry to your book JSON with
your own bands and set `"scale"` to its name — no code change needed.

## FAQ

**Why is my CGPA different from the average of my semester GPAs?**
Because semesters carry different credit loads. Quality points are
summed first, then divided by total counted credits.

**My university counts the better repeat attempt. What do I set?**
`--repeat-rule better` at `init` (or edit `repeat_rule` in the JSON).
`latest` is the default; `both` counts every attempt.

**Can I enter letter grades instead of marks?**
Yes — `--letter B+`. Marks are preferred where you have them, because
the sensitivity report needs them.

**My university's dean's-list line is different. Can I change it?**
Yes — `honors --deans-list-gpa 3.3 --min-semester-credits 9
--distinction-cgpa 3.5`. The defaults (3.5 / 12 credits / 3.7) are
common patterns, not official rules.

**Is my data uploaded anywhere?**
No. Everything is one JSON file on your machine.

## Honest limits

- Built-in scales are **estimates of common patterns**, not official
  tables for any named university. Verify against your handbook; the
  official result from your university is the authority.
- The final-exam estimator assumes your secured marks and weights are
  exact and that no grace marks, scaling, or relative grading apply.
- Standing and honors labels use common 2.0 / 3.5 / 3.7 lines by
  default; pass your institution's thresholds to `honors` if they
  differ.
- No portal scraping or LMS integration — you enter courses yourself
  (CSV import helps if you keep a spreadsheet).

## Tests

```bash
python3 -m unittest discover -s tests   # 48 tests
```

## License

MIT — see [LICENSE](LICENSE).
