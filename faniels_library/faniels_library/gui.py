import tkinter as tk
from tkinter import messagebox, ttk

from . import config
from .formatting import display_sort_key, format_money

# Colour palette (warm "reading room" look).
BG = "#f6f1e7"          # page background (cream)
PANEL = "#fffdf8"       # cards and forms
GREEN = "#1f4d3f"       # primary brand colour
GREEN_DARK = "#163a2f"
GOLD = "#b8893b"        # accent
TEXT = "#2b2b2b"
MUTED = "#6b6659"
RED = "#a63d2f"
OVERDUE_BG = "#f8dcd6"
ARCHIVED_FG = "#8a8576"


class Dialogs:
    """Thin wrapper around tkinter message boxes (replaceable in tests)."""

    @staticmethod
    def info(title, message):
        """Show an information pop-up."""
        messagebox.showinfo(title, message)

    @staticmethod
    def warning(title, message):
        """Show a warning pop-up (a rule was broken)."""
        messagebox.showwarning(title, message)

    @staticmethod
    def error(title, message):
        """Show an error pop-up (something unexpected happened)."""
        messagebox.showerror(title, message)

    @staticmethod
    def confirm(title, message):
        """Ask a yes/no question and return True for yes."""
        return messagebox.askyesno(title, message)


class BarChart:
    """A tiny bar chart drawn on a Tk canvas (horizontal or vertical)."""

    def __init__(self, canvas, vertical=False):
        """Attach the chart to a canvas and redraw whenever it resizes."""
        self.canvas = canvas
        self.vertical = vertical
        self.points = []
        canvas.bind("<Configure>", lambda event: self.draw())

    def set_points(self, points):
        """Replace the data (a list of ``(label, number)``) and redraw."""
        self.points = list(points)
        self.draw()

    def draw(self):
        """Redraw all bars for the current canvas size."""
        canvas = self.canvas
        canvas.delete("all")
        if not self.points:
            canvas.create_text(16, 16, anchor="nw", fill=MUTED,
                               text="No data yet.")
            return
        if self.vertical:
            self._draw_vertical()
        else:
            self._draw_horizontal()

    def _draw_horizontal(self):
        """Draw labels on the left and bars growing to the right."""
        width = max(self.canvas.winfo_width(), 300)
        biggest = max(max(n for _, n in self.points), 1)
        bar_area = width - 200
        for index, (label, number) in enumerate(self.points):
            y = 12 + index * 30
            self.canvas.create_text(8, y + 11, anchor="w", text=label,
                                    fill=TEXT, font=("Helvetica", 10))
            length = max(6, int(bar_area * number / biggest))
            self.canvas.create_rectangle(
                130, y, 130 + length, y + 22, outline="",
                fill=GREEN if index % 2 == 0 else GOLD)
            self.canvas.create_text(
                138 + length, y + 11, anchor="w", text=str(number),
                fill=TEXT, font=("Helvetica", 10, "bold"))

    def _draw_vertical(self):
        """Draw bars growing upwards with labels underneath."""
        width = max(self.canvas.winfo_width(), 300)
        height = max(self.canvas.winfo_height(), 160)
        biggest = max(max(n for _, n in self.points), 1)
        slot = (width - 20) / len(self.points)
        floor = height - 28
        for index, (label, number) in enumerate(self.points):
            left = 10 + index * slot + slot * 0.18
            right = 10 + (index + 1) * slot - slot * 0.18
            top = floor - (floor - 26) * number / biggest
            self.canvas.create_rectangle(left, top, right, floor,
                                         fill=GREEN, outline="")
            self.canvas.create_text((left + right) / 2, top - 8,
                                    text=str(number), fill=TEXT,
                                    font=("Helvetica", 10, "bold"))
            self.canvas.create_text((left + right) / 2, floor + 14,
                                    text=label, fill=MUTED,
                                    font=("Helvetica", 9))


class LibraryApp:
    """Main application window; builds the tabs and wires up the buttons."""

    def __init__(self, root, controller, dialogs=None):
        """Create the window contents for the given controller."""
        self.root = root
        self.controller = controller
        self.dialogs = dialogs or Dialogs()
        # tkinter variables bound to input widgets.
        self.book_search = tk.StringVar()
        self.book_available_only = tk.BooleanVar(value=False)
        self.book_show_archived = tk.BooleanVar(value=False)
        self.member_search = tk.StringVar()
        self.member_show_archived = tk.BooleanVar(value=False)
        self.loan_filter = tk.StringVar(value="active")
        self.copies_edit = tk.StringVar(value="1")
        self.form_vars = {name: tk.StringVar() for name in (
            "title", "author", "isbn", "genre", "copies",
            "m_name", "m_email", "m_phone")}
        self.form_vars["copies"].set("1")
        self.status = tk.StringVar(value="Welcome to Faniel's Library.")

        root.title(config.LIBRARY_NAME)
        root.geometry("1100x740")
        root.minsize(980, 640)
        root.configure(bg=BG)
        self.configure_style()
        self.build_header()
        # Pack the status bar first so it always keeps its space.
        self.build_status_bar()
        self.build_notebook()
        self.refresh_all()

    
    # Styling and layout helpers
    
    def configure_style(self):
        """Apply a consistent look to every ttk widget."""
        style = ttk.Style(self.root)
        style.theme_use("clam")
        style.configure(".", background=BG, foreground=TEXT,
                        font=("Helvetica", 10))
        style.configure("TFrame", background=BG)
        style.configure("Card.TFrame", background=PANEL)
        style.configure("TLabel", background=BG, foreground=TEXT)
        style.configure("Card.TLabel", background=PANEL)
        style.configure("TLabelframe", background=PANEL,
                        bordercolor="#d9d2c0")
        style.configure("TLabelframe.Label", background=PANEL,
                        foreground=GREEN, font=("Helvetica", 10, "bold"))
        style.configure("TCheckbutton", background=BG)
        style.configure("TRadiobutton", background=BG)
        style.configure("TNotebook", background=BG, borderwidth=0)
        style.configure("TNotebook.Tab", padding=(18, 8),
                        font=("Helvetica", 10, "bold"),
                        background="#e6dfcd", foreground=MUTED)
        style.map("TNotebook.Tab",
                  background=[("selected", PANEL)],
                  foreground=[("selected", GREEN)])
        style.configure("TButton", padding=(12, 6), background="#e6dfcd")
        style.configure("Accent.TButton", background=GREEN,
                        foreground="white", font=("Helvetica", 10, "bold"))
        style.map("Accent.TButton", background=[("active", GREEN_DARK)])
        style.configure("Danger.TButton", foreground=RED)
        style.configure("Treeview", rowheight=26, background=PANEL,
                        fieldbackground=PANEL, bordercolor="#d9d2c0")
        style.configure("Treeview.Heading", background=GREEN,
                        foreground="white", font=("Helvetica", 10, "bold"),
                        padding=6)
        style.map("Treeview.Heading", background=[("active", GREEN_DARK)])
        style.map("Treeview", background=[("selected", GOLD)],
                  foreground=[("selected", "white")])

    def build_header(self):
        """Draw the green banner with the library name."""
        header = tk.Frame(self.root, bg=GREEN)
        header.pack(fill="x")
        tk.Label(header, text="❦  " + config.LIBRARY_NAME, bg=GREEN,
                 fg="white", font=("Georgia", 22, "bold")
                 ).pack(side="left", padx=20, pady=14)
        tk.Label(header, text=config.LIBRARY_TAGLINE, bg=GREEN,
                 fg="#cfe0d8", font=("Helvetica", 10)
                 ).pack(side="right", padx=20)

    def build_notebook(self):
        """Create the tab container and each tab."""
        self.notebook = ttk.Notebook(self.root)
        self.notebook.pack(fill="both", expand=True, padx=14, pady=(12, 0))
        self.build_dashboard_tab()
        self.build_books_tab()
        self.build_members_tab()
        self.build_circulation_tab()
        self.build_reports_tab()
        # Refresh combo boxes/statistics whenever a tab is opened.
        self.notebook.bind("<<NotebookTabChanged>>",
                           lambda event: self.refresh_all())

    def build_status_bar(self):
        """Create the one-line message area at the bottom."""
        bar = tk.Frame(self.root, bg="#e6dfcd")
        bar.pack(fill="x", side="bottom")
        tk.Label(bar, textvariable=self.status, bg="#e6dfcd", fg=TEXT,
                 anchor="w", padx=14, pady=6).pack(fill="x")

    @staticmethod
    def make_tree(parent, columns, height=None):
        """Create a scrollable Treeview.

        ``columns`` is a list of ``(key, heading, width)`` tuples.
        Clicking a heading sorts the table by that column.
        """
        frame = ttk.Frame(parent)
        options = {"height": height} if height else {}
        tree = ttk.Treeview(frame, columns=[c[0] for c in columns],
                            show="headings", selectmode="browse", **options)
        for key, heading, width in columns:
            tree.heading(key, text=heading,
                         command=lambda k=key: LibraryApp.sort_tree(tree, k))
            tree.column(key, width=width, anchor="w")
        scroll = ttk.Scrollbar(frame, orient="vertical", command=tree.yview)
        tree.configure(yscrollcommand=scroll.set)
        tree.pack(side="left", fill="both", expand=True)
        scroll.pack(side="right", fill="y")
        tree.tag_configure("overdue", background=OVERDUE_BG)
        tree.tag_configure("returned", foreground=ARCHIVED_FG)
        tree.tag_configure("archived", foreground=ARCHIVED_FG)
        tree.tag_configure("unavailable", foreground=RED)
        return frame, tree

    @staticmethod
    def sort_tree(tree, column):
        """Sort a Treeview by a column (dates, money and numbers aware)."""
        rows = [(display_sort_key(tree.set(item, column)), item)
                for item in tree.get_children()]
        rows.sort()
        for index, (_, item) in enumerate(rows):
            tree.move(item, "", index)

    @staticmethod
    def fill_tree(tree, rows):
        """Replace the contents of a tree with controller TableRows.

        The selected row stays selected if it still exists, so the user
        can repeat an action without clicking the row again.
        """
        kept = tree.selection()
        tree.delete(*tree.get_children())
        for row in rows:
            tree.insert("", "end", iid=row.iid, values=row.values,
                        tags=row.tags)
        still_there = [iid for iid in kept if tree.exists(iid)]
        if still_there:
            tree.selection_set(still_there)

    def labelled_entry(self, parent, label, key, column, width=22):
        """Place a label and an Entry bound to ``self.form_vars[key]``."""
        ttk.Label(parent, text=label, style="Card.TLabel").grid(
            row=0, column=column * 2, sticky="w", padx=(10, 4), pady=8)
        entry = ttk.Entry(parent, textvariable=self.form_vars[key],
                          width=width)
        entry.grid(row=0, column=column * 2 + 1, sticky="w", pady=8)
        return entry

    def perform(self, action):
        """Run a controller action and report its outcome to the user.

        Failed results (a broken rule or invalid input) become warning
        pop-ups.  Anything *unexpected* is a bug: it is shown as an
        error instead of crashing the window.  On success the screen is
        refreshed.  Returns the ActionResult (or None after a crash).
        """
        try:
            result = action()
        except Exception as error:  # last-resort safety net for the GUI
            self.dialogs.error("Unexpected error", str(error))
            self.status.set("Unexpected error - see message.")
            return None
        if not result:
            self.dialogs.warning("Cannot complete action", result.message)
            self.status.set(f"Action refused: {result.message}")
            return result
        self.status.set(result.message)
        self.refresh_all()
        return result

    def selected(self, tree, noun):
        """Return the selected row id, or None after telling the user."""
        selection = tree.selection()
        if not selection:
            self.dialogs.info(f"Select a {noun}",
                              f"Please select a {noun} in the table first.")
            return None
        return selection[0]

    
    # Dashboard tab
    
    def build_dashboard_tab(self):
        """Build the overview tab with statistic cards and a genre chart."""
        tab = ttk.Frame(self.notebook, padding=16)
        self.notebook.add(tab, text="  Dashboard  ")
        cards = ttk.Frame(tab)
        cards.pack(fill="x")
        self.stat_labels = {}
        for index, (key, caption, _, _) in enumerate(
                self.controller.dashboard_cards()):
            card = tk.Frame(cards, bg=PANEL, highlightthickness=1,
                            highlightbackground="#d9d2c0")
            card.grid(row=0, column=index, padx=5, sticky="nsew")
            cards.columnconfigure(index, weight=1)
            value = tk.Label(card, text="0", bg=PANEL, fg=GREEN,
                             font=("Georgia", 20, "bold"))
            value.pack(padx=12, pady=(12, 0))
            tk.Label(card, text=caption, bg=PANEL, fg=MUTED,
                     font=("Helvetica", 9)).pack(padx=12, pady=(0, 12))
            self.stat_labels[key] = value
        self.archive_note = tk.Label(tab, bg=BG, fg=MUTED, anchor="w",
                                     font=("Helvetica", 9))
        self.archive_note.pack(fill="x", padx=6, pady=(6, 0))

        lower = ttk.Frame(tab)
        lower.pack(fill="both", expand=True, pady=(12, 0))
        chart_box = ttk.LabelFrame(lower, text="Titles per genre")
        chart_box.pack(side="left", fill="both", expand=True, padx=(0, 8))
        canvas = tk.Canvas(chart_box, bg=PANEL, highlightthickness=0,
                           height=260)
        canvas.pack(fill="both", expand=True, padx=8, pady=8)
        self.genre_chart = BarChart(canvas)

        side = ttk.LabelFrame(lower, text="Overdue loans")
        side.pack(side="left", fill="both", expand=True, padx=(8, 0))
        frame, self.overdue_tree = self.make_tree(side, [
            ("book", "Book", 170), ("member", "Member", 120),
            ("days", "Days late", 70), ("fine", "Fine", 90)])
        frame.pack(fill="both", expand=True, padx=8, pady=8)
        ttk.Button(side, text="Export reports (CSV)",
                   command=self.export_reports).pack(pady=(0, 10))

    def export_reports(self):
        """Save all reports as CSV files and tell the user where."""
        result = self.perform(self.controller.export_reports)
        if result:
            self.dialogs.info("Reports saved", result.message)

    
    # Books tab
   
    def build_books_tab(self):
        """Build the catalogue tab: search, table and edit forms."""
        tab = ttk.Frame(self.notebook, padding=16)
        self.notebook.add(tab, text="  Books  ")
        bar = ttk.Frame(tab)
        bar.pack(fill="x")
        ttk.Label(bar, text="Search:").pack(side="left")
        entry = ttk.Entry(bar, textvariable=self.book_search, width=30)
        entry.pack(side="left", padx=8)
        entry.bind("<KeyRelease>", lambda event: self.refresh_books())
        ttk.Checkbutton(bar, text="Available only",
                        variable=self.book_available_only,
                        command=self.refresh_books).pack(side="left", padx=8)
        ttk.Checkbutton(bar, text="Show archived",
                        variable=self.book_show_archived,
                        command=self.refresh_books).pack(side="left", padx=8)
        ttk.Button(bar, text="Clear", command=self.clear_book_search
                   ).pack(side="left")

        frame, self.book_tree = self.make_tree(tab, [
            ("id", "ID", 60), ("title", "Title", 250),
            ("author", "Author", 180), ("isbn", "ISBN", 115),
            ("genre", "Genre", 90), ("copies", "Available / Total", 115),
            ("status", "Status", 80)])
        frame.pack(fill="both", expand=True, pady=10)

        manage = ttk.Frame(tab)
        manage.pack(fill="x", pady=(0, 8))
        ttk.Button(manage, text="Archive / Restore selected",
                   command=self.toggle_book_archive).pack(side="left")
        ttk.Button(manage, text="Delete (never-borrowed only)",
                   style="Danger.TButton",
                   command=self.delete_book).pack(side="left", padx=8)
        ttk.Label(manage, text="Set copies:").pack(side="left", padx=(24, 4))
        ttk.Spinbox(manage, from_=1, to=config.MAX_COPIES_PER_TITLE,
                    width=5, textvariable=self.copies_edit
                    ).pack(side="left")
        ttk.Button(manage, text="Update",
                   command=self.update_copies).pack(side="left", padx=8)

        form = ttk.LabelFrame(tab, text="Add a new book")
        form.pack(fill="x")
        self.labelled_entry(form, "Title", "title", 0, 26)
        self.labelled_entry(form, "Author", "author", 1, 20)
        self.labelled_entry(form, "ISBN", "isbn", 2, 18)
        row2 = ttk.Frame(form, style="Card.TFrame")
        row2.grid(row=1, column=0, columnspan=6, sticky="w", pady=(0, 8))
        ttk.Label(row2, text="Genre", style="Card.TLabel").pack(
            side="left", padx=(10, 4))
        ttk.Entry(row2, textvariable=self.form_vars["genre"], width=16
                  ).pack(side="left")
        ttk.Label(row2, text="Copies", style="Card.TLabel").pack(
            side="left", padx=(16, 4))
        ttk.Spinbox(row2, from_=1, to=config.MAX_COPIES_PER_TITLE, width=5,
                    textvariable=self.form_vars["copies"]).pack(side="left")
        ttk.Button(row2, text="Add book", style="Accent.TButton",
                   command=self.add_book).pack(side="left", padx=16)

    def clear_book_search(self):
        """Reset the search box and both filters."""
        self.book_search.set("")
        self.book_available_only.set(False)
        self.book_show_archived.set(False)
        self.refresh_books()

    def refresh_books(self):
        """Reload the book table using the current search settings."""
        self.fill_tree(self.book_tree, self.controller.book_rows(
            self.book_search.get(), self.book_available_only.get(),
            self.book_show_archived.get()))

    def add_book(self):
        """Read the form fields and add a book via the controller."""
        values = self.form_vars
        result = self.perform(lambda: self.controller.add_book(
            values["title"].get(), values["author"].get(),
            values["isbn"].get(), values["genre"].get(),
            values["copies"].get()))
        if result:
            for key in ("title", "author", "isbn", "genre"):
                values[key].set("")
            values["copies"].set("1")

    def toggle_book_archive(self):
        """Archive or restore the selected book."""
        book_id = self.selected(self.book_tree, "book")
        if book_id:
            self.perform(
                lambda: self.controller.toggle_book_archive(book_id))

    def delete_book(self):
        """Permanently delete the selected book after confirmation."""
        book_id = self.selected(self.book_tree, "book")
        if not book_id:
            return
        title = self.controller.book_title(book_id)
        if self.dialogs.confirm(
                "Confirm deletion",
                f"Permanently delete '{title}'?\nThis cannot be undone."):
            self.perform(lambda: self.controller.delete_book(book_id))

    def update_copies(self):
        """Change the number of copies of the selected book."""
        book_id = self.selected(self.book_tree, "book")
        if book_id:
            self.perform(lambda: self.controller.update_copies(
                book_id, self.copies_edit.get()))

    
    # Members tab
    
    def build_members_tab(self):
        """Build the membership tab: search, table and register form."""
        tab = ttk.Frame(self.notebook, padding=16)
        self.notebook.add(tab, text="  Members  ")
        bar = ttk.Frame(tab)
        bar.pack(fill="x")
        ttk.Label(bar, text="Search:").pack(side="left")
        entry = ttk.Entry(bar, textvariable=self.member_search, width=30)
        entry.pack(side="left", padx=8)
        entry.bind("<KeyRelease>", lambda event: self.refresh_members())
        ttk.Checkbutton(bar, text="Show archived",
                        variable=self.member_show_archived,
                        command=self.refresh_members).pack(side="left",
                                                           padx=8)

        frame, self.member_tree = self.make_tree(tab, [
            ("id", "ID", 60), ("name", "Name", 180),
            ("email", "E-mail", 230), ("phone", "Phone", 140),
            ("joined", "Joined", 90), ("loans", "Books held", 85),
            ("status", "Status", 80)])
        frame.pack(fill="both", expand=True, pady=10)

        manage = ttk.Frame(tab)
        manage.pack(fill="x", pady=(0, 8))
        ttk.Button(manage, text="Archive / Restore selected",
                   command=self.toggle_member_archive).pack(side="left")
        ttk.Button(manage, text="Delete (never-borrowed only)",
                   style="Danger.TButton",
                   command=self.delete_member).pack(side="left", padx=8)

        form = ttk.LabelFrame(tab, text="Register a new member")
        form.pack(fill="x")
        self.labelled_entry(form, "Name", "m_name", 0, 22)
        self.labelled_entry(form, "E-mail", "m_email", 1, 26)
        self.labelled_entry(form, "Phone", "m_phone", 2, 16)
        row2 = ttk.Frame(form, style="Card.TFrame")
        row2.grid(row=1, column=0, columnspan=6, sticky="w", pady=(0, 8))
        ttk.Button(row2, text="Register member", style="Accent.TButton",
                   command=self.register_member).pack(side="left", padx=10)

    def refresh_members(self):
        """Reload the member table using the current search settings."""
        self.fill_tree(self.member_tree, self.controller.member_rows(
            self.member_search.get(), self.member_show_archived.get()))

    def register_member(self):
        """Read the form fields and register a member."""
        values = self.form_vars
        result = self.perform(lambda: self.controller.register_member(
            values["m_name"].get(), values["m_email"].get(),
            values["m_phone"].get()))
        if result:
            for key in ("m_name", "m_email", "m_phone"):
                values[key].set("")

    def toggle_member_archive(self):
        """Archive or restore the selected member."""
        member_id = self.selected(self.member_tree, "member")
        if member_id:
            self.perform(
                lambda: self.controller.toggle_member_archive(member_id))

    def delete_member(self):
        """Permanently delete the selected member after confirmation."""
        member_id = self.selected(self.member_tree, "member")
        if not member_id:
            return
        name = self.controller.member_name(member_id)
        if self.dialogs.confirm(
                "Confirm deletion",
                f"Permanently delete member {name}?\n"
                "This cannot be undone."):
            self.perform(lambda: self.controller.delete_member(member_id))

    
    # Circulation tab
    
    def build_circulation_tab(self):
        """Build the tab used to lend books and take them back."""
        tab = ttk.Frame(self.notebook, padding=16)
        self.notebook.add(tab, text="  Circulation  ")

        issue = ttk.LabelFrame(tab, text="Lend a book")
        issue.pack(fill="x")
        ttk.Label(issue, text="Member", style="Card.TLabel").grid(
            row=0, column=0, sticky="w", padx=10, pady=10)
        self.member_combo = ttk.Combobox(issue, state="readonly", width=30)
        self.member_combo.grid(row=0, column=1, pady=10)
        ttk.Label(issue, text="Book", style="Card.TLabel").grid(
            row=0, column=2, sticky="w", padx=(18, 10), pady=10)
        self.book_combo = ttk.Combobox(issue, state="readonly", width=38)
        self.book_combo.grid(row=0, column=3, pady=10)
        ttk.Button(issue, text="Lend book", style="Accent.TButton",
                   command=self.lend_book).grid(row=0, column=4, padx=14)
        ttk.Label(issue, style="Card.TLabel", foreground=MUTED, text=(
            f"Loan period {config.LOAN_PERIOD_DAYS} days  •  "
            f"limit {config.MAX_LOANS_PER_MEMBER} books per member  •  "
            f"fine {format_money(config.FINE_PER_DAY_CENTS)} per day late "
            f"(max. {format_money(config.MAX_FINE_PER_LOAN_CENTS)})")
        ).grid(row=1, column=0, columnspan=5, sticky="w", padx=10,
               pady=(0, 8))

        bar = ttk.Frame(tab)
        bar.pack(fill="x", pady=(14, 0))
        ttk.Label(bar, text="Show:").pack(side="left")
        for value, label in (("active", "On loan"), ("overdue", "Overdue"),
                             ("all", "Full history")):
            ttk.Radiobutton(bar, text=label, value=value,
                            variable=self.loan_filter,
                            command=self.refresh_loans).pack(
                side="left", padx=10)
        ttk.Button(bar, text="Return selected book", style="Accent.TButton",
                   command=self.return_book).pack(side="right")

        frame, self.loan_tree = self.make_tree(tab, [
            ("id", "Loan", 70), ("book", "Book", 230),
            ("member", "Member", 150), ("borrowed", "Borrowed", 90),
            ("due", "Due", 90), ("returned", "Returned", 90),
            ("status", "Status", 105), ("fine", "Fine", 85)])
        frame.pack(fill="both", expand=True, pady=10)

    def refresh_combos(self):
        """Refill the member and book drop-downs, keeping the selection."""
        choices = ((self.member_combo, self.controller.member_choices()),
                   (self.book_combo, self.controller.book_choices()))
        for combo, items in choices:
            combo["values"] = items
            if combo.get() not in items:
                combo.set("")

    def refresh_loans(self):
        """Reload the loan table according to the chosen filter."""
        self.fill_tree(self.loan_tree,
                       self.controller.loan_rows(self.loan_filter.get()))

    def lend_book(self):
        """Lend the book and member chosen in the drop-downs."""
        if not self.member_combo.get() or not self.book_combo.get():
            self.dialogs.info("Choose both",
                              "Please choose a member and a book.")
            return
        result = self.perform(lambda: self.controller.lend(
            self.member_combo.get(), self.book_combo.get()))
        if result:
            self.book_combo.set("")

    def return_book(self):
        """Return the selected loan and report any fine."""
        loan_id = self.selected(self.loan_tree, "loan")
        if not loan_id:
            return
        result = self.perform(lambda: self.controller.return_loan(loan_id))
        if result and result.data:
            self.dialogs.info("Late return", result.message)

    
    # Reports tab
    
    def build_reports_tab(self):
        """Build the analytics tab: trends, rankings and a summary."""
        tab = ttk.Frame(self.notebook, padding=16)
        self.notebook.add(tab, text="  Reports  ")
        strip = ttk.Frame(tab)
        strip.pack(fill="x")
        self.summary_labels = {}
        for index in range(6):
            card = tk.Frame(strip, bg=PANEL, highlightthickness=1,
                            highlightbackground="#d9d2c0")
            card.grid(row=0, column=index, padx=5, sticky="nsew")
            strip.columnconfigure(index, weight=1)
            value = tk.Label(card, bg=PANEL, fg=GREEN,
                             font=("Georgia", 14, "bold"))
            value.pack(padx=10, pady=(10, 0))
            caption = tk.Label(card, bg=PANEL, fg=MUTED,
                               font=("Helvetica", 9))
            caption.pack(padx=10, pady=(0, 10))
            self.summary_labels[index] = (value, caption)

        grid = ttk.Frame(tab)
        grid.pack(fill="both", expand=True, pady=(12, 0))
        for column in (0, 1):
            grid.columnconfigure(column, weight=1, uniform="reports")
            grid.rowconfigure(column, weight=1)

        trend_box = ttk.LabelFrame(grid, text="Borrowing trend "
                                   "(loans started per month)")
        trend_box.grid(row=0, column=0, sticky="nsew", padx=(0, 6),
                       pady=(0, 6))
        canvas = tk.Canvas(trend_box, bg=PANEL, highlightthickness=0,
                           height=170)
        canvas.pack(fill="both", expand=True, padx=8, pady=8)
        self.trend_chart = BarChart(canvas, vertical=True)

        books_box = ttk.LabelFrame(grid, text="Most borrowed books")
        books_box.grid(row=0, column=1, sticky="nsew", padx=(6, 0),
                       pady=(0, 6))
        frame, self.top_books_tree = self.make_tree(books_box, [
            ("rank", "#", 36), ("title", "Title", 190),
            ("author", "Author", 150), ("loans", "Loans", 55)], height=6)
        frame.pack(fill="both", expand=True, padx=8, pady=8)

        genre_box = ttk.LabelFrame(grid, text="Loans by genre")
        genre_box.grid(row=1, column=0, sticky="nsew", padx=(0, 6))
        canvas = tk.Canvas(genre_box, bg=PANEL, highlightthickness=0,
                           height=170)
        canvas.pack(fill="both", expand=True, padx=8, pady=8)
        self.genre_loans_chart = BarChart(canvas)

        members_box = ttk.LabelFrame(grid, text="Most active members")
        members_box.grid(row=1, column=1, sticky="nsew", padx=(6, 0))
        frame, self.top_members_tree = self.make_tree(members_box, [
            ("rank", "#", 36), ("name", "Member", 240),
            ("loans", "Loans", 60)], height=6)
        frame.pack(fill="both", expand=True, padx=8, pady=8)

    def refresh_reports(self):
        """Reload every chart, table and summary card on the Reports tab."""
        for index, (caption, text) in enumerate(
                self.controller.summary_lines()):
            value, label = self.summary_labels[index]
            value.config(text=text)
            label.config(text=caption)
        self.trend_chart.set_points(self.controller.trend_points())
        self.genre_loans_chart.set_points(
            self.controller.genre_loan_points())
        self.fill_tree(self.top_books_tree, self.controller.top_book_rows())
        self.fill_tree(self.top_members_tree,
                       self.controller.top_member_rows())

   
    # Refreshing everything
    
    def refresh_all(self):
        """Update every table, drop-down, chart and statistic on screen."""
        for key, _, text, alert in self.controller.dashboard_cards():
            self.stat_labels[key].config(text=text,
                                         fg=RED if alert else GREEN)
        self.archive_note.config(text=self.controller.archive_note())
        self.genre_chart.set_points(self.controller.genre_points())
        self.fill_tree(self.overdue_tree, self.controller.overdue_rows())
        self.refresh_books()
        self.refresh_members()
        self.refresh_combos()
        self.refresh_loans()
        self.refresh_reports()
