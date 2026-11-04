"""GUI entry point used for the release build (see export.json).

The console version is still available from source: python main.py
"""
import traceback
from tkinter import messagebox

from gui.quick import Quick


def main():
    app = Quick()

    # A windowed build has no console, so surface unexpected UI errors instead of losing them
    def report_callback_exception(exc, val, tb):
        messagebox.showerror("Plutonium Reporter", "".join(traceback.format_exception(exc, val, tb))[-1500:])

    app.report_callback_exception = report_callback_exception
    app.mainloop()


if __name__ == "__main__":
    main()
