"""Tests for the command-line entry point helpers."""

import io
import os
import tempfile
import unittest
from contextlib import redirect_stderr
from unittest import mock

import helpers  # noqa: F401

import main
from faniels_library import config


class TestMain(unittest.TestCase):
    """Argument parsing and start-up behaviour (no window needed)."""

    def setUp(self):
        """Use a throw-away data directory."""
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.data = os.path.join(self.temp.name, "data")

    def test_defaults(self):
        """Without arguments the bundled data folder is used."""
        args = main.parse_arguments([])
        self.assertEqual(args.data_dir, main.DEFAULT_DATA_DIR)
        self.assertFalse(args.reset_demo)

    def test_first_run_creates_valid_demo_data(self):
        """An empty folder is filled with consistent German demo data."""
        library = main.build_library(main.parse_arguments(
            ["--data-dir", self.data]))
        self.assertGreater(len(library.books), 10)
        self.assertEqual(library.validate_integrity(), [])
        self.assertTrue(any(not b.is_active() for b in library.books))
        self.assertTrue(any(not m.is_active() for m in library.members))
        self.assertGreater(len(library.overdue_loans()), 0)

    def test_second_run_loads_instead_of_regenerating(self):
        """Existing data is kept (a manual change survives)."""
        args = main.parse_arguments(["--data-dir", self.data])
        library = main.build_library(args)
        library.register_member("Neu Person", "neu@example.de",
                                "+49 30 7654321")
        again = main.build_library(args)
        self.assertIn("neu@example.de", [m.email for m in again.members])

    def test_reset_demo_replaces_data(self):
        """--reset-demo discards user changes."""
        args = main.parse_arguments(["--data-dir", self.data])
        library = main.build_library(args)
        library.register_member("Neu Person", "neu@example.de",
                                "+49 30 7654321")
        reset = main.build_library(main.parse_arguments(
            ["--data-dir", self.data, "--reset-demo"]))
        self.assertNotIn("neu@example.de", [m.email for m in reset.members])

    def test_corrupt_data_exits_with_message_not_traceback(self):
        """A damaged file gives a clean error and exit code 1."""
        main.build_library(main.parse_arguments(["--data-dir", self.data]))
        with open(os.path.join(self.data, config.BOOKS_FILE), "w") as fh:
            fh.write("")
        err = io.StringIO()
        with redirect_stderr(err):
            code = main.main(["--data-dir", self.data])
        self.assertEqual(code, 1)
        self.assertIn("Could not start", err.getvalue())
        self.assertIn("--reset-demo", err.getvalue())

    def test_no_display_exits_cleanly(self):
        """Without a display the program explains and returns 1."""
        main.build_library(main.parse_arguments(["--data-dir", self.data]))
        import tkinter
        err = io.StringIO()
        with mock.patch.object(main.tk, "Tk",
                               side_effect=tkinter.TclError("no display")):
            with redirect_stderr(err):
                self.assertEqual(main.main(["--data-dir", self.data]), 1)
        self.assertIn("No graphical display", err.getvalue())


if __name__ == "__main__":
    unittest.main()
