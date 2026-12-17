## Title: Faniel's library project (In python)
A desktop library-management system in Python (Tkinter GUI, CSV storage).
Case study: a German public lending library - 28-day loans, fines in
euros (0,25 € per day, capped at 15,00 € per loan), dates shown as
`dd.mm.yyyy`, German demo catalogue and members.

## Purpose. 
The program keeps a catalogue and a member register. It lends and receives books under fixed rules (at most five loans per member, no lending to members with overdue books, no lending of unavailable or archived books). It calculates fines, rejects invalid data with clear messages and produces reports. A second aim is to apply core Python concepts well.
## Requirements
 Python 3.9+ with Tkinter (Windows/macOS: included; Linux:
  `sudo apt install python3-tk`). No third-party packages.

## Run
```bash
python main.py                  # open the app (demo data on first run)
python main.py --reset-demo     # rebuild the demo data
python main.py --data-dir PATH  # use another data folder

python -m unittest discover -s tests -v          # 270 tests
xvfb-run -a python -m unittest discover -s tests # headless Linux (GUI tests)
```
Without a display the 50 GUI tests are skipped automatically.

## Features
 Dashboard - headline numbers, titles per genre, overdue list, CSV export.
 Books / Members - search, sort (dates, money and numbers sort correctly),
  add, archive / restore, set number of copies.
 Circulation - lend and return, overdue highlighting, fines in €.
 Reports - borrowing trend per month, most borrowed books, most active
  members, loans per genre, average loan length, late-return rate, fines
  collected vs. outstanding, never-borrowed titles; exportable as 5 CSV files.

## Data integrity
| Concern | How it is handled |
|---|---|
| Deleting used records | Books/members that appear in any loan can only be archived; permanent delete is allowed only for never-used records. Archived records stay in the history and reports but cannot be lent. |
| ISBN | ISBN-10 and ISBN-13 check digits verified (ISO 2108); an ISBN-10 and ISBN-13 of the same book count as duplicates. |
| Quantities | 1-50 copies; `0 <= available <= total`; total cannot drop below copies on loan; availability must equal `total - open loans`. |
| Stored data | Every file is validated on load (dates, fines, statuses, duplicate ids/ISBNs/e-mails, orphan loans). Bad data gives a clear message naming file and record. |
| Saving | All-or-nothing: all three CSVs are staged, backed up, journalled and swapped in; failure restores the old files, and a crash is repaired on next start. In memory, every change is a transaction that rolls back if saving fails. |
| Money | Stored as integer cents (no floating-point errors). |

## Architecture
`GUI (gui.py)  ->  Controller (controller.py)  ->  Library / ReportService  ->  CsvStorage`

The GUI contains no business rules and never touches the `Library`; the
controller returns display-ready rows and `ActionResult` messages, so both
layers can be tested separately (and the GUI replaced).



## Example session
1. Open Circulation, lend Momo to Jonas Schneider.
2. Try to lend a book to Lena Müller - refused, she has an overdue book.
3. Return her overdue book: a pop-up shows the fine (e.g. `10,00 €`).
4. On Books, archive a returned book; tick Show archived to see it grey.
   Try Delete on a borrowed title - refused, archive it instead.
5. Enter an ISBN with a wrong last digit - rejected by the checksum.
6. Open Reports for the trend chart and rankings.
