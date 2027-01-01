import json
import os
import sys
import tempfile
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "src"))

from semesterscope.cli import main
from semesterscope.models import Course, GradeBook, Semester
from semesterscope.planner import (cgpa_trend, compare_scales,
                                   grade_distribution, grade_sensitivity,
                                   honors_check, marks_needed_in_final,
                                   plan_target,
                                   repeat_advice, semesters_needed, what_if)
from semesterscope.scales import BUILTIN_SCALES, Scale, Band, get_scale
from semesterscope.store import (backup_book, export_csv, import_csv, load,
                                 render_markdown, render_transcript, save,
                                 verify_book)


def book_with(rule="latest", scale="pk-standard-4.0"):
    return GradeBook(student="Test", scale_name=scale, repeat_rule=rule,
                     semesters=[
                         Semester("Semester 1", [
                             Course("CS101", "Intro", 3, marks=82),   # A- 3.7
                             Course("MA101", "Calculus", 3, marks=71),  # B 3.0
                             Course("PH101", "Physics", 2, marks=64),  # C+ 2.3
                         ]),
                         Semester("Semester 2", [
                             Course("CS102", "OOP", 3, marks=88),     # A 4.0
                             Course("MA102", "Linear Algebra", 3, letter="B+"),
                         ]),
                     ])


class TestScales(unittest.TestCase):
    def test_marks_to_band(self):
        s = get_scale("pk-standard-4.0")
        self.assertEqual(s.from_marks(85).letter, "A")
        self.assertEqual(s.from_marks(84.9).letter, "A-")
        self.assertEqual(s.from_marks(0).letter, "F")
        self.assertEqual(s.from_marks(100).points, 4.0)

    def test_same_marks_different_university(self):
        # 72 marks: B (3.0) on standard, B- (2.7) on strict
        self.assertEqual(get_scale("pk-standard-4.0").from_marks(72).points, 3.0)
        self.assertEqual(get_scale("pk-strict-4.0").from_marks(72).points, 2.7)

    def test_letter_lookup_and_errors(self):
        s = get_scale("pk-standard-4.0")
        self.assertEqual(s.from_letter("b+").points, 3.3)
        with self.assertRaises(ValueError):
            s.from_letter("E")
        with self.assertRaises(ValueError):
            s.from_marks(101)
        with self.assertRaises(ValueError):
            get_scale("nope")

    def test_custom_scale_round_trip(self):
        custom = Scale("mine", bands=[Band(80, "A", 4.0), Band(0, "F", 0.0)])
        again = Scale.from_dict(custom.to_dict())
        self.assertEqual(again.from_marks(85).letter, "A")
        with self.assertRaises(ValueError):
            Scale("bad", bands=[Band(80, "A", 4.0), Band(70, "A", 3.0)])


class TestGpaMath(unittest.TestCase):
    def test_semester_gpa_credit_weighted(self):
        book = book_with()
        # (3.7*3 + 3.0*3 + 2.3*2) / 8 = 24.7/8
        self.assertAlmostEqual(book.semesters[0].gpa(book.scale), 24.7 / 8)

    def test_cgpa_is_not_average_of_gpas(self):
        book = book_with()
        qp, cr = book.totals()
        self.assertAlmostEqual(qp, 24.7 + 12.0 + 9.9)
        self.assertEqual(cr, 14)
        self.assertAlmostEqual(book.cgpa(), 46.6 / 14)
        naive = (book.semesters[0].gpa(book.scale)
                 + book.semesters[1].gpa(book.scale)) / 2
        self.assertNotAlmostEqual(book.cgpa(), naive, places=3)

    def test_empty_book(self):
        book = GradeBook()
        self.assertIsNone(book.cgpa())
        self.assertIn("no courses", book.standing())

    def test_course_validation(self):
        with self.assertRaises(ValueError):
            Course("X", "", 0, marks=50)
        with self.assertRaises(ValueError):
            Course("X", "", 3)
        with self.assertRaises(ValueError):
            GradeBook(repeat_rule="newest")


class TestRepeatRules(unittest.TestCase):
    def _book(self, rule):
        return GradeBook(repeat_rule=rule, semesters=[
            Semester("S1", [Course("CS101", "Intro", 3, marks=55),   # C- 1.7
                            Course("MA101", "Calc", 3, marks=90)]),  # A 4.0
            Semester("S3", [Course("CS101", "Intro (repeat)", 3, marks=78,
                                   repeat_of="CS101")]),             # B+ 3.3
        ])

    def test_latest_counts_new_attempt_only(self):
        book = self._book("latest")
        self.assertAlmostEqual(book.cgpa(), (12.0 + 9.9) / 6)

    def test_better_counts_higher_attempt(self):
        book = self._book("better")
        self.assertAlmostEqual(book.cgpa(), (12.0 + 9.9) / 6)
        worse_repeat = GradeBook(repeat_rule="better", semesters=[
            Semester("S1", [Course("CS101", "", 3, marks=90)]),
            Semester("S2", [Course("CS101", "", 3, marks=55,
                                   repeat_of="CS101")])])
        self.assertAlmostEqual(worse_repeat.cgpa(), 4.0)

    def test_both_counts_everything(self):
        book = self._book("both")
        self.assertAlmostEqual(book.cgpa(), (5.1 + 12.0 + 9.9) / 9)

    def test_same_code_without_repeat_of_still_grouped(self):
        book = GradeBook(repeat_rule="latest", semesters=[
            Semester("S1", [Course("CS101", "", 3, marks=55)]),
            Semester("S2", [Course("cs101", "", 3, marks=85)])])
        self.assertAlmostEqual(book.cgpa(), 4.0)


class TestPlanner(unittest.TestCase):
    def test_target_feasible(self):
        book = book_with()  # 46.6 QP / 14 cr = 3.329
        plan = plan_target(book, 3.5, 14)
        self.assertTrue(plan.feasible)
        self.assertAlmostEqual(plan.needed_gpa, (3.5 * 28 - 46.6) / 14)

    def test_target_unreachable(self):
        plan = plan_target(book_with(), 3.9, 6)
        self.assertFalse(plan.feasible)
        self.assertIn("not reachable", plan.verdict)

    def test_target_already_safe(self):
        plan = plan_target(book_with(), 2.0, 6)
        self.assertTrue(plan.feasible)
        self.assertLessEqual(plan.needed_gpa, 0)

    def test_target_validation(self):
        with self.assertRaises(ValueError):
            plan_target(book_with(), 4.5, 10)
        with self.assertRaises(ValueError):
            plan_target(book_with(), 3.5, 0)

    def test_semesters_needed(self):
        book = book_with()
        self.assertEqual(semesters_needed(book, 3.3, 15, 3.8), 0)
        self.assertIsNone(semesters_needed(book, 3.9, 15, 3.9))
        n = semesters_needed(book, 3.5, 14, 4.0)
        self.assertEqual(n, 1)  # one 4.0 semester of 14cr -> 3.66

    def test_final_estimator(self):
        scale = get_scale("pk-standard-4.0")
        est = marks_needed_in_final(scale, secured=41, done_weight=60,
                                    final_weight=40, target_letter="A")
        # needs 85 - 41 = 44 of only 40 final marks: honestly unreachable
        self.assertEqual(est.needed_in_final, 44)
        self.assertFalse(est.reachable)
        self.assertIn("unreachable", est.verdict)

    def test_final_estimator_reachable_and_secured(self):
        scale = get_scale("pk-standard-4.0")
        est = marks_needed_in_final(scale, 50, 60, 40, "A")
        self.assertTrue(est.reachable)
        self.assertEqual(est.needed_in_final, 35)
        done = marks_needed_in_final(scale, 58, 60, 40, "C")
        self.assertEqual(done.needed_in_final, 0.0)
        with self.assertRaises(ValueError):
            marks_needed_in_final(scale, 70, 60, 40, "A")
        with self.assertRaises(ValueError):
            marks_needed_in_final(scale, 10, 70, 40, "A")

    def test_what_if_does_not_mutate(self):
        book = book_with()
        before = book.cgpa()
        result = what_if(book, "Semester 3",
                         [Course("CS201", "", 3, marks=95),
                          Course("MA201", "", 3, letter="A")])
        self.assertAlmostEqual(result["semester_gpa"], 4.0)
        self.assertGreater(result["cgpa_after"], before)
        self.assertAlmostEqual(book.cgpa(), before)
        self.assertEqual(len(book.semesters), 2)

    def test_sensitivity_sorted(self):
        rows = grade_sensitivity(book_with())
        self.assertTrue(rows)
        gains = [r["cgpa_gain"] for r in rows]
        self.assertEqual(gains, sorted(gains, reverse=True))
        # CS101 at 82 is 3 marks short of A
        cs = [r for r in rows if r["code"] == "CS101"][0]
        self.assertEqual(cs["next_letter"], "A")
        self.assertEqual(cs["marks_to_next"], 85)


class TestStore(unittest.TestCase):
    def test_save_load_round_trip_atomic(self):
        book = book_with()
        with tempfile.TemporaryDirectory() as tmp:
            path = os.path.join(tmp, "sub", "book.json")
            save(book, path)
            loaded = load(path)
            self.assertAlmostEqual(loaded.cgpa(), book.cgpa())
            self.assertEqual(os.listdir(os.path.dirname(path)), ["book.json"])

    def test_csv_round_trip(self):
        book = book_with()
        semesters = import_csv(export_csv(book))
        clone = GradeBook(semesters=semesters)
        self.assertAlmostEqual(clone.cgpa(), book.cgpa())

    def test_csv_errors(self):
        with self.assertRaises(ValueError):
            import_csv("code,credits\nCS101,3\n")
        with self.assertRaises(ValueError):
            import_csv("semester,code,credits,marks\nS1,CS101,x,50\n")

    def test_transcript_marks_uncounted_repeat(self):
        book = GradeBook(repeat_rule="latest", semesters=[
            Semester("S1", [Course("CS101", "Intro", 3, marks=55)]),
            Semester("S2", [Course("CS101", "Intro", 3, marks=85,
                                   repeat_of="CS101")])])
        text = render_transcript(book)
        self.assertIn("not counted", text)
        self.assertIn("CGPA: 4.00", text)
        self.assertIn("unofficial", text)


class TestCli(unittest.TestCase):
    def test_end_to_end(self):
        with tempfile.TemporaryDirectory() as tmp:
            book = os.path.join(tmp, "book.json")
            self.assertEqual(main(["init", book, "--student", "Ali"]), 0)
            self.assertEqual(main(["add", book, "--semester", "Semester 1",
                                   "--code", "CS101", "--title", "Intro",
                                   "--credits", "3", "--marks", "82"]), 0)
            self.assertEqual(main(["show", book]), 0)
            self.assertEqual(main(["show", book, "--json"]), 0)
            self.assertEqual(main(["target", book, "--target", "3.8",
                                   "--remaining-credits", "30"]), 0)
            self.assertEqual(main(["final", book, "--secured", "50",
                                   "--done-weight", "60",
                                   "--final-weight", "40",
                                   "--want", "A"]), 0)
            self.assertEqual(main(["what-if", book, "--course", "CS201:3:88",
                                   "--course", "MA201:3:B+"]), 0)
            self.assertEqual(main(["sensitivity", book]), 0)
            self.assertEqual(main(["transcript", book]), 0)
            self.assertEqual(main(["export-csv", book]), 0)
            self.assertEqual(main(["scales"]), 0)
            with open(book) as fh:
                data = json.load(fh)
            self.assertEqual(data["student"], "Ali")

    def test_cli_errors_return_2(self):
        with tempfile.TemporaryDirectory() as tmp:
            book = os.path.join(tmp, "book.json")
            self.assertEqual(main(["init", book, "--scale", "nope"]), 2)
            self.assertEqual(main(["show", os.path.join(tmp, "x.json")]), 2)


class TestProgressAndSettings(unittest.TestCase):
    def book(self):
        return GradeBook(degree_credits=130, semesters=[
            Semester("Semester 1", [Course("CS101", "Intro", 3, marks=82),
                                    Course("MA101", "Calc", 3, marks=40)]),
            Semester("Semester 2", [Course("CS102", "DS", 4, marks=88)])])

    def test_failed_credits_not_earned(self):
        p = self.book().progress()
        self.assertEqual(p["earned_credits"], 7)      # 3 + 4, F earns 0
        self.assertEqual(p["failed_credits"], 3)
        self.assertEqual(p["remaining_credits"], 123)
        self.assertAlmostEqual(p["percent_complete"], 7 / 130 * 100)

    def test_progress_without_degree_total(self):
        p = GradeBook(semesters=[Semester("S1", [
            Course("CS101", "", 3, marks=90)])]).progress()
        self.assertIsNone(p["remaining_credits"])
        self.assertEqual(p["earned_credits"], 3)

    def test_degree_credits_round_trip_and_validation(self):
        book = GradeBook.from_dict(self.book().to_dict())
        self.assertEqual(book.degree_credits, 130)
        with self.assertRaises(ValueError):
            GradeBook(degree_credits=0)

    def test_settings_cli_updates_and_validates(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = os.path.join(tmp, "book.json")
            self.assertEqual(main(["init", path, "--degree-credits",
                                   "124"]), 0)
            self.assertEqual(main(["settings", path, "--repeat-rule",
                                   "better"]), 0)
            self.assertEqual(main(["settings", path, "--scale", "nope"]), 2)
            self.assertEqual(main(["progress", path]), 0)
            saved = load(path)
            self.assertEqual(saved.repeat_rule, "better")
            self.assertEqual(saved.degree_credits, 124)


class TestRepeatAdvice(unittest.TestCase):
    def book(self, rule):
        return GradeBook(repeat_rule=rule, semesters=[
            Semester("Semester 1", [Course("CS101", "Intro", 3, marks=88),
                                    Course("MA101", "Calc", 3, marks=52)])])

    def test_failed_course_ranks_first_under_latest(self):
        rows = repeat_advice(self.book("latest"), assume_marks=75)
        self.assertEqual(rows[0]["code"], "MA101")
        self.assertTrue(rows[0]["worth_it"])
        # Repeating the A course at 75 under 'latest' replaces the A:
        self.assertLess(rows[-1]["cgpa_gain"], 0)

    def test_better_rule_never_hurts(self):
        rows = repeat_advice(self.book("better"), assume_marks=60)
        self.assertTrue(all(r["cgpa_gain"] >= 0 for r in rows))

    def test_both_rule_gain_is_diluted(self):
        latest = repeat_advice(self.book("latest"), 75)[0]["cgpa_gain"]
        both = [r for r in repeat_advice(self.book("both"), 75)
                if r["code"] == "MA101"][0]["cgpa_gain"]
        self.assertLess(both, latest)

    def test_advice_does_not_mutate_book_and_validates_marks(self):
        book = self.book("latest")
        repeat_advice(book, 75)
        self.assertEqual(len(book.semesters), 1)
        with self.assertRaises(ValueError):
            repeat_advice(book, 140)


class TestVerifyBackupMarkdown(unittest.TestCase):
    def test_verify_catches_student_data_mistakes(self):
        book = GradeBook(semesters=[
            Semester("Semester 1", [
                Course("CS101", "Intro", 3, marks=82, letter="C"),
                Course("CS101", "Intro again", 3, marks=90),
                Course("MA101", "Calc", 30, letter="Z")]),
            Semester("Semester 2", [
                Course("PH101", "Physics", 3, marks=70,
                       repeat_of="PH100")]),
            Semester("Semester 3", [])])
        issues = verify_book(book)
        levels = [i["level"] for i in issues]
        self.assertIn("error", levels)      # duplicate + unknown letter
        text = " ".join(i["message"] for i in issues)
        self.assertIn("appears twice", text)
        self.assertIn("marks win", text)    # 82 = A-, letter says C
        self.assertIn("unusually high", text)
        self.assertIn("not found", text)    # repeat_of PH100 missing
        self.assertIn("empty semester", text)

    def test_verify_clean_book_and_cli_exit_codes(self):
        book = GradeBook(semesters=[Semester("S1", [
            Course("CS101", "Intro", 3, marks=82)])])
        self.assertEqual(verify_book(book), [])
        with tempfile.TemporaryDirectory() as tmp:
            path = os.path.join(tmp, "book.json")
            save(book, path)
            self.assertEqual(main(["verify", path]), 0)
            self.assertEqual(main(["backup", path]), 0)
            self.assertEqual(main(["export-md", path]), 0)
            backups = [f for f in os.listdir(tmp) if ".bak-" in f]
            self.assertEqual(len(backups), 1)
            self.assertEqual(load(os.path.join(tmp, backups[0])).cgpa(),
                             book.cgpa())

    def test_markdown_export_has_tables_and_cgpa(self):
        book = GradeBook(student="Ali", semesters=[Semester("S1", [
            Course("CS101", "Intro | CS", 3, marks=82)])])
        md = render_markdown(book)
        self.assertIn("| CS101 | Intro / CS | 3 | 82 | A- | yes |", md)
        self.assertIn("**CGPA: 3.70**", md)


class TestCompareScales(unittest.TestCase):
    def test_same_marks_different_cgpa_per_scale(self):
        book = GradeBook(semesters=[Semester("S1", [
            Course("CS101", "Intro", 3, marks=82),
            Course("MA101", "Calc", 3, marks=72)])])
        rows = {r["scale"]: r for r in compare_scales(book)}
        self.assertTrue(rows["pk-standard-4.0"]["current"])
        self.assertEqual(rows["pk-standard-4.0"]["delta"], 0)
        # Stricter scale can only lower (or keep) the same marks:
        self.assertLess(rows["pk-strict-4.0"]["cgpa"],
                        rows["pk-standard-4.0"]["cgpa"])
        self.assertLess(rows["pk-strict-4.0"]["delta"], 0)

    def test_unresolvable_letter_reported_not_hidden(self):
        # D+ exists on letter-4.0 but not on the pk scales.
        book = GradeBook(scale_name="letter-4.0", semesters=[
            Semester("S1", [Course("CS101", "Intro", 3, letter="D+")])])
        rows = {r["scale"]: r for r in compare_scales(book)}
        self.assertIsNotNone(rows["pk-standard-4.0"]["error"])
        self.assertIsNone(rows["letter-4.0"]["error"])


class TestTrend(unittest.TestCase):
    def test_cumulative_cgpa_and_direction(self):
        data = cgpa_trend(book_with())
        self.assertEqual(len(data["rows"]), 2)
        first, second = data["rows"]
        self.assertIsNone(first["cgpa_delta"])
        self.assertAlmostEqual(second["cumulative_cgpa"],
                               book_with().cgpa())
        self.assertAlmostEqual(
            second["cgpa_delta"],
            second["cumulative_cgpa"] - first["cumulative_cgpa"])
        self.assertEqual(data["best_semester"]["semester"], "Semester 2")
        self.assertEqual(data["worst_semester"]["semester"], "Semester 1")
        self.assertEqual(data["direction"], "rising")

    def test_repeat_does_not_rewrite_history(self):
        # F in S1, repeated with an A in S2 under 'latest': the S1
        # cumulative point still shows the F as it stood then.
        book = GradeBook(semesters=[
            Semester("S1", [Course("CS101", "Intro", 3, marks=40)]),
            Semester("S2", [Course("CS101", "Intro", 3, marks=90,
                                   repeat_of="CS101")])])
        data = cgpa_trend(book)
        self.assertEqual(data["rows"][0]["cumulative_cgpa"], 0.0)
        self.assertEqual(data["rows"][1]["cumulative_cgpa"], 4.0)
        self.assertEqual(data["rows"][1]["counted_credits"], 3)

    def test_empty_book_trend(self):
        data = cgpa_trend(GradeBook())
        self.assertEqual(data["rows"], [])
        self.assertIsNone(data["best_semester"])
        self.assertEqual(data["direction"], "flat")


class TestDistribution(unittest.TestCase):
    def test_credits_by_letter_and_weighted_marks(self):
        data = grade_distribution(book_with())
        rows = {r["letter"]: r for r in data["rows"]}
        self.assertEqual(rows["A"]["credits"], 3)      # CS102, 88 marks
        self.assertEqual(rows["B+"]["courses"], 1)     # letter-only MA102
        self.assertAlmostEqual(sum(r["credit_share"] for r in data["rows"]),
                               1.0)
        # Weighted marks excludes the letter-only course:
        # (82*3 + 71*3 + 64*2 + 88*3) / 11
        self.assertAlmostEqual(data["weighted_average_marks"],
                               (82 * 3 + 71 * 3 + 64 * 2 + 88 * 3) / 11)
        self.assertEqual(data["letter_only_courses"], 1)

    def test_replaced_repeat_not_counted(self):
        book = GradeBook(semesters=[
            Semester("S1", [Course("CS101", "Intro", 3, marks=40)]),
            Semester("S2", [Course("CS101", "Intro", 3, marks=90,
                                   repeat_of="CS101")])])
        data = grade_distribution(book)
        self.assertEqual([r["letter"] for r in data["rows"]], ["A"])
        self.assertEqual(data["counted_credits"], 3)

    def test_empty_book_distribution(self):
        data = grade_distribution(GradeBook())
        self.assertEqual(data["rows"], [])
        self.assertIsNone(data["weighted_average_marks"])


class TestHonors(unittest.TestCase):
    def test_deans_list_needs_gpa_credits_and_no_f(self):
        strong = [Course(f"CS10{i}", "x", 3, marks=88) for i in range(4)]
        book = GradeBook(semesters=[
            Semester("Full load", strong),                      # A = 4.0
            Semester("Light load", strong[:2]),                 # 6 credits
            Semester("With F", strong[:3] + [
                Course("MA101", "x", 3, marks=30)]),            # GPA 3.0
        ])
        data = honors_check(book)
        self.assertEqual(data["deans_list_semesters"], ["Full load"])
        by_name = {s["semester"]: s for s in data["semesters"]}
        self.assertTrue(by_name["Light load"]["below_min_credits"])
        self.assertTrue(by_name["With F"]["has_f"])
        self.assertFalse(by_name["With F"]["deans_list"])

    def test_thresholds_are_parameters_and_validated(self):
        data = honors_check(book_with(), deans_list_gpa=3.0,
                            min_semester_credits=0, distinction_cgpa=3.0)
        self.assertIn("Semester 2", data["deans_list_semesters"])
        self.assertTrue(data["distinction_now"])
        with self.assertRaises(ValueError):
            honors_check(book_with(), deans_list_gpa=4.5)
        with self.assertRaises(ValueError):
            honors_check(book_with(), min_semester_credits=-1)


if __name__ == "__main__":
    unittest.main()
