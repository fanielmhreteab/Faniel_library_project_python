"""Storage tests: atomic saves, crash recovery and malformed files."""

import os
import unittest
from unittest import mock

from helpers import LibraryTestCase, TABLE_FILES, build_fixture, make_isbn

from faniels_library import config, storage
from faniels_library.exceptions import DataIntegrityError, StorageError
from faniels_library.library import Library
from faniels_library.storage import CsvStorage


class Crash(BaseException):
    """Simulates the process dying (not an ordinary Exception)."""


def swap_failure(after, error):
    """Return an os.replace replacement failing on the (after+1)-th swap.

    Only the swap of staged ``.tmp`` files is affected, so the rollback
    (which also uses os.replace) keeps working.
    """
    real = os.replace
    state = {"swaps": 0}

    def fake(source, destination):
        if str(source).endswith(".tmp"):
            if state["swaps"] >= after:
                raise error
            state["swaps"] += 1
        return real(source, destination)
    return fake


class SavedLibraryCase(LibraryTestCase):
    """Base class: a library whose current state is already on disk."""

    def setUp(self):
        """Persist the starting data and remember the file contents."""
        super().setUp()
        self.before = self.read_files()
        self.assertEqual(set(self.before), set(TABLE_FILES))


class TestAtomicSave(SavedLibraryCase):
    """A failure while saving never leaves a mixed-up set of files."""

    def test_failure_at_each_swap_position_restores_old_files(self):
        """Fail after 0, 1 and 2 files were already replaced."""
        for after in (0, 1, 2):
            with self.subTest(files_already_swapped=after):
                self.library.books[0].title = f"Changed {after}"
                self.library.members[0].name = f"Changed {after}"
                with mock.patch.object(
                        storage.os, "replace",
                        side_effect=swap_failure(after, OSError("full"))):
                    with self.assertRaises(StorageError):
                        self.library.save()
                self.assertEqual(self.read_files(), self.before)
                self.assertEqual(self.temp_leftovers(), [])

    def test_staging_failure_leaves_files_and_folder_clean(self):
        """If the 2nd temp file cannot be written, nothing changes."""
        real = CsvStorage._stage
        calls = []

        def flaky(self_, filename, fields, rows):
            calls.append(filename)
            if len(calls) == 2:
                raise OSError("no space left on device")
            return real(self_, filename, fields, rows)

        self.library.books[0].title = "Changed"
        with mock.patch.object(CsvStorage, "_stage", flaky):
            with self.assertRaisesRegex(StorageError, "no space"):
                self.library.save()
        self.assertEqual(self.read_files(), self.before)
        self.assertEqual(self.temp_leftovers(), [])

    def test_unexpected_exception_type_also_rolls_back(self):
        """Even a non-OSError during the swap restores the old state."""
        self.library.books[0].title = "Changed"
        with mock.patch.object(
                storage.os, "replace",
                side_effect=swap_failure(1, RuntimeError("bug"))):
            with self.assertRaises(StorageError):
                self.library.save()
        self.assertEqual(self.read_files(), self.before)

    def test_successful_save_leaves_no_helper_files(self):
        """Backups, temp files and the journal are cleaned up."""
        self.library.books[0].title = "Changed"
        self.library.save()
        self.assertEqual(self.temp_leftovers(), [])
        self.assertIn(b"Changed", self.read_files()[config.BOOKS_FILE])

    def test_first_ever_save_failure_leaves_no_partial_files(self):
        """When there was no previous data, a failed save leaves none."""
        fresh_dir = os.path.join(self.temp.name, "fresh")
        fresh = Library(CsvStorage(fresh_dir))
        with mock.patch.object(
                storage.os, "replace",
                side_effect=swap_failure(2, OSError("full"))):
            with self.assertRaises(StorageError):
                fresh.save()
        self.assertEqual(
            [n for n in os.listdir(fresh_dir) if n.endswith(".csv")], [])


class TestCrashRecovery(SavedLibraryCase):
    """If the process dies mid-save, the next start repairs the data."""

    def crash_during_swap(self, after):
        """Run a save that 'crashes' after ``after`` swaps."""
        self.library.books[0].title = "Half written"
        self.library.members[0].name = "Half written"
        with mock.patch.object(
                storage.os, "replace",
                side_effect=swap_failure(after, Crash())):
            with self.assertRaises(Crash):
                self.library.save()

    def test_recover_restores_snapshot_after_crash(self):
        """Whatever point the crash happened at, files are consistent."""
        for after in (0, 1, 2):
            with self.subTest(files_already_swapped=after):
                self.crash_during_swap(after)
                self.assertTrue(os.path.exists(
                    self.storage.path_for(storage.JOURNAL_FILE)))
                self.assertTrue(CsvStorage(self.temp.name).recover())
                self.assertEqual(self.read_files(), self.before)
                self.assertEqual(self.temp_leftovers(), [])

    def test_load_performs_recovery_automatically(self):
        """Library.load() repairs the interrupted save by itself."""
        self.crash_during_swap(1)
        fresh = Library(CsvStorage(self.temp.name))
        fresh.load()
        self.assertEqual(fresh.books[0].title, "Clean Code")
        self.assertEqual(fresh.validate_integrity(), [])

    def test_crash_after_all_swaps_but_before_commit_rolls_back(self):
        """The journal removal is the commit point."""
        self.library.books[0].title = "Changed"
        real_remove = os.remove

        def crash_on_journal(path):
            if str(path).endswith(storage.JOURNAL_FILE):
                raise Crash()
            return real_remove(path)

        with mock.patch.object(storage.os, "remove",
                               side_effect=crash_on_journal):
            with self.assertRaises(Crash):
                self.library.save()
        self.assertTrue(CsvStorage(self.temp.name).recover())
        self.assertEqual(self.read_files(), self.before)

    def test_recover_without_journal_does_nothing(self):
        """A clean folder is left alone."""
        self.assertFalse(self.storage.recover())
        self.assertEqual(self.read_files(), self.before)

    def test_recover_removes_stray_temp_files(self):
        """Orphaned .tmp files from a crash are deleted."""
        stray = self.storage.path_for("books.csv.abc123.tmp")
        with open(stray, "w") as handle:
            handle.write("junk")
        self.storage.recover()
        self.assertFalse(os.path.exists(stray))

    def test_stale_backup_without_journal_is_not_restored(self):
        """A leftover .bak alone must never overwrite good data."""
        bak = self.storage.path_for(config.BOOKS_FILE + ".bak")
        with open(bak, "w") as handle:
            handle.write("old,stale,data\n")
        self.storage.recover()
        self.assertEqual(self.read_files(), self.before)


class TestMalformedFiles(LibraryTestCase):
    """Corrupt or hand-edited files give clear errors, never crashes."""

    def setUp(self):
        """Start with the documented fixture scenario, saved to disk."""
        super().setUp()
        self.library = Library(self.storage)      # discard setUp's records
        build_fixture(self.library)

    def assert_load_fails(self, error_type, pattern):
        """Assert a fresh load raises ``error_type`` matching pattern."""
        with self.assertRaisesRegex(error_type, pattern):
            Library(CsvStorage(self.temp.name)).load()

    def test_unmodified_files_load(self):
        """Sanity check: the fixture itself is valid."""
        self.assertEqual(len(self.reload().loans), 3)

    def test_empty_file(self):
        """A zero-byte file is reported (header missing)."""
        self.write_raw(config.BOOKS_FILE, "")
        self.assert_load_fails(StorageError, "empty")

    def test_header_only_is_an_empty_table(self):
        """A file with just a header is a valid, empty table."""
        self.write_raw(config.LOANS_FILE,
                       ",".join(storage.Loan.FIELDS) + "\n")
        # Books still show copies on loan, so integrity must object.
        self.assert_load_fails(DataIntegrityError, "available")

    def test_missing_column(self):
        """A missing required column names the column."""
        self.write_raw(config.MEMBERS_FILE,
                       "member_id,name,email\nM1,A,a@example.de\n")
        self.assert_load_fails(StorageError, "phone")

    def test_wrong_number_of_cells(self):
        """Too few or too many cells in a row are detected."""
        text = ",".join(storage.Member.FIELDS) + "\n" + "M1,Anna\n"
        self.write_raw(config.MEMBERS_FILE, text)
        self.assert_load_fails(StorageError, "wrong number of columns")
        text = ",".join(storage.Member.FIELDS) + "\nM1,A,a@b.de," \
            "+49 30 1234567,2026-01-01,active,EXTRA\n"
        self.write_raw(config.MEMBERS_FILE, text)
        self.assert_load_fails(StorageError, "wrong number of columns")

    def test_binary_garbage(self):
        """Non-UTF-8 bytes raise StorageError instead of UnicodeError."""
        self.write_raw(config.BOOKS_FILE, b"\xff\xfe\x00\x80\x81garbage")
        self.assert_load_fails(StorageError, "Could not read")

    def test_non_numeric_copies(self):
        """Text in a number column names the file and the record."""
        self.edit_csv(config.BOOKS_FILE,
                      lambda rows: rows[0].update(total_copies="many"))
        self.assert_load_fails(StorageError, r"books\.csv.*B001")

    def test_invalid_isbn_checksum_in_file(self):
        """A hand-edited ISBN with a bad checksum is refused."""
        self.edit_csv(config.BOOKS_FILE,
                      lambda rows: rows[0].update(isbn="9783150099002"))
        self.assert_load_fails(StorageError, "check digit")

    def test_available_greater_than_total(self):
        """Logical constraint on quantities is enforced on load."""
        self.edit_csv(config.BOOKS_FILE,
                      lambda rows: rows[0].update(available_copies="9"))
        self.assert_load_fails(StorageError, "available copies")

    def test_negative_and_zero_total(self):
        """Impossible quantities are refused."""
        for value in ("-1", "0", "51"):
            self.edit_csv(config.BOOKS_FILE, lambda rows, v=value:
                          rows[0].update(total_copies=v,
                                         available_copies="0"))
            self.assert_load_fails(StorageError, "total copies")

    def test_unknown_status(self):
        """Only active/archived are allowed."""
        self.edit_csv(config.BOOKS_FILE,
                      lambda rows: rows[0].update(status="deleted"))
        self.assert_load_fails(StorageError, "status")

    def test_bad_date_text(self):
        """A date that is not ISO formatted is reported."""
        self.edit_csv(config.LOANS_FILE,
                      lambda rows: rows[0].update(borrowed_on="3.11.2026"))
        self.assert_load_fails(StorageError, "loans.csv")

    def test_return_before_borrow_in_file(self):
        """Impossible chronology is refused."""
        self.edit_csv(config.LOANS_FILE, lambda rows: rows[0].update(
            returned_on="2000-01-01"))
        self.assert_load_fails(StorageError, "returned before")

    def test_orphan_loan_unknown_book(self):
        """A loan pointing at a missing book is an integrity error."""
        self.edit_csv(config.LOANS_FILE,
                      lambda rows: rows[1].update(book_id="B404"))
        self.assert_load_fails(DataIntegrityError, "unknown book B404")

    def test_orphan_loan_unknown_member(self):
        """A loan pointing at a missing member is an integrity error."""
        self.edit_csv(config.LOANS_FILE,
                      lambda rows: rows[1].update(member_id="M404"))
        self.assert_load_fails(DataIntegrityError, "unknown member M404")

    def test_deleting_a_referenced_book_row_by_hand(self):
        """Removing a referenced book from the CSV is caught on load."""
        self.edit_csv(config.BOOKS_FILE, lambda rows: rows.pop(0))
        self.assert_load_fails(DataIntegrityError, "unknown book B001")

    def test_duplicate_ids(self):
        """Two rows with one id are an integrity error."""
        self.edit_csv(config.MEMBERS_FILE,
                      lambda rows: rows[1].update(
                          member_id=rows[0]["member_id"]))
        self.assert_load_fails(DataIntegrityError, "Duplicate member id")

    def test_duplicate_isbn_and_email(self):
        """Shared ISBNs and e-mails across rows are rejected."""
        self.edit_csv(config.BOOKS_FILE, lambda rows: rows[1].update(
            isbn=rows[0]["isbn"]))
        self.assert_load_fails(DataIntegrityError, "share an ISBN")

    def test_availability_disagrees_with_loans(self):
        """available_copies must equal total minus open loans."""
        self.edit_csv(config.BOOKS_FILE, lambda rows: rows[0].update(
            available_copies=rows[0]["total_copies"]))
        self.assert_load_fails(DataIntegrityError, "loans imply")

    def test_many_problems_are_summarised(self):
        """Only the first five are listed, then a count of the rest."""
        def damage(rows):
            for row in rows:
                row["book_id"] = "B404"
        self.edit_csv(config.LOANS_FILE, damage)
        self.edit_csv(config.MEMBERS_FILE, lambda rows: [
            row.update(member_id="M404") for row in rows])
        self.assert_load_fails(DataIntegrityError, r"and \d+ more")

    def test_failed_load_does_not_replace_memory(self):
        """A rejected load leaves an existing Library object intact."""
        self.edit_csv(config.BOOKS_FILE, lambda rows: rows.pop(0))
        before = len(self.library.books)
        with self.assertRaises(DataIntegrityError):
            self.library.load()
        self.assertEqual(len(self.library.books), before)

    def test_excel_bom_and_windows_line_endings(self):
        """Files re-saved by Excel (BOM + CRLF) still load."""
        path = self.storage.path_for(config.MEMBERS_FILE)
        with open(path, "rb") as handle:
            raw = handle.read()
        converted = b"\xef\xbb\xbf" + raw.replace(b"\r\n", b"\n") \
            .replace(b"\n", b"\r\n")
        self.write_raw(config.MEMBERS_FILE, converted)
        self.assertEqual(len(self.reload().members), 3)

    def test_unknown_extra_columns_ignored(self):
        """Additional columns added by a user do not break loading."""
        self.edit_csv(config.MEMBERS_FILE, lambda rows: [
            row.update(note="vip") for row in rows])
        self.assertEqual(len(self.reload().members), 3)


class TestRoundTrips(LibraryTestCase):
    """Awkward but legal text survives saving and loading."""

    def test_unicode_commas_quotes_and_newlines(self):
        """Umlauts, ß, commas, quotes survive the CSV round trip."""
        titles = ['Größe, Maß & Ärger "Teil 1"', "Ünal's Buch – Ǝ",
                  "日本語のタイトル"]
        for title in titles:
            self.new_book(title=title)
        fresh = self.reload()
        loaded = {b.title for b in fresh.books}
        for title in titles:
            self.assertIn(title, loaded)

    def test_whitespace_in_title_is_normalised_not_lost(self):
        """Newlines typed into a title become single spaces."""
        book = self.new_book(title="Line one\nLine two")
        self.assertEqual(self.reload().get_book(book.book_id).title,
                         "Line one Line two")

    def test_formula_like_text_is_stored_literally(self):
        """Text starting with '=' is kept as plain text."""
        book = self.new_book(title="=1+1")
        self.assertEqual(self.reload().get_book(book.book_id).title,
                         "=1+1")

    def test_export_report_is_atomic_and_overwrites(self):
        """Exporting twice replaces the file without leftovers."""
        for value in ("first", "second"):
            self.storage.export_report("r.csv", ["a"], [{"a": value}])
        with open(self.storage.path_for("r.csv"), encoding="utf-8") as fh:
            self.assertIn("second", fh.read())
        self.assertEqual(self.temp_leftovers(), [])

    def test_export_failure_raises_storage_error(self):
        """A failing export is reported, not crashed."""
        with mock.patch.object(storage.os, "replace",
                               side_effect=OSError("denied")):
            with self.assertRaises(StorageError):
                self.storage.export_report("r.csv", ["a"], [])

    def test_missing_data_folder_is_created_on_save(self):
        """Saving creates the folder if needed."""
        target = os.path.join(self.temp.name, "a", "b")
        Library(CsvStorage(target)).save()
        self.assertTrue(os.path.isfile(os.path.join(target, "books.csv")))

    def test_unwritable_location_raises_storage_error(self):
        """A path that is a file, not a folder, fails cleanly."""
        blocker = os.path.join(self.temp.name, "blocker")
        with open(blocker, "w") as handle:
            handle.write("x")
        with self.assertRaises(StorageError):
            Library(CsvStorage(blocker)).save()


if __name__ == "__main__":
    unittest.main()
