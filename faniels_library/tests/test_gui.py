"""GUI tests: drive the real Tkinter widgets and observe the results.

The tests need a display.  On a headless Linux machine run them with
``xvfb-run -a python -m unittest discover -s tests``; without any
display they are skipped automatically instead of failing.

Pop-up dialogs are replaced by :class:`FakeDialogs`, which records what
would have been shown, so no test ever blocks waiting for a click.
"""

import os
import tempfile
import tkinter as tk
import unittest

from helpers import TODAY, build_fixture, make_isbn

from faniels_library import config
from faniels_library.controller import LibraryController
from faniels_library.gui import BarChart, Dialogs, LibraryApp, RED
from faniels_library.library import Library
from faniels_library.storage import CsvStorage


class FakeDialogs:
    """Records pop-ups instead of showing them."""

    def __init__(self):
        """Start with no calls and 'yes' as the confirm answer."""
        self.calls = []
        self.confirm_answer = True

    def info(self, title, message):
        """Record an information pop-up."""
        self.calls.append(("info", title, message))

    def warning(self, title, message):
        """Record a warning pop-up."""
        self.calls.append(("warning", title, message))

    def error(self, title, message):
        """Record an error pop-up."""
        self.calls.append(("error", title, message))

    def confirm(self, title, message):
        """Record a question and return the preset answer."""
        self.calls.append(("confirm", title, message))
        return self.confirm_answer

    def kinds(self):
        """Return just the kinds of pop-up shown, in order."""
        return [call[0] for call in self.calls]

    def last_message(self):
        """Return the text of the most recent pop-up."""
        return self.calls[-1][2]


class GuiTestCase(unittest.TestCase):
    """Creates a window over the fixture scenario for every test."""

    def setUp(self):
        """Open the app (or skip when no display exists)."""
        try:
            self.root = tk.Tk()
        except tk.TclError:
            self.skipTest("no graphical display available")
        self.addCleanup(self.root.destroy)
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.library = Library(CsvStorage(self.temp.name))
        build_fixture(self.library)
        self.controller = LibraryController(self.library,
                                            clock=lambda: TODAY)
        self.dialogs = FakeDialogs()
        self.app = LibraryApp(self.root, self.controller, self.dialogs)
        self.root.update()

    # -- small helpers -------------------------------------------------
    @staticmethod
    def ids(tree):
        """Return the item ids currently shown in a tree."""
        return list(tree.get_children())

    @staticmethod
    def cells(tree, iid):
        """Return a row's cell texts as strings."""
        return tuple(str(v) for v in tree.item(iid, "values"))

    def select(self, tree, iid):
        """Select a row programmatically."""
        tree.selection_set(iid)
        self.root.update()


class TestStructure(GuiTestCase):
    """The window is built correctly."""

    def test_title_and_tabs(self):
        """Window title and the five tabs exist."""
        self.assertEqual(self.root.title(), config.LIBRARY_NAME)
        names = [self.app.notebook.tab(i, "text").strip()
                 for i in range(len(self.app.notebook.tabs()))]
        self.assertEqual(names, ["Dashboard", "Books", "Members",
                                 "Circulation", "Reports"])

    def test_default_dialogs_class_is_used_when_none_given(self):
        """Without an injected fake the real wrapper is used."""
        root = tk.Tk()
        self.addCleanup(root.destroy)
        app = LibraryApp(root, self.controller)
        self.assertIsInstance(app.dialogs, Dialogs)

    def test_dashboard_cards_show_live_values(self):
        """Overdue and fines cards are red because there are alerts."""
        self.assertEqual(self.app.stat_labels["titles"].cget("text"), "3")
        self.assertEqual(self.app.stat_labels["overdue"].cget("text"), "1")
        self.assertEqual(self.app.stat_labels["fines"].cget("text"),
                         "3,00 €")
        self.assertEqual(str(self.app.stat_labels["fines"].cget("fg")), RED)

    def test_overdue_list_on_dashboard(self):
        """Dashboard lists the one overdue loan with its fine."""
        row = self.cells(self.app.overdue_tree,
                         self.ids(self.app.overdue_tree)[0])
        self.assertEqual(row[0], "Die Verwandlung")
        self.assertEqual(row[3], "3,00 €")

    def test_tab_change_refreshes_data(self):
        """Changes made outside the GUI appear when a tab is opened."""
        self.library.add_book("Draussen", "X", make_isbn(60), "Roman", 1)
        self.app.notebook.select(1)
        self.root.update()
        self.assertEqual(len(self.ids(self.app.book_tree)), 4)


class TestBooksTab(GuiTestCase):
    """Searching, adding, archiving, deleting and editing books."""

    def fill_form(self, title="Neues Buch", author="Autor",
                  isbn=None, genre="Roman", copies="2"):
        """Type a book into the add-form."""
        values = self.app.form_vars
        values["title"].set(title)
        values["author"].set(author)
        values["isbn"].set(isbn or make_isbn(70))
        values["genre"].set(genre)
        values["copies"].set(copies)

    def test_initial_rows(self):
        """All three active books are listed with availability."""
        self.assertEqual(self.ids(self.app.book_tree),
                         ["B001", "B002", "B003"])
        self.assertEqual(self.cells(self.app.book_tree, "B001")[5],
                         "2 / 3")

    def test_add_book_success(self):
        """A valid book appears, the form clears, status is updated."""
        self.fill_form()
        self.app.add_book()
        self.assertIn("B004", self.ids(self.app.book_tree))
        self.assertEqual(self.app.form_vars["title"].get(), "")
        self.assertEqual(self.app.form_vars["copies"].get(), "1")
        self.assertIn("Added 'Neues Buch'", self.app.status.get())
        self.assertEqual(self.dialogs.calls, [])

    def test_add_book_with_bad_isbn_checksum(self):
        """A warning is shown and the user's input is kept."""
        self.fill_form(isbn="9780132350885")
        self.app.add_book()
        self.assertEqual(self.dialogs.kinds(), ["warning"])
        self.assertIn("check digit", self.dialogs.last_message())
        self.assertEqual(self.app.form_vars["title"].get(), "Neues Buch")
        self.assertEqual(len(self.ids(self.app.book_tree)), 3)

    def test_add_book_with_bad_copies(self):
        """Non-numeric copies are refused with a message."""
        self.fill_form(copies="many")
        self.app.add_book()
        self.assertEqual(self.dialogs.kinds(), ["warning"])
        self.assertIn("whole number", self.dialogs.last_message())

    def test_search_filters_rows(self):
        """Typing in the search box narrows the table."""
        self.app.book_search.set("kafka")
        self.app.refresh_books()
        self.assertEqual(self.ids(self.app.book_tree), ["B001"])
        self.app.clear_book_search()
        self.assertEqual(len(self.ids(self.app.book_tree)), 3)

    def test_available_only_filter(self):
        """Momo (single copy, on loan) disappears."""
        self.app.book_available_only.set(True)
        self.app.refresh_books()
        self.assertNotIn("B002", self.ids(self.app.book_tree))

    def test_archive_hides_then_show_archived_reveals(self):
        """Archived books can be shown again via the checkbox."""
        self.select(self.app.book_tree, "B003")
        self.app.toggle_book_archive()
        self.assertNotIn("B003", self.ids(self.app.book_tree))
        self.app.book_show_archived.set(True)
        self.app.refresh_books()
        self.assertEqual(self.cells(self.app.book_tree, "B003")[6],
                         "Archived")
        self.assertIn("archived", self.app.book_tree.item("B003", "tags"))

    def test_restore_archived_book(self):
        """The same button restores an archived book."""
        self.select(self.app.book_tree, "B003")
        self.app.toggle_book_archive()
        self.app.book_show_archived.set(True)
        self.app.refresh_books()
        self.select(self.app.book_tree, "B003")
        self.app.toggle_book_archive()
        self.app.book_show_archived.set(False)
        self.app.refresh_books()
        self.assertIn("B003", self.ids(self.app.book_tree))

    def test_archiving_book_on_loan_is_refused(self):
        """Momo is out; the warning explains why."""
        self.select(self.app.book_tree, "B002")
        self.app.toggle_book_archive()
        self.assertEqual(self.dialogs.kinds(), ["warning"])
        self.assertIn("on loan", self.dialogs.last_message())
        self.assertIn("B002", self.ids(self.app.book_tree))

    def test_delete_unused_book_after_confirmation(self):
        """A never-borrowed book is removed when the user agrees."""
        self.select(self.app.book_tree, "B003")
        self.app.delete_book()
        self.assertEqual(self.dialogs.kinds(), ["confirm"])
        self.assertNotIn("B003", self.ids(self.app.book_tree))

    def test_delete_cancelled_keeps_book(self):
        """Answering 'no' changes nothing."""
        self.dialogs.confirm_answer = False
        self.select(self.app.book_tree, "B003")
        self.app.delete_book()
        self.assertIn("B003", self.ids(self.app.book_tree))

    def test_delete_book_with_history_is_refused(self):
        """Referential integrity protection reaches the user."""
        self.select(self.app.book_tree, "B001")
        self.app.delete_book()
        self.assertEqual(self.dialogs.kinds(), ["confirm", "warning"])
        self.assertIn("Archive it instead", self.dialogs.last_message())
        self.assertIn("B001", self.ids(self.app.book_tree))

    def test_selection_survives_refresh(self):
        """A selected row stays selected after the table reloads."""
        self.select(self.app.book_tree, "B001")
        self.app.refresh_all()
        self.assertEqual(self.app.book_tree.selection(), ("B001",))

    def test_selection_dropped_when_row_disappears(self):
        """Archiving the selected row leaves nothing selected."""
        self.select(self.app.book_tree, "B003")
        self.app.toggle_book_archive()
        self.assertEqual(self.app.book_tree.selection(), ())

    def test_actions_without_selection_show_hint(self):
        """Archive, delete and update all ask for a selection."""
        self.app.toggle_book_archive()
        self.app.delete_book()
        self.app.update_copies()
        self.assertEqual(self.dialogs.kinds(), ["info"] * 3)
        self.assertIn("select a book", self.dialogs.last_message().lower())

    def test_update_copies_valid_and_invalid(self):
        """Valid totals update the row; out-of-range totals warn."""
        self.select(self.app.book_tree, "B001")
        self.app.copies_edit.set("5")
        self.app.update_copies()
        self.assertEqual(self.cells(self.app.book_tree, "B001")[5],
                         "4 / 5")
        self.app.copies_edit.set("99")
        self.app.update_copies()
        self.assertEqual(self.dialogs.kinds(), ["warning"])

    def test_cannot_reduce_copies_below_loans_via_gui(self):
        """Library has 1 of 3 on loan, a total of 0 is not allowed."""
        self.select(self.app.book_tree, "B001")
        self.app.copies_edit.set("0")
        self.app.update_copies()
        self.assertEqual(self.dialogs.kinds(), ["warning"])


class TestMembersTab(GuiTestCase):
    """Registering, archiving and deleting members."""

    def test_register_member(self):
        """Valid input adds a row and clears the form."""
        values = self.app.form_vars
        values["m_name"].set("Dora Koch")
        values["m_email"].set("dora@example.de")
        values["m_phone"].set("+49 30 7654321")
        self.app.register_member()
        self.assertIn("M004", self.ids(self.app.member_tree))
        self.assertEqual(values["m_name"].get(), "")

    def test_register_with_invalid_email_and_duplicate(self):
        """Bad and duplicate e-mails each produce a warning."""
        values = self.app.form_vars
        values["m_name"].set("X")
        values["m_phone"].set("+49 30 7654321")
        values["m_email"].set("not-an-email")
        self.app.register_member()
        values["m_email"].set("anna@example.de")
        self.app.register_member()
        self.assertEqual(self.dialogs.kinds(), ["warning", "warning"])
        self.assertIn("already belongs", self.dialogs.last_message())

    def test_member_search(self):
        """Search matches names."""
        self.app.member_search.set("wagner")
        self.app.refresh_members()
        self.assertEqual(self.ids(self.app.member_tree), ["M003"])

    def test_archive_and_show_archived(self):
        """Cleo (history only) can be archived and shown on demand."""
        self.select(self.app.member_tree, "M003")
        self.app.toggle_member_archive()
        self.assertNotIn("M003", self.ids(self.app.member_tree))
        self.app.member_show_archived.set(True)
        self.app.refresh_members()
        self.assertEqual(self.cells(self.app.member_tree, "M003")[6],
                         "Archived")

    def test_cannot_archive_member_with_open_loan(self):
        """Ben still holds Momo."""
        self.select(self.app.member_tree, "M002")
        self.app.toggle_member_archive()
        self.assertEqual(self.dialogs.kinds(), ["warning"])

    def test_delete_member_with_history_refused(self):
        """Cleo has history, so deletion is blocked after confirming."""
        self.select(self.app.member_tree, "M003")
        self.app.delete_member()
        self.assertEqual(self.dialogs.kinds(), ["confirm", "warning"])
        self.assertIn("M003", self.ids(self.app.member_tree))

    def test_books_held_column(self):
        """Anna holds one book."""
        self.assertEqual(self.cells(self.app.member_tree, "M001")[5], "1")

    def test_no_selection_hint(self):
        """Archive and delete need a selected member."""
        self.app.toggle_member_archive()
        self.app.delete_member()
        self.assertEqual(self.dialogs.kinds(), ["info", "info"])


class TestCirculationTab(GuiTestCase):
    """Lending, returning and the loan filters."""

    def choose(self, member_id, book_id):
        """Pick a member and a book in the combo boxes."""
        member = [x for x in self.controller.member_choices()
                  if x.startswith(member_id)][0]
        book = [x for x in self.controller.book_choices()
                if x.startswith(book_id)][0]
        self.app.member_combo.set(member)
        self.app.book_combo.set(book)

    def test_lend_book(self):
        """A loan row appears, the book box clears, status is shown."""
        self.choose("M003", "B003")
        self.app.lend_book()
        self.assertIn("L0004", self.ids(self.app.loan_tree))
        self.assertEqual(self.app.book_combo.get(), "")
        self.assertIn("Loan L0004 created", self.app.status.get())
        self.assertEqual(self.dialogs.calls, [])

    def test_lend_without_choices(self):
        """Missing selections trigger an info message only."""
        self.app.lend_book()
        self.assertEqual(self.dialogs.kinds(), ["info"])
        self.assertEqual(len(self.library.loans), 3)

    def test_lend_to_member_with_overdue_book(self):
        """The overdue rule is explained in a warning."""
        self.choose("M001", "B003")
        self.app.lend_book()
        self.assertEqual(self.dialogs.kinds(), ["warning"])
        self.assertIn("overdue", self.dialogs.last_message())
        self.assertEqual(len(self.library.loans), 3)

    def test_archived_records_not_offered_in_combos(self):
        """Archived books and members disappear from the drop-downs."""
        self.controller.toggle_book_archive("B003")
        self.controller.toggle_member_archive("M003")
        self.app.refresh_all()
        self.assertFalse(any(v.startswith("B003")
                             for v in self.app.book_combo["values"]))
        self.assertFalse(any(v.startswith("M003")
                             for v in self.app.member_combo["values"]))

    def test_return_late_shows_fine_popup(self):
        """Returning Anna's overdue book mentions 3,00 EUR."""
        self.select(self.app.loan_tree, "L0002")
        self.app.return_book()
        self.assertEqual(self.dialogs.kinds(), ["info"])
        self.assertIn("3,00 €", self.dialogs.last_message())
        self.assertNotIn("L0002", self.ids(self.app.loan_tree))

    def test_return_on_time_has_no_popup(self):
        """On-time returns only update the status bar."""
        self.select(self.app.loan_tree, "L0003")
        self.app.return_book()
        self.assertEqual(self.dialogs.calls, [])
        self.assertIn("No fine", self.app.status.get())

    def test_return_without_selection(self):
        """A hint is shown when nothing is selected."""
        self.app.return_book()
        self.assertEqual(self.dialogs.kinds(), ["info"])

    def test_filters(self):
        """On loan / overdue / history show different loans."""
        self.app.loan_filter.set("overdue")
        self.app.refresh_loans()
        self.assertEqual(self.ids(self.app.loan_tree), ["L0002"])
        self.assertIn("overdue", self.app.loan_tree.item("L0002", "tags"))
        self.app.loan_filter.set("all")
        self.app.refresh_loans()
        self.assertEqual(len(self.ids(self.app.loan_tree)), 3)
        self.assertIn("returned", self.app.loan_tree.item("L0001", "tags"))

    def test_header_click_sorts_dates_chronologically(self):
        """Sorting the 'Borrowed' column uses real date order."""
        self.app.loan_filter.set("all")
        self.app.refresh_loans()
        LibraryApp.sort_tree(self.app.loan_tree, "borrowed")
        self.assertEqual(self.ids(self.app.loan_tree),
                         ["L0001", "L0002", "L0003"])

    def test_header_click_sorts_money_numerically(self):
        """Sorting 'Fine' puts rows with fines before placeholders."""
        self.app.loan_filter.set("all")
        self.app.refresh_loans()
        LibraryApp.sort_tree(self.app.loan_tree, "fine")
        self.assertEqual(self.ids(self.app.loan_tree)[0], "L0002")


class TestReportsTab(GuiTestCase):
    """The analytics tab and report export."""

    def test_summary_cards(self):
        """Six summary figures are filled in, in German format."""
        texts = {self.app.summary_labels[i][1].cget("text"):
                 self.app.summary_labels[i][0].cget("text")
                 for i in range(6)}
        self.assertEqual(texts["Fines outstanding"], "3,00 €")
        self.assertEqual(texts["Loans in total"], "3")

    def test_rankings_and_charts_populated(self):
        """Most borrowed book is B001; trend has six months."""
        self.assertEqual(self.ids(self.app.top_books_tree)[0], "B001")
        self.assertEqual(len(self.app.trend_chart.points),
                         config.TREND_MONTHS)
        self.assertEqual(self.app.genre_loans_chart.points[0][0],
                         "Klassiker")

    def test_reports_update_after_new_loan(self):
        """The ranking changes after more activity."""
        self.controller.lend("M003 | Cleo", "B003 | Unused")
        self.app.refresh_all()
        titles = [self.cells(self.app.top_books_tree, i)[1]
                  for i in self.ids(self.app.top_books_tree)]
        self.assertIn("Unused", titles)

    def test_export_reports_creates_files_and_informs_user(self):
        """Five CSV files are written and the user is told."""
        self.app.export_reports()
        self.assertEqual(self.dialogs.kinds(), ["info"])
        written = [n for n in os.listdir(self.temp.name)
                   if n.startswith("report_")]
        self.assertEqual(len(written), 5)


class TestRobustness(GuiTestCase):
    """The window survives programming errors and odd data."""

    def test_unexpected_exception_is_shown_not_raised(self):
        """A bug inside an action produces an error pop-up."""
        result = self.app.perform(lambda: 1 / 0)
        self.assertIsNone(result)
        self.assertEqual(self.dialogs.kinds(), ["error"])
        self.assertIn("division", self.dialogs.last_message())
        self.assertIn("Unexpected", self.app.status.get())

    def test_failed_disk_write_is_reported_and_rolled_back(self):
        """A save failure shows a warning and the table is unchanged."""
        from unittest import mock
        from faniels_library.exceptions import StorageError
        values = self.app.form_vars
        values["title"].set("Neu")
        values["author"].set("A")
        values["isbn"].set(make_isbn(80))
        values["genre"].set("G")
        with mock.patch.object(self.library.storage, "save_all",
                               side_effect=StorageError("disk full")):
            self.app.add_book()
        self.assertEqual(self.dialogs.kinds(), ["warning"])
        self.assertIn("disk full", self.dialogs.last_message())
        self.assertEqual(len(self.ids(self.app.book_tree)), 3)

    def test_empty_library_renders(self):
        """A brand-new empty library shows no rows and no errors."""
        empty = Library(CsvStorage(os.path.join(self.temp.name, "empty")))
        root = tk.Tk()
        self.addCleanup(root.destroy)
        app = LibraryApp(root, LibraryController(
            empty, clock=lambda: TODAY), self.dialogs)
        root.update()
        self.assertEqual(self.ids(app.book_tree), [])
        self.assertEqual(self.ids(app.loan_tree), [])
        self.assertEqual(app.stat_labels["titles"].cget("text"), "0")
        self.assertEqual(self.dialogs.calls, [])


class TestBarChart(GuiTestCase):
    """The hand-drawn chart widget."""

    def make_chart(self, vertical):
        """Create a chart on a fresh canvas."""
        canvas = tk.Canvas(self.root, width=400, height=200)
        canvas.pack()
        self.root.update()
        return BarChart(canvas, vertical=vertical)

    def test_draws_a_bar_per_point(self):
        """Each point yields one rectangle in either orientation."""
        for vertical in (False, True):
            chart = self.make_chart(vertical)
            chart.set_points([("a", 3), ("b", 0), ("c", 7)])
            rects = [i for i in chart.canvas.find_all()
                     if chart.canvas.type(i) == "rectangle"]
            self.assertEqual(len(rects), 3)

    def test_empty_data_shows_placeholder(self):
        """No data shows a friendly message rather than blank space."""
        chart = self.make_chart(False)
        chart.set_points([])
        texts = [chart.canvas.itemcget(i, "text")
                 for i in chart.canvas.find_all()]
        self.assertEqual(texts, ["No data yet."])

    def test_all_zero_values_do_not_crash(self):
        """A chart of only zeros avoids division by zero."""
        chart = self.make_chart(True)
        chart.set_points([("a", 0), ("b", 0)])
        self.assertTrue(chart.canvas.find_all())


if __name__ == "__main__":
    unittest.main()
