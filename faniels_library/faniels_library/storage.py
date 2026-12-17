"""CSV persistence layer for Faniel's Library.

:class:`CsvStorage` is the only place that touches the file system.

Saving the three interconnected tables (books, members, loans) is an
all-or-nothing operation implemented as a small two-phase commit:

1. *Stage*  - every table is written to its own temporary file and
   flushed to disk.  If anything fails here, the real files were never
   touched.
2. *Back up and journal* - the current files are copied to ``.bak`` and
   a journal listing them is written.
3. *Swap* - each temporary file replaces its real file.
4. *Commit* - the journal is deleted (this is the commit point) and the
   backups are removed.

If the program crashes between steps 2 and 4 the journal is still on
disk, and :meth:`CsvStorage.recover` (called on the next start) restores
the backups, so the three files always belong to the same snapshot.
"""

import csv
import os
import shutil
import tempfile

from . import config
from .exceptions import LibraryError, StorageError
from .models import Book, Loan, Member

JOURNAL_FILE = ".commit.journal"
BACKUP_SUFFIX = ".bak"
TEMP_SUFFIX = ".tmp"


class CsvStorage:
    """Read and write books, members and loans as CSV files."""

    TABLES = (
        (config.BOOKS_FILE, Book),
        (config.MEMBERS_FILE, Member),
        (config.LOANS_FILE, Loan),
    )

    def __init__(self, data_dir="data"):
        """Remember the folder that holds the CSV files."""
        self.data_dir = data_dir

   
    # Paths
   
    def path_for(self, filename):
        """Return the full path of a data file."""
        return os.path.join(self.data_dir, filename)

    def has_data(self):
        """Return True if the catalogue file already exists."""
        return os.path.isfile(self.path_for(config.BOOKS_FILE))

    
    # Reading
   
    def _read_rows(self, filename, model):
        """Return every row of a CSV file as a list of dictionaries.

        A missing file is an empty table.  An empty file, missing
        columns or rows with the wrong number of cells raise
        :class:`StorageError` naming the file (and line).
        """
        path = self.path_for(filename)
        required = [f for f in model.FIELDS if f != "status"]
        try:
            # utf-8-sig also reads files re-saved by Excel (with a BOM).
            with open(path, newline="", encoding="utf-8-sig") as handle:
                reader = csv.DictReader(handle)
                if reader.fieldnames is None:
                    raise StorageError(
                        f"{filename} is empty (the header row is missing).")
                missing = [f for f in required if f not in reader.fieldnames]
                if missing:
                    raise StorageError(
                        f"{filename} is missing column(s): "
                        f"{', '.join(missing)}.")
                rows = []
                for row in reader:
                    # DictReader stores surplus cells under key None and
                    # fills absent cells with None.
                    if None in row or any(row[f] is None for f in required):
                        raise StorageError(
                            f"{filename}, line {reader.line_num} has the "
                            "wrong number of columns.")
                    rows.append(row)
                return rows
        except FileNotFoundError:
            return []
        except (OSError, csv.Error, UnicodeDecodeError) as error:
            raise StorageError(f"Could not read {filename}: {error}")

    def _load_table(self, filename, model):
        """Read a table and turn each row into a validated object."""
        items = []
        for row in self._read_rows(filename, model):
            try:
                items.append(model.from_row(row))
            except (KeyError, ValueError, TypeError, LibraryError) as error:
                detail = getattr(error, "message", repr(error))
                raise StorageError(
                    f"{filename} contains invalid data "
                    f"({row.get(model.FIELDS[0])}): {detail}")
        return items

    def load_books(self):
        """Return all books from ``books.csv``."""
        return self._load_table(config.BOOKS_FILE, Book)

    def load_members(self):
        """Return all members from ``members.csv``."""
        return self._load_table(config.MEMBERS_FILE, Member)

    def load_loans(self):
        """Return all loans from ``loans.csv``."""
        return self._load_table(config.LOANS_FILE, Loan)

    
    # Writing: staging
    
    def _stage(self, filename, fieldnames, rows):
        """Write rows to a flushed temporary file and return its path."""
        os.makedirs(self.data_dir, exist_ok=True)
        fd, temp_path = tempfile.mkstemp(
            dir=self.data_dir, prefix=filename + ".", suffix=TEMP_SUFFIX)
        try:
            with os.fdopen(fd, "w", newline="", encoding="utf-8") as handle:
                writer = csv.DictWriter(handle, fieldnames=fieldnames)
                writer.writeheader()
                writer.writerows(rows)
                handle.flush()
                os.fsync(handle.fileno())     # force the bytes onto disk
        except BaseException:
            self._remove(temp_path)
            raise
        return temp_path

    @staticmethod
    def _remove(path):
        """Delete a file, ignoring the case where it is already gone."""
        try:
            os.remove(path)
        except FileNotFoundError:
            pass

        # Writing: the all-or-nothing save of all three tables
        def save_all(self, books, members, loans):
            """Atomically save all three tables or leave everything unchanged."""
        tables = {
            config.BOOKS_FILE: (Book.FIELDS, [b.to_row() for b in books]),
            config.MEMBERS_FILE: (Member.FIELDS,
                                  [m.to_row() for m in members]),
            config.LOANS_FILE: (Loan.FIELDS, [x.to_row() for x in loans]),
        }
        staged = {}
        try:
            for filename, (fields, rows) in tables.items():
                staged[filename] = self._stage(filename, fields, rows)
        except Exception as error:
            for temp_path in staged.values():
                self._remove(temp_path)
            raise StorageError(f"Could not save data: {error}")
        self._commit(staged)

    def _commit(self, staged):
        """Swap staged files in; on failure restore the old snapshot."""
        entries = []                        # (filename, backup or None)
        try:
            for filename in staged:
                path = self.path_for(filename)
                if os.path.exists(path):
                    shutil.copy2(path, path + BACKUP_SUFFIX)
                    entries.append((filename, path + BACKUP_SUFFIX))
                else:
                    entries.append((filename, None))
            self._write_journal(entries)
            for filename, temp_path in staged.items():
                os.replace(temp_path, self.path_for(filename))
        except Exception as error:
            self._restore(entries)
            for temp_path in staged.values():
                self._remove(temp_path)
            raise StorageError(
                f"Could not save data (previous data restored): {error}")
        # Commit point: once the journal is gone the new data is final.
        self._remove(self.path_for(JOURNAL_FILE))
        for _, backup in entries:
            if backup:
                self._remove(backup)

    def _write_journal(self, entries):
        """Record which files are being swapped (used for recovery)."""
        lines = [f"{name}\t{backup or '-'}" for name, backup in entries]
        with open(self.path_for(JOURNAL_FILE), "w", encoding="utf-8") as fh:
            fh.write("\n".join(lines))
            fh.flush()
            os.fsync(fh.fileno())

    def _restore(self, entries):
        """Put every file back to its backed-up state."""
        for filename, backup in entries:
            path = self.path_for(filename)
            if backup and os.path.exists(backup):
                os.replace(backup, path)
            elif backup is None:
                self._remove(path)       # file did not exist before
        self._remove(self.path_for(JOURNAL_FILE))

    def recover(self):
        """Undo an interrupted save; return True if anything was undone.

        Call once at start-up.  Also deletes leftover temporary files.
        """
        recovered = False
        journal = self.path_for(JOURNAL_FILE)
        if os.path.isfile(journal):
            entries = []
            with open(journal, encoding="utf-8") as handle:
                for line in handle.read().splitlines():
                    name, _, backup = line.partition("\t")
                    if name:
                        entries.append((name, None if backup == "-"
                                        else self.path_for(name)
                                        + BACKUP_SUFFIX))
            self._restore(entries)
            recovered = True
        if os.path.isdir(self.data_dir):
            for name in os.listdir(self.data_dir):
                if name.endswith(TEMP_SUFFIX):
                    self._remove(self.path_for(name))
        return recovered

    # Reports
    def export_report(self, filename, fieldnames, rows):
        """Atomically write a report table; return its full path."""
        try:
            temp_path = self._stage(filename, fieldnames, rows)
            os.replace(temp_path, self.path_for(filename))
        except OSError as error:
            raise StorageError(f"Could not write {filename}: {error}")
        return self.path_for(filename)
