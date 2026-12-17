"""Controller tests: no GUI toolkit involved at all."""

import csv
import os
import unittest

from helpers import TODAY, LibraryTestCase, build_fixture, make_isbn

from faniels_library import config
from faniels_library.controller import ActionResult, LibraryController
from faniels_library.library import Library


class ControllerCase(LibraryTestCase):
    """Base: controller over the fixture scenario with a fixed clock."""

    def setUp(self):
        """Build the fixture on a fresh library."""
        super().setUp()
        self.library = Library(self.storage)
        build_fixture(self.library)
        self.controller = LibraryController(self.library,
                                            clock=lambda: TODAY)


class TestActionResult(unittest.TestCase):
    """The small result object used by every action."""

    def test_truthiness_and_factories(self):
        """success is truthy, failure is falsy."""
        ok = ActionResult.success("done", 5)
        bad = ActionResult.failure("nope")
        self.assertTrue(ok)
        self.assertFalse(bad)
        self.assertEqual((ok.message, ok.data), ("done", 5))
        self.assertIsNone(bad.data)

    def test_repr_mentions_state(self):
        """repr is useful when debugging."""
        self.assertIn("ok=False", repr(ActionResult.failure("x")))


class TestParseChoice(unittest.TestCase):
    """Turning drop-down labels into ids."""

    def test_parsing(self):
        """Label, bare id and padded text all work."""
        parse = LibraryController.parse_choice
        self.assertEqual(parse("B001 | Die Verwandlung"), "B001")
        self.assertEqual(parse("  M002  "), "M002")
        self.assertEqual(parse("B003"), "B003")

    def test_empty_choice_rejected(self):
        """Nothing selected is a validation error."""
        from faniels_library.exceptions import ValidationError
        for value in ("", None, "   ", " | title only"):
            with self.assertRaises(ValidationError, msg=value):
                LibraryController.parse_choice(value)


class TestBookActions(ControllerCase):
    """Book-related actions and rows."""

    def test_add_book_success_and_failure_messages(self):
        """Messages are ready to display."""
        ok = self.controller.add_book("Neu", "Autor", make_isbn(50),
                                      "Roman", "2")
        self.assertTrue(ok)
        self.assertIn("Added 'Neu'", ok.message)
        bad = self.controller.add_book("Neu", "Autor", "123", "Roman", "2")
        self.assertFalse(bad)
        self.assertIn("ISBN", bad.message)

    def test_book_rows_tags_and_text(self):
        """Archived and fully-lent books are tagged for styling."""
        self.controller.toggle_book_archive("B003")
        rows = {r.iid: r for r in self.controller.book_rows(
            include_archived=True)}
        self.assertEqual(rows["B003"].tags, ("archived",))
        self.assertEqual(rows["B002"].tags, ("unavailable",))
        self.assertEqual(rows["B001"].values[5], "2 / 3")
        self.assertEqual(rows["B003"].values[6], "Archived")
        self.assertNotIn("B003", [r.iid for r in
                                  self.controller.book_rows()])

    def test_toggle_archive_cycle_and_blocked_cases(self):
        """Archive, restore, and refusal while on loan."""
        first = self.controller.toggle_book_archive("B003")
        self.assertIn("archived", first.message)
        second = self.controller.toggle_book_archive("B003")
        self.assertIn("active", second.message)
        blocked = self.controller.toggle_book_archive("B002")
        self.assertFalse(blocked)
        self.assertIn("on loan", blocked.message)

    def test_delete_rules(self):
        """Used books are protected; unused ones can go."""
        refused = self.controller.delete_book("B001")
        self.assertFalse(refused)
        self.assertIn("Archive it instead", refused.message)
        self.assertTrue(self.controller.delete_book("B003"))

    def test_update_copies(self):
        """Reducing below the on-loan count is refused with a message."""
        self.assertTrue(self.controller.update_copies("B001", "5"))
        refused = self.controller.update_copies("B001", "0")
        self.assertFalse(refused)

    def test_unknown_ids_become_failures_not_crashes(self):
        """A missing record yields a failed result."""
        for result in (self.controller.delete_book("B999"),
                       self.controller.toggle_member_archive("M999"),
                       self.controller.return_loan("L9999")):
            self.assertFalse(result)


class TestMemberActions(ControllerCase):
    """Member rows and actions."""

    def test_rows_show_held_books_and_german_date(self):
        """Books held and join date appear as text."""
        rows = {r.iid: r for r in self.controller.member_rows()}
        self.assertEqual(rows["M001"].values[5], 1)
        self.assertRegex(rows["M001"].values[4], r"^\d{2}\.\d{2}\.\d{4}$")

    def test_register_and_validation(self):
        """Valid input registers; invalid e-mail is a failed result."""
        self.assertTrue(self.controller.register_member(
            "Dora Koch", "dora@example.de", "+49 30 7654321"))
        bad = self.controller.register_member("X", "bad", "+49 30 7654321")
        self.assertFalse(bad)

    def test_archive_hides_member_from_choices(self):
        """Archived members cannot be picked for new loans."""
        self.controller.toggle_member_archive("M003")
        self.assertFalse(any(label.startswith("M003")
                             for label in self.controller.member_choices()))

    def test_delete_member_with_history_refused(self):
        """Members with history must be archived."""
        self.assertFalse(self.controller.delete_member("M003"))


class TestCirculationActions(ControllerCase):
    """Lending and returning through the controller."""

    def test_lend_success_message_has_german_due_date(self):
        """Message includes the due date in dd.mm.yyyy format."""
        result = self.controller.lend("M003 | Cleo", "B003 | Unused")
        self.assertTrue(result)
        self.assertIn("23.12.2026", result.message)   # TODAY + 28 days

    def test_lend_without_selection(self):
        """Empty labels produce a friendly failure."""
        result = self.controller.lend("", "B003 | x")
        self.assertFalse(result)
        self.assertIn("selection", result.message)

    def test_lend_to_overdue_member_refused(self):
        """Anna is overdue; the rule message reaches the user."""
        result = self.controller.lend("M001 | Anna", "B003 | Unused")
        self.assertFalse(result)
        self.assertIn("overdue", result.message)

    def test_return_late_reports_fine_in_euro(self):
        """The fine is part of the message and in the data payload."""
        result = self.controller.return_loan("L0002")
        self.assertTrue(result)
        self.assertEqual(result.data, 300)
        self.assertIn("3,00 €", result.message)

    def test_return_on_time_has_no_fine(self):
        """On-time returns say so."""
        result = self.controller.return_loan("L0003")
        self.assertEqual(result.data, 0)
        self.assertIn("No fine", result.message)

    def test_loan_rows_filters_and_styling(self):
        """Active/overdue/all filters and row tags."""
        self.assertEqual(len(self.controller.loan_rows("active")), 2)
        overdue = self.controller.loan_rows("overdue")
        self.assertEqual([r.iid for r in overdue], ["L0002"])
        self.assertEqual(overdue[0].tags, ("overdue",))
        self.assertEqual(overdue[0].values[6], "Overdue 12d")
        self.assertEqual(overdue[0].values[7], "3,00 €")
        history = self.controller.loan_rows("all")
        self.assertEqual(len(history), 3)
        returned = [r for r in history if r.iid == "L0001"][0]
        self.assertEqual(returned.tags, ("returned",))

    def test_invalid_loan_filter(self):
        """Programming errors are not silently ignored."""
        with self.assertRaises(ValueError):
            self.controller.loan_rows("nonsense")

    def test_clock_controls_overdue_calculation(self):
        """A later clock makes the same loan more overdue."""
        later = LibraryController(
            self.library, clock=lambda: TODAY.replace(day=26))
        self.assertEqual(later.loan_rows("overdue")[0].values[6],
                         "Overdue 13d")


class TestDashboardAndReports(ControllerCase):
    """Dashboard cards and report data in display form."""

    def test_cards(self):
        """Counts, alert flags and euro formatting."""
        cards = {k: (text, alert) for k, _, text, alert in
                 self.controller.dashboard_cards()}
        self.assertEqual(cards["titles"], ("3", False))
        self.assertEqual(cards["overdue"], ("1", True))
        self.assertEqual(cards["fines"], ("3,00 €", True))

    def test_cards_without_alerts_when_clean(self):
        """No overdue loans means no red alert."""
        self.library.return_book("L0002", TODAY)
        cards = {k: alert for k, _, _, alert in
                 self.controller.dashboard_cards()}
        self.assertFalse(cards["overdue"])

    def test_archive_note_counts(self):
        """The note explains archived counts."""
        self.controller.toggle_book_archive("B003")
        self.assertIn("Archived titles: 1", self.controller.archive_note())

    def test_trend_and_genre_points(self):
        """German month labels and the right number of points."""
        points = self.controller.trend_points()
        self.assertEqual(len(points), config.TREND_MONTHS)
        self.assertEqual(points[-1][0], "Nov 2026")
        self.assertEqual(self.controller.genre_loan_points()[0][0],
                         "Klassiker")

    def test_top_rows_are_ranked(self):
        """Rank numbers start at 1."""
        rows = self.controller.top_book_rows()
        self.assertEqual(rows[0].values[0], 1)
        self.assertEqual(rows[0].values[1], "Die Verwandlung")
        self.assertEqual(self.controller.top_member_rows()[0].values[0], 1)

    def test_summary_lines_are_formatted(self):
        """Euro and percent formatting in the summary strip."""
        lines = dict(self.controller.summary_lines())
        self.assertEqual(lines["Fines outstanding"], "3,00 €")
        self.assertEqual(lines["Returned late"], "0 %")
        self.assertEqual(lines["Average loan length"], "10.0 days")
        self.assertEqual(lines["Titles never borrowed"], "1")

    def test_export_reports_writes_five_files(self):
        """All reports are written with dated names and headers."""
        result = self.controller.export_reports()
        self.assertTrue(result)
        self.assertEqual(len(result.data), 5)
        for path in result.data:
            self.assertTrue(os.path.isfile(path))
            self.assertIn("2026-11-25", path)
        with open(result.data[0], newline="", encoding="utf-8") as fh:
            rows = list(csv.DictReader(fh))
        self.assertEqual(rows[0]["fine_cents"], "300")

    def test_export_failure_is_a_failed_result(self):
        """An unwritable folder does not crash the controller."""
        blocker = os.path.join(self.temp.name, "file")
        with open(blocker, "w") as handle:
            handle.write("x")
        self.library.storage.data_dir = blocker
        self.assertFalse(self.controller.export_reports())


if __name__ == "__main__":
    unittest.main()
