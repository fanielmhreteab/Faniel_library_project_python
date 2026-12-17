"""Entry point for Faniel's Library.

Usage:
    python main.py                 # open the app with the data/ folder
    python main.py --reset-demo    # rebuilds demo data first
    python main.py --data-dir PATH # use a different data folder
"""

import argparse
import os
import sys
import tkinter as tk

from faniels_library import config
from faniels_library.controller import LibraryController
from faniels_library.exceptions import LibraryError
from faniels_library.gui import LibraryApp
from faniels_library.library import Library
from faniels_library.sample_data import reset_demo
from faniels_library.storage import CsvStorage

# Default data folder sits next to this script, wherever it is run from.
DEFAULT_DATA_DIR = os.path.join(os.path.dirname(os.path.abspath(__file__)),
                                "data")


def parse_arguments(argv=None):
    """Read the optional command-line arguments."""
    parser = argparse.ArgumentParser(description=config.LIBRARY_NAME)
    parser.add_argument("--data-dir", default=DEFAULT_DATA_DIR,
                        help="folder containing the CSV data files")
    parser.add_argument("--reset-demo", action="store_true",
                        help="replace the data with fresh demo records")
    return parser.parse_args(argv)


def build_library(arguments):
    """Create the Library, loading (or generating) its data."""
    library = Library(CsvStorage(arguments.data_dir))
    if arguments.reset_demo or not library.storage.has_data():
        reset_demo(library)       
    else:
        library.load()            #repairs an interrupted save
    return library


def main(argv=None):
    """Create the data layer, then open the window."""
    arguments = parse_arguments(argv)
    try:
        library = build_library(arguments)
    except LibraryError as error:
        print(f"Could not start: {error.user_message()}", file=sys.stderr)
        print("Tip: run with --reset-demo to rebuild the sample data "
              "(this replaces the current files).", file=sys.stderr)
        return 1
    try:
        root = tk.Tk()
    except tk.TclError as error:
        print(f"No graphical display available: {error}", file=sys.stderr)
        return 1
    LibraryApp(root, LibraryController(library))
    root.mainloop()
    return 0


if __name__ == "__main__":
    sys.exit(main())
