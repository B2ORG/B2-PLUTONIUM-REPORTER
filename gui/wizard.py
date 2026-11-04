"""Draft A - Wizard.

Classic Next/Back installer flow. One question per page, nothing else on screen.
Run from repo root:  python -m gui.wizard
"""
from __future__ import annotations

import queue
import tkinter as tk
from pathlib import Path
from tkinter import filedialog, ttk
from typing import Optional

from Game import Game
from gui import core

PAD = 16


class Wizard(tk.Tk):
    PAGES = ["Plutonium folder", "What happened?", "Collecting", "Done"]

    def __init__(self):
        super().__init__()
        self.title(f"B2 Plutonium Reporter {core.VERSION}")
        self.geometry("680x500")
        self.minsize(600, 460)
        try:
            self.iconbitmap(str(core.resource_path("gear-fill.ico")))
        except tk.TclError:
            pass
        style = ttk.Style(self)
        if "vista" in style.theme_names():
            style.theme_use("vista")
        style.configure("H1.TLabel", font=("Segoe UI Semibold", 15))
        style.configure("Muted.TLabel", foreground="#5f6368")
        style.configure("Step.TLabel", foreground="#9aa0a6", font=("Segoe UI", 9))
        style.configure("StepOn.TLabel", foreground="#1a73e8", font=("Segoe UI Semibold", 9))
        style.configure("Ok.TLabel", foreground="#188038")
        style.configure("Bad.TLabel", foreground="#c5221f")

        self.events: "queue.Queue[tuple]" = queue.Queue()
        self.disc = core.discover(staging=core.staging_flag())
        self.kind = tk.StringVar(value="crash" if self.disc.crashes else "other")
        self.game = tk.StringVar(value="")
        self.report_path: Optional[Path] = None
        self.crash_idx: Optional[int] = 0 if self.disc.crashes else None

        self._build_chrome()
        self.page = 0
        self.show(0)
        self.after(50, self._pump)

    # ---------- chrome ----------
    def _build_chrome(self):
        top = ttk.Frame(self, padding=(PAD, PAD, PAD, 0))
        top.pack(fill="x")
        self.step_labels = []
        for i, name in enumerate(self.PAGES):
            lbl = ttk.Label(top, text=f"{i + 1}  {name}", style="Step.TLabel")
            lbl.pack(side="left", padx=(0, 18))
            self.step_labels.append(lbl)
        ttk.Separator(self).pack(fill="x", pady=(10, 0))

        self.body = ttk.Frame(self, padding=PAD)
        self.body.pack(fill="both", expand=True)

        ttk.Separator(self).pack(fill="x")
        nav = ttk.Frame(self, padding=(PAD, 10))
        nav.pack(fill="x")
        self.btn_back = ttk.Button(nav, text="< Back", command=lambda: self.show(self.page - 1))
        self.btn_next = ttk.Button(nav, text="Next >", command=self._next)
        self.btn_close = ttk.Button(nav, text="Cancel", command=self.destroy)
        self.btn_close.pack(side="right")
        self.btn_next.pack(side="right", padx=6)
        self.btn_back.pack(side="right")

    def show(self, page: int):
        self.page = page
        for w in self.body.winfo_children():
            w.destroy()
        for i, lbl in enumerate(self.step_labels):
            lbl.configure(style="StepOn.TLabel" if i == page else "Step.TLabel")
        [self._page_path, self._page_issue, self._page_collect, self._page_done][page]()

    def _nav(self, back=True, next_text="Next >", next_ok=True, close_text="Cancel"):
        self.btn_back.configure(state="normal" if back else "disabled")
        self.btn_next.configure(text=next_text, state="normal" if next_ok else "disabled")
        self.btn_close.configure(text=close_text)

    def _next(self):
        if self.page == 1:
            self.show(2)
        elif self.page == 0:
            self.show(1)
        elif self.page == 3:
            self.destroy()

    # ---------- page 1 ----------
    def _page_path(self):
        b = self.body
        ttk.Label(b, text="Where is Plutonium installed?", style="H1.TLabel").pack(anchor="w")
        ttk.Label(b, style="Muted.TLabel", wraplength=600, justify="left",
                  text="This is the Plutonium launcher folder, not your game folder. "
                       "It is usually found automatically.").pack(anchor="w", pady=(4, 14))

        row = ttk.Frame(b)
        row.pack(fill="x")
        self.path_var = tk.StringVar(value=str(self.disc.root) if self.disc.root else "")
        ttk.Entry(row, textvariable=self.path_var, state="readonly").pack(side="left", fill="x", expand=True)
        ttk.Button(row, text="Browse...", command=self._browse).pack(side="left", padx=(6, 0))

        self.path_status = ttk.Label(b, wraplength=600, justify="left")
        self.path_status.pack(anchor="w", pady=(10, 0))
        self._refresh_path_status()

    def _refresh_path_status(self):
        d = self.disc
        if not d.found:
            tried = "\n".join(f"   - {p}" for p in d.searched)
            self.path_status.configure(style="Bad.TLabel",
                                       text=f"✗  Plutonium not found. Looked in:\n{tried}\nUse Browse to pick the folder.")
            self._nav(back=False, next_ok=False)
        elif not d.anything_to_collect:
            self.path_status.configure(style="Bad.TLabel",
                                       text="✗  Plutonium found, but there are no logs or crash files to collect yet.")
            self._nav(back=False, next_ok=False)
        else:
            games = ", ".join(core.GAME_SHORT[g] for g, ok in d.has_logs.items() if ok) or "none"
            self.path_status.configure(style="Ok.TLabel",
                                       text=f"✓  Plutonium found.\n     Crash files: {len(d.crashes)}     Game logs: {games}")
            self._nav(back=False)

    def _browse(self):
        chosen = filedialog.askdirectory(title="Select the Plutonium folder")
        if not chosen:
            return
        self.disc = core.discover(Path(chosen))
        self.path_var.set(chosen)
        self.kind.set("crash" if self.disc.crashes else "other")
        self.crash_idx = 0 if self.disc.crashes else None
        self._refresh_path_status()

    # ---------- page 2 ----------
    def _page_issue(self):
        b = self.body
        ttk.Label(b, text="What happened?", style="H1.TLabel").pack(anchor="w", pady=(0, 10))

        crash_rb = ttk.Radiobutton(b, text="My game crashed, and the crash is in this list",
                                   variable=self.kind, value="crash", command=self._sync_issue)
        crash_rb.pack(anchor="w")
        if not self.disc.crashes:
            crash_rb.configure(state="disabled", text="My game crashed (no crash files found)")

        wrap = ttk.Frame(b, padding=(24, 4, 0, 10))
        wrap.pack(fill="both", expand=True)
        self.tree = ttk.Treeview(wrap, columns=("game", "when", "ago", "rev"), show="headings",
                                 height=6, selectmode="browse")
        for col, text, w in [("game", "Game", 200), ("when", "Date", 150), ("ago", "", 90), ("rev", "Plutonium", 80)]:
            self.tree.heading(col, text=text, anchor="w")
            self.tree.column(col, width=w, anchor="w")
        for i, c in enumerate(self.disc.crashes):
            self.tree.insert("", "end", iid=str(i), values=(c.title(), c.when_text(), c.ago_text(), c.revision))
        if self.crash_idx is not None and self.crash_idx < len(self.disc.crashes):
            self.tree.selection_set(str(self.crash_idx))
        self.tree.pack(side="left", fill="both", expand=True)
        self.tree.bind("<<TreeviewSelect>>", lambda e: (self.kind.set("crash"), self._sync_issue()))

        ttk.Radiobutton(b, text="Something else (no crash, or my crash isn't listed)",
                        variable=self.kind, value="other", command=self._sync_issue).pack(anchor="w")
        games = ttk.Frame(b, padding=(24, 4, 0, 0))
        games.pack(anchor="w")
        ttk.Label(games, text="Which game?", style="Muted.TLabel").pack(anchor="w")
        self.game_rbs = []
        for g in Game:
            rb = ttk.Radiobutton(games, text=core.GAME_NAMES[g], variable=self.game, value=g.value,
                                 command=self._sync_issue)
            rb.pack(anchor="w")
            self.game_rbs.append(rb)
        self._sync_issue()

    def _sync_issue(self):
        crash = self.kind.get() == "crash"
        sel = self.tree.selection()
        self.crash_idx = int(sel[0]) if sel else None
        self.tree.state(["!disabled"] if crash else ["disabled"])
        for rb in self.game_rbs:
            rb.configure(state="disabled" if crash else "normal")
        ok = self.crash_idx is not None if crash else bool(self.game.get())
        self._nav(next_text="Collect report", next_ok=ok)

    # ---------- page 3 ----------
    def _page_collect(self):
        crash = None
        game = None
        if self.kind.get() == "crash" and self.crash_idx is not None:
            crash = self.disc.crashes[self.crash_idx]
        else:
            game = Game(self.game.get())
        req = core.ReportRequest(self.disc.root, crash, game, all_events=core.all_events_flag())

        b = self.body
        ttk.Label(b, text="Collecting your report...", style="H1.TLabel").pack(anchor="w", pady=(0, 12))
        self.step_rows = {}
        for key, label in core.STEPS:
            row = ttk.Frame(b)
            row.pack(anchor="w", pady=1)
            icon = ttk.Label(row, text="○", width=3, style="Muted.TLabel")
            icon.pack(side="left")
            ttk.Label(row, text=label).pack(side="left")
            self.step_rows[key] = icon
        self.progress = ttk.Progressbar(b, maximum=len(core.STEPS), mode="determinate")
        self.progress.pack(fill="x", pady=(14, 4))
        self.last_line = ttk.Label(b, style="Muted.TLabel", text="")
        self.last_line.pack(anchor="w")
        self._nav(back=False, next_ok=False)
        self.btn_close.configure(state="disabled")
        self._current_step = None

        core.run_report(req,
                        on_step=lambda k: self.events.put(("step", k)),
                        on_log=lambda s: self.events.put(("log", s)),
                        on_done=lambda p: self.events.put(("done", p)),
                        on_error=lambda m: self.events.put(("error", m)))

    def _pump(self):
        try:
            while True:
                kind, val = self.events.get_nowait()
                if kind == "step":
                    if self._current_step:
                        self.step_rows[self._current_step].configure(text="✓", style="Ok.TLabel")
                    self.step_rows[val].configure(text="▶", style="StepOn.TLabel")
                    self._current_step = val
                    self.progress["value"] = [k for k, _ in core.STEPS].index(val)
                elif kind == "log":
                    if val.strip() and not val.startswith("<Element"):
                        self.last_line.configure(text=val.strip()[:110])
                elif kind == "done":
                    self.report_path = val
                    self.btn_close.configure(state="normal")
                    self.show(3)
                elif kind == "error":
                    if self._current_step:
                        self.step_rows[self._current_step].configure(text="✗", style="Bad.TLabel")
                    self.last_line.configure(text=val, style="Bad.TLabel")
                    self.btn_close.configure(state="normal", text="Close")
                    self.btn_back.configure(state="normal")
        except queue.Empty:
            pass
        self.after(50, self._pump)

    # ---------- page 4 ----------
    def _page_done(self):
        b = self.body
        ttk.Label(b, text="✓  Your report is ready", style="H1.TLabel").pack(anchor="w")
        ttk.Label(b, style="Muted.TLabel", text="Send this file to the person helping you with your issue.",
                  ).pack(anchor="w", pady=(4, 14))
        box = ttk.Frame(b, padding=10, relief="groove")
        box.pack(fill="x")
        ttk.Label(box, text=self.report_path.name, font=("Segoe UI Semibold", 10)).pack(anchor="w")
        ttk.Label(box, text=str(self.report_path.parent), style="Muted.TLabel", wraplength=600).pack(anchor="w")
        try:
            ttk.Label(box, text=core.human_size(self.report_path.stat().st_size), style="Muted.TLabel").pack(anchor="w")
        except OSError:
            pass
        row = ttk.Frame(b)
        row.pack(anchor="w", pady=12)
        ttk.Button(row, text="Show in folder", command=lambda: core.reveal_in_explorer(self.report_path)).pack(side="left")
        ttk.Button(row, text="Copy file path", command=self._copy).pack(side="left", padx=6)
        ttk.Label(b, style="Muted.TLabel", wraplength=600, justify="left",
                  text="Too big for Discord? Upload it to Google Drive and share the link.\n"
                       "Nothing has been sent anywhere. You can open the zip and check what's inside.").pack(anchor="w")
        self._nav(back=False, next_text="Finish", close_text="Close")

    def _copy(self):
        self.clipboard_clear()
        self.clipboard_append(str(self.report_path))


if __name__ == "__main__":
    Wizard().mainloop()
