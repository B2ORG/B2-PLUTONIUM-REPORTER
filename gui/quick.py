"""Draft C - Quick cards.

Big clickable cards, no Next buttons. Clicking a choice moves on; picking the
crash or game starts collection right away. The Plutonium folder sits at the
top of the first screen and can be typed, pasted, browsed or auto-detected.
Run from repo root:  python -m gui.quick
"""
from __future__ import annotations

import os
import queue
import time
import tkinter as tk
from pathlib import Path
from tkinter import filedialog, ttk
from typing import Callable, Optional

from Game import Game
from gui import core

BG = "#16171d"
CARD = "#22242d"
CARD_HOVER = "#2d3040"
BORDER = "#343746"
ACCENT = "#7c5cff"
TEXT = "#eceef4"
MUTED = "#9a9fb0"
OK = "#4ade80"
BAD = "#f87171"

F_TITLE = ("Segoe UI Semibold", 20)
F_CARD = ("Segoe UI Semibold", 13)
F_BODY = ("Segoe UI", 10)
F_SMALL = ("Segoe UI", 9)


class Card(tk.Frame):
    def __init__(self, parent, title: str, subtitle: str, on_click: Callable[[], None],
                 badge: str = "", height: int = 0):
        super().__init__(parent, bg=CARD, highlightthickness=1, highlightbackground=BORDER,
                         cursor="hand2", padx=16, pady=12)
        if height:
            self.configure(height=height)
            self.pack_propagate(False)
        top = tk.Frame(self, bg=CARD)
        top.pack(fill="x")
        self._t = tk.Label(top, text=title, font=F_CARD, fg=TEXT, bg=CARD, anchor="w")
        self._t.pack(side="left")
        self._b = tk.Label(top, text=badge, font=F_SMALL, fg=ACCENT, bg=CARD)
        self._b.pack(side="right")
        self._s = tk.Label(self, text=subtitle, font=F_BODY, fg=MUTED, bg=CARD, anchor="w", justify="left")
        self._s.pack(fill="x", pady=(2, 0))
        self._click = on_click
        for w in (self, top, self._t, self._b, self._s):
            w.bind("<Enter>", lambda e: self._paint(CARD_HOVER, ACCENT))
            w.bind("<Leave>", lambda e: self._paint(CARD, BORDER))
            w.bind("<Button-1>", lambda e: self._click())

    def _paint(self, bg, border):
        self.configure(bg=bg, highlightbackground=border)
        for w in self.winfo_children() + self.winfo_children()[0].winfo_children():
            w.configure(bg=bg)


class Spinner(tk.Canvas):
    """Rotating arc driven by the Tk event loop, so it keeps moving while a step blocks the worker thread."""

    SIZE = 22

    def __init__(self, parent):
        super().__init__(parent, width=self.SIZE, height=self.SIZE, bg=BG, highlightthickness=0)
        pad = 3
        box = (pad, pad, self.SIZE - pad, self.SIZE - pad)
        self.create_oval(*box, outline=CARD_HOVER, width=3)
        self._arc = self.create_arc(*box, start=90, extent=100, style="arc", outline=ACCENT, width=3)
        self._angle = 90
        self._job = None

    def start(self):
        if self._job is None:
            self._spin()

    def stop(self):
        if self._job is not None:
            self.after_cancel(self._job)
            self._job = None

    def _spin(self):
        self._angle = (self._angle - 12) % 360
        self.itemconfigure(self._arc, start=self._angle)
        self._job = self.after(30, self._spin)


def link(parent, text, cmd):
    lbl = tk.Label(parent, text=text, font=F_BODY, fg=ACCENT, bg=BG, cursor="hand2")
    lbl.bind("<Button-1>", lambda e: cmd())
    return lbl


def button(parent, text, cmd, primary=False):
    return tk.Button(parent, text=text, command=cmd, font=("Segoe UI Semibold", 10),
                     fg="white" if primary else TEXT, bg=ACCENT if primary else CARD,
                     activebackground=CARD_HOVER, activeforeground=TEXT, relief="flat",
                     padx=16, pady=7, cursor="hand2", bd=0)


class Quick(tk.Tk):
    def __init__(self):
        super().__init__()
        self.title("Plutonium Reporter")
        self.geometry("560x560")
        self.minsize(520, 500)
        self.configure(bg=BG)
        try:
            self.iconbitmap(str(core.resource_path("gear-fill.ico")))
        except tk.TclError:
            pass
        st = ttk.Style(self)
        st.theme_use("clam")
        st.configure("Q.Horizontal.TProgressbar", troughcolor=CARD, background=ACCENT,
                     bordercolor=BG, lightcolor=ACCENT, darkcolor=ACCENT, thickness=8)
        st.configure("Q.TCombobox", fieldbackground=CARD, background=CARD, foreground=TEXT,
                     bordercolor=BORDER, lightcolor=CARD, darkcolor=CARD, arrowcolor=MUTED,
                     insertcolor=TEXT, selectbackground=ACCENT, selectforeground="white", padding=(6, 6))
        st.map("Q.TCombobox",
               fieldbackground=[("readonly", CARD)],
               background=[("active", CARD_HOVER), ("pressed", CARD_HOVER)],
               bordercolor=[("focus", ACCENT)],
               lightcolor=[("focus", ACCENT)],
               darkcolor=[("focus", ACCENT)],
               arrowcolor=[("active", TEXT)])
        # The dropdown list is a plain Tk listbox, styled through the option database
        self.option_add("*TCombobox*Listbox.background", CARD)
        self.option_add("*TCombobox*Listbox.foreground", TEXT)
        self.option_add("*TCombobox*Listbox.selectBackground", ACCENT)
        self.option_add("*TCombobox*Listbox.selectForeground", "white")
        self.option_add("*TCombobox*Listbox.font", F_BODY)
        self.option_add("*TCombobox*Listbox.relief", "flat")

        self.events: "queue.Queue[tuple]" = queue.Queue()
        self.installs = core.find_installs(core.staging_flag())
        self.disc = core.discover(staging=core.staging_flag())
        self.report_path: Optional[Path] = None
        self._applied_path = str(self.disc.root) if self.disc.root else ""
        self.path_text = tk.StringVar(value=self._applied_path)
        self._apply_job = None
        self._step_started = 0.0
        self._tick_job = None

        self.wrap = tk.Frame(self, bg=BG, padx=28, pady=24)
        self.wrap.pack(fill="both", expand=True)
        footer = tk.Frame(self, bg=BG, padx=28, pady=10)
        footer.pack(fill="x", side="bottom")
        self.footer_lbl = tk.Label(footer, text="", font=F_SMALL, fg=MUTED, bg=BG, anchor="w")
        self.footer_lbl.pack(side="left")
        tk.Label(footer, text=f"v{core.VERSION}", font=F_SMALL, fg=BORDER, bg=BG).pack(side="right")

        self.history: list[Callable[[], None]] = []
        self._start()
        self.after(50, self._pump)

    # ---------- helpers ----------
    def _screen(self, title: str, subtitle: str = "", back: bool = True):
        for w in self.wrap.winfo_children():
            w.destroy()
        head = tk.Frame(self.wrap, bg=BG)
        head.pack(fill="x")
        if back and len(self.history) > 1:
            link(head, "← Back", self._back).pack(anchor="w", pady=(0, 6))
        tk.Label(head, text=title, font=F_TITLE, fg=TEXT, bg=BG, anchor="w").pack(fill="x")
        if subtitle:
            tk.Label(head, text=subtitle, font=F_BODY, fg=MUTED, bg=BG, anchor="w", justify="left",
                     wraplength=490).pack(fill="x", pady=(4, 0))
        body = tk.Frame(self.wrap, bg=BG)
        body.pack(fill="both", expand=True, pady=(18, 0))
        if self.disc.root:
            self.footer_lbl.configure(text=f"Plutonium: {self.disc.root}")
        return body

    def _go(self, screen: Callable[[], None]):
        self.history.append(screen)
        screen()

    def _back(self):
        self.history.pop()
        self.history[-1]()

    # ---------- screens ----------
    def _start(self):
        self.history.clear()
        self._go(self._s_what)

    def _s_what(self):
        for w in self.wrap.winfo_children():
            w.destroy()
        self.footer_lbl.configure(text="")

        # Plutonium folder, always editable
        tk.Label(self.wrap, text="PLUTONIUM FOLDER", font=("Segoe UI Semibold", 8), fg=MUTED, bg=BG,
                 anchor="w").pack(fill="x")
        row = tk.Frame(self.wrap, bg=BG)
        row.pack(fill="x", pady=(4, 0))
        # Editable dropdown: lists every install found (auto-detect order), still accepts typed or pasted paths
        entry = ttk.Combobox(row, textvariable=self.path_text, font=F_BODY, style="Q.TCombobox",
                             values=[str(p) for p in self.installs])
        entry.pack(side="left", fill="x", expand=True)
        entry.bind("<<ComboboxSelected>>", lambda e: self._apply_path(force=True))
        entry.bind("<Return>", lambda e: self._apply_path(force=True))
        entry.bind("<KeyRelease>", lambda e: self._schedule_apply())
        button(row, "Browse...", self._browse).pack(side="left", padx=(8, 0))
        status_row = tk.Frame(self.wrap, bg=BG)
        status_row.pack(fill="x", pady=(6, 0))
        self.path_status = tk.Label(status_row, font=F_SMALL, bg=BG, anchor="w", justify="left", wraplength=420)
        self.path_status.pack(side="left")
        link(status_row, "Auto-detect", self._autodetect).pack(side="right")
        self.path_entry = entry

        tk.Label(self.wrap, text="What happened?", font=F_TITLE, fg=TEXT, bg=BG, anchor="w").pack(fill="x", pady=(22, 0))
        tk.Label(self.wrap, text="Pick the one that fits. You'll have a report file in under a minute.",
                 font=F_BODY, fg=MUTED, bg=BG, anchor="w").pack(fill="x", pady=(4, 0))
        self.choices = tk.Frame(self.wrap, bg=BG)
        self.choices.pack(fill="both", expand=True, pady=(18, 0))
        self._render_choices()

    def _render_choices(self):
        d = self.disc
        for w in self.choices.winfo_children():
            w.destroy()

        if not d.found:
            self.path_status.configure(fg=BAD, text="✗  Not a Plutonium folder. Pick the launcher folder, "
                                                    "not your game folder.")
            return
        if not d.anything_to_collect:
            self.path_status.configure(fg=BAD, text="✗  Plutonium found, but there are no logs or crash files yet.")
            return
        games = ", ".join(core.GAME_SHORT[g] for g, ok in d.has_logs.items() if ok) or "no games"
        n = len(d.crashes)
        self.path_status.configure(fg=OK, text=f"✓  Found  ·  {n} crash{'es' if n != 1 else ''}  ·  logs for {games}")

        if n:
            newest = d.crashes[0]
            sub = f"{n} crash{'es' if n > 1 else ''} found. Latest: {newest.title()}, {newest.ago_text()}"
            Card(self.choices, "My game crashed", sub, lambda: self._go(self._s_crashes),
                 badge="→").pack(fill="x", pady=(0, 10))
        Card(self.choices, "Something else went wrong",
             "Lag, freezing, errors, mods acting up, or a crash that isn't listed",
             lambda: self._go(self._s_game), badge="→").pack(fill="x")

    def _schedule_apply(self):
        if self._apply_job:
            self.after_cancel(self._apply_job)
            self._apply_job = None
        if self.path_text.get().strip().strip('"') == self._applied_path:
            return
        # Hide the choices while the path is being edited so nobody clicks a stale card
        for w in self.choices.winfo_children():
            w.destroy()
        self.path_status.configure(fg=MUTED, text="Checking folder...")
        self._apply_job = self.after(400, self._apply_path)

    def _apply_path(self, force: bool = False):
        self._apply_job = None
        text = self.path_text.get().strip().strip('"')
        if not force and text == self._applied_path:
            return
        self._applied_path = text
        if text:
            # Accept %LOCALAPPDATA%\Plutonium, %USERPROFILE%\..., ~\...
            self.disc = core.discover(Path(os.path.expandvars(os.path.expanduser(text))))
        else:
            self.disc = core.Discovery(None, [])
        self._render_choices()

    def _browse(self):
        start = os.path.expandvars(os.path.expanduser(self.path_text.get().strip().strip('"')))
        chosen = filedialog.askdirectory(title="Select the Plutonium folder",
                                         initialdir=start if start and Path(start).is_dir() else None)
        if chosen:
            self.path_text.set(str(Path(chosen)))
            self._apply_path(force=True)

    def _autodetect(self):
        self.installs = core.find_installs(core.staging_flag())
        self.path_entry.configure(values=[str(p) for p in self.installs])
        self.disc = core.discover(staging=core.staging_flag())
        self._applied_path = str(self.disc.root) if self.disc.root else ""
        self.path_text.set(self._applied_path)
        self._render_choices()
        if not self.disc.found:
            self.path_status.configure(text="✗  Couldn't find Plutonium automatically. Use Browse to pick its folder.")

    def _s_crashes(self):
        body = self._screen("Which crash?", "Newest first. Click one to start.")
        link(body, "My crash isn't here", lambda: self._go(self._s_game)).pack(side="bottom", anchor="w", pady=(8, 0))
        canvas = tk.Canvas(body, bg=BG, highlightthickness=0)
        sb = ttk.Scrollbar(body, orient="vertical", command=canvas.yview)
        inner = tk.Frame(canvas, bg=BG)
        win = canvas.create_window((0, 0), window=inner, anchor="nw")
        inner.bind("<Configure>", lambda e: canvas.configure(scrollregion=canvas.bbox("all")))
        canvas.bind("<Configure>", lambda e: canvas.itemconfigure(win, width=e.width))
        canvas.configure(yscrollcommand=sb.set)
        canvas.bind_all("<MouseWheel>", lambda e: canvas.yview_scroll(int(-e.delta / 120), "units"))
        canvas.pack(side="left", fill="both", expand=True)
        if len(self.disc.crashes) > 4:
            sb.pack(side="right", fill="y")
        for c in self.disc.crashes:
            Card(inner, c.title(), f"{c.when_text()}   ·   Plutonium {c.revision}   ·   {core.human_size(c.total_bytes)}",
                 lambda c=c: self._start_report(c, None), badge=c.ago_text()).pack(fill="x", pady=(0, 8))

    def _s_game(self):
        self.unbind_all("<MouseWheel>")
        body = self._screen("Which game?", "Click the game where the problem happened.")
        for g, sub in [(Game.T4, "World at War · T4"), (Game.T5, "Black Ops · T5"), (Game.T6, "Black Ops II · T6")]:
            has = self.disc.has_logs.get(g)
            Card(body, core.GAME_NAMES[g], sub + ("" if has else "   ·   no recent logs found"),
                 lambda g=g: self._start_report(None, g)).pack(fill="x", pady=(0, 10))

    def _start_report(self, crash: Optional[core.CrashEvent], game: Optional[Game]):
        self.unbind_all("<MouseWheel>")
        self.history.clear()
        what = crash.title() if crash else core.GAME_SHORT[game]
        body = self._screen("Collecting...", f"Building a report for {what}. This can take a minute.", back=False)
        head = tk.Frame(body, bg=BG)
        head.pack(fill="x", pady=(10, 8))
        self.spinner = Spinner(head)
        self.spinner.pack(side="left", padx=(0, 10))
        self.status = tk.Label(head, text="Starting", font=("Segoe UI Semibold", 12), fg=TEXT, bg=BG, anchor="w")
        self.status.pack(side="left")
        self.elapsed = tk.Label(head, text="", font=F_SMALL, fg=MUTED, bg=BG)
        self.elapsed.pack(side="right")
        self.bar = ttk.Progressbar(body, style="Q.Horizontal.TProgressbar", maximum=len(core.STEPS))
        self.bar.pack(fill="x")
        self.detail = tk.Label(body, text="", font=F_SMALL, fg=MUTED, bg=BG, anchor="w")
        self.detail.pack(fill="x", pady=(8, 0))
        self.spinner.start()
        self._step_started = time.monotonic()
        self._tick()
        core.run_report(core.ReportRequest(self.disc.root, crash, game, all_events=core.all_events_flag()),
                        on_step=lambda k: self.events.put(("step", k)),
                        on_log=lambda s: self.events.put(("log", s)),
                        on_done=lambda p: self.events.put(("done", p)),
                        on_error=lambda m: self.events.put(("error", m)))

    def _s_done(self):
        p = self.report_path
        body = self._screen("Report ready", "", back=False)
        tk.Label(body, text="✓", font=("Segoe UI", 44), fg=OK, bg=BG).pack(anchor="w")
        size = core.human_size(p.stat().st_size) if p.exists() else ""
        tk.Label(body, text=f"{p.name}   {size}", font=F_CARD, fg=TEXT, bg=BG, anchor="w").pack(fill="x")
        tk.Label(body, text=str(p.parent), font=F_SMALL, fg=MUTED, bg=BG, anchor="w", justify="left",
                 wraplength=490).pack(fill="x", pady=(2, 16))
        row = tk.Frame(body, bg=BG)
        row.pack(anchor="w")
        button(row, "Show in folder", lambda: core.reveal_in_explorer(p), primary=True).pack(side="left")
        button(row, "Copy path", self._copy).pack(side="left", padx=8)
        button(row, "Close", self.destroy).pack(side="left")
        tk.Label(body, text="Send the zip to whoever is helping you. If it's too big for Discord, "
                            "use Google Drive. Nothing was uploaded anywhere.",
                 font=F_BODY, fg=MUTED, bg=BG, wraplength=490, justify="left", anchor="w").pack(fill="x", pady=(20, 0))

    def _s_error(self, msg: str):
        body = self._screen("Something went wrong", "", back=False)
        tk.Label(body, text=msg, font=F_BODY, fg=BAD, bg=BG, wraplength=490, justify="left", anchor="w").pack(fill="x")
        row = tk.Frame(body, bg=BG)
        row.pack(anchor="w", pady=16)
        button(row, "Try again", lambda: (self.history.clear(), self._start()), primary=True).pack(side="left")
        button(row, "Close", self.destroy).pack(side="left", padx=8)

    # ---------- events ----------
    def _pump(self):
        try:
            while True:
                kind, val = self.events.get_nowait()
                if kind == "step":
                    keys = [k for k, _ in core.STEPS]
                    self.bar["value"] = keys.index(val)
                    self.status.configure(text=dict(core.STEPS)[val])
                    self._step_started = time.monotonic()
                elif kind == "log":
                    if val.strip() and not val.startswith("<Element"):
                        self.detail.configure(text=val.strip()[:90])
                elif kind == "done":
                    self._stop_activity()
                    self.report_path = val
                    self._s_done()
                elif kind == "error":
                    self._stop_activity()
                    self._s_error(val)
        except queue.Empty:
            pass
        self.after(50, self._pump)

    def _tick(self):
        """Per-step elapsed time; together with the spinner it shows the app is alive during slow steps."""
        secs = int(time.monotonic() - self._step_started)
        self.elapsed.configure(text=f"{secs} s" if secs >= 2 else "")
        self._tick_job = self.after(250, self._tick)

    def _stop_activity(self):
        if self._tick_job:
            self.after_cancel(self._tick_job)
            self._tick_job = None
        self.spinner.stop()

    def _copy(self):
        self.clipboard_clear()
        self.clipboard_append(str(self.report_path))


if __name__ == "__main__":
    Quick().mainloop()
