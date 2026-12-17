"""Faniel's Library - a small library management system.

Layers (each only depends on the ones above it in this list):
    config, exceptions   -- policy constants and custom errors
    isbn, validators,
    formatting           -- input checks and display formats
    models               -- Book, Member and Loan classes
    storage              -- all-or-nothing CSV persistence (CsvStorage)
    library              -- business rules and transactions (Library)
    reports              -- borrowing analytics (ReportService)
    controller           -- display-ready data and actions for the GUI
    gui                  -- Tkinter view (LibraryApp)
    sample_data          -- demo records
"""
