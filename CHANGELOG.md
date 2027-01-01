# Changelog

## 1.2.0 — 2027-01-01
- `trend`: cumulative CGPA after each semester as it stood at the
  time (later repeats do not rewrite history), best/weakest
  semester, rising/falling/flat direction
- `distribution`: counted credits by letter grade with credit share,
  credit-weighted average marks over marks-entered courses only,
  letter-only courses reported separately
- `honors`: dean's-list semesters (GPA + minimum load + no F) and
  distinction standing with configurable thresholds, always
  restated in the report
- README: FAQ + honest-limits finish; demo image refreshed with
  real trend/distribution output

## 1.1.0 — 2027-01-01
- Degree progress: earned vs required credits (failed credits are in
  the CGPA but not earned), plus a `settings` command to change
  student/university/scale/repeat rule/degree total after `init`
- Repeat advisor: ranks counted courses by CGPA gain if repeated at
  assumed marks, under your own repeat rule (repeating can hurt
  under `latest`, and the report says so)
- `verify` audit for data mistakes (duplicate codes, marks/letter
  mismatches, dangling repeat links), timestamped `backup`, and
  Markdown transcript export (`export-md`)
- `compare-scales`: the same transcript under every grading scale,
  for transfer students checking what their marks are worth elsewhere

## 1.0.0 — 2027-01-01
- Credit-weighted SGPA/CGPA with per-university editable grade scales
- Repeat-course rules: latest / better / both
- Target planner, final-exam marks estimator, what-if semesters,
  grade-sensitivity report
- Transcript export, CSV import/export, --json reporting, atomic saves
