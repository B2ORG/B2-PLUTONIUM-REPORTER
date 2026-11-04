"""Draft B - Single-page dashboard.

Everything on one screen: folder, detection summary, crash list, game, options,
and a live log. One button to generate. Suits support staff and repeat users.
Run from repo root:  python -m gui.dashboard
"""
from __future__ import annotations

import queue
import tkinter as tk
from pathlib import Path
from tkinter import filedialog, ttk
from typing import Optional

from Game import Game
from gui import core


class Dashboard(tk.Tk):
    def __init__(self):
        super().__init__()
        self.title(f"B2 Plutonium Reporter {core.VERSION}")
        self.geometry("980x600")
        self.minsize(860, 520)
        try:
            self.iconbitmap(str(core.resource_path("gear-fill.ico")))
        except tk.TclError:
            pass
        st = ttk.Style(self)
        if "vista" in st.theme_names():
            st.theme_use("vista")
        st.configure("Sec.TLabelframe.Label", font=("Segoe UI Semibold", 10))
        st.configure("Muted.TLabel", foreground="#5f6368")
        st.configure("Chip.TLabel", padding=(8, 2), background="#e6f4ea", foreground="#137333")
        st.configure("ChipOff.TLabel", padding=(8, 2), background="#f1f3f4", foreground="#80868b")
        st.configure("Big.TButton", font=("Segoe UI Semibold", 11), padding=(10, 8))

        self.events: "queue.Queue[tuple]" = queue.Queue()
        self.staging = tk.BooleanVar(value=core.staging_flag())
        self.all_events = tk.BooleanVar(value=core.all_events_flag())
        self.game = tk.StringVar()
        self.path_var = tk.StringVar()
        self.report_path: Optional[Path] = None
        self.disc = core.discover(staging=self.staging.get())

        self._build()
        self._load_discovery()
        self.after(50, self._pump)

    # ---------- layout ----------
    def _build(self):
        root = ttk.Frame(self, padding=12)
        root.pack(fill="both", expand=True)
        root.columnconfigure(0, weight=5, uniform="c")
        root.columnconfigure(1, weight=4, uniform="c")
        root.rowconfigure(0, weight=1)

        left = ttk.Frame(root)
        left.grid(row=0, column=0, sticky="nsew", padx=(0, 10))
        right = ttk.Frame(root)
        right.grid(row=0, column=1, sticky="nsew")

        # Folder
        f = ttk.Labelframe(left, text="1  Plutonium folder", style="Sec.TLabelframe", padding=10)
        f.pack(fill="x")
        row = ttk.Frame(f)
        row.pack(fill="x")
        ttk.Entry(row, textvariable=self.path_var).pack(side="left", fill="x", expand=True)
        ttk.Button(row, text="Browse...", command=self._browse).pack(side="left", padx=(6, 0))
        ttk.Button(row, text="Detect", command=self._redetect).pack(side="left", padx=(6, 0))
        self.chips = ttk.Frame(f)
        self.chips.pack(fill="x", pady=(8, 0))
        self.path_msg = ttk.Label(f, style="Muted.TLabel", wraplength=480, justify="left")
        self.path_msg.pack(anchor="w", pady=(6, 0))

        # Crash
        c = ttk.Labelframe(left, text="2  Crash  (optional, pick the one you're reporting)",
                           style="Sec.TLabelframe", padding=10)
        c.pack(fill="both", expand=True, pady=10)
        self.tree = ttk.Treeview(c, columns=("game", "when", "ago", "rev", "size"), show="headings",
                                 height=7, selectmode="browse")
        for col, text, w in [("game", "Game", 170), ("when", "Date", 130), ("ago", "", 80),
                             ("rev", "Plutonium", 70), ("size", "Size", 70)]:
            self.tree.heading(col, text=text, anchor="w")
            self.tree.column(col, width=w, anchor="w", stretch=col == "game")
        sb = ttk.Scrollbar(c, orient="vertical", command=self.tree.yview)
        self.tree.configure(yscrollcommand=sb.set)
        self.tree.pack(side="left", fill="both", expand=True)
        sb.pack(side="left", fill="y")
        self.tree.bind("<<TreeviewSelect>>", lambda e: self._sync())
        cb = ttk.Frame(left)
        cb.pack(fill="x", pady=(0, 10))
        ttk.Button(cb, text="Clear selection (not a crash)", command=self._clear_crash).pack(side="left")
        self.crash_hint = ttk.Label(cb, style="Muted.TLabel")
        self.crash_hint.pack(side="left", padx=10)

        # Game
        g = ttk.Labelframe(left, text="3  Game", style="Sec.TLabelframe", padding=10)
        g.pack(fill="x")
        self.game_rbs = []
        for gm in Game:
            rb = ttk.Radiobutton(g, text=core.GAME_SHORT[gm], value=gm.value, variable=self.game, command=self._sync)
            rb.pack(side="left", padx=(0, 16))
            self.game_rbs.append(rb)

        # Options + action
        o = ttk.Frame(left)
        o.pack(fill="x", pady=(10, 0))
        ttk.Checkbutton(o, text="Include all-time crash events", variable=self.all_events).pack(side="left")
        ttk.Checkbutton(o, text="Staging build", variable=self.staging, command=self._redetect).pack(side="left", padx=12)
        self.btn = ttk.Button(o, text="Generate report", style="Big.TButton", command=self._run)
        self.btn.pack(side="right")

        # Right: progress + log + result
        p = ttk.Labelframe(right, text="Progress", style="Sec.TLabelframe", padding=10)
        p.pack(fill="both", expand=True)
        self.prog = ttk.Progressbar(p, maximum=len(core.STEPS))
        self.prog.pack(fill="x")
        self.prog_lbl = ttk.Label(p, text="Ready", style="Muted.TLabel")
        self.prog_lbl.pack(anchor="w", pady=(4, 6))
        self.log = tk.Text(p, height=10, wrap="none", font=("Consolas", 9), bg="#1e1e1e", fg="#d4d4d4",
                           insertbackground="#d4d4d4", relief="flat", padx=6, pady=4)
        self.log.tag_configure("head", foreground="#4fc1ff")
        self.log.tag_configure("warn", foreground="#f48771")
        self.log.pack(fill="both", expand=True)
        self.log.configure(state="disabled")

        self.result = ttk.Labelframe(right, text="Report", style="Sec.TLabelframe", padding=10)
        self.result_lbl = ttk.Label(self.result, wraplength=360, justify="left")
        self.result_lbl.pack(anchor="w")
        rb = ttk.Frame(self.result)
        rb.pack(anchor="w", pady=(8, 0))
        ttk.Button(rb, text="Show in folder", command=lambda: core.reveal_in_explorer(self.report_path)).pack(side="left")
        ttk.Button(rb, text="Copy path", command=self._copy).pack(side="left", padx=6)

    # ---------- discovery ----------
    def _load_discovery(self):
        d = self.disc
        self.path_var.set(str(d.root) if d.root else "")
        for w in self.chips.winfo_children():
            w.destroy()
        if d.found:
            chips = [(f"{len(d.crashes)} crash{'es' if len(d.crashes) != 1 else ''}", bool(d.crashes))]
            chips += [(f"{core.GAME_SHORT[g]} logs", ok) for g, ok in d.has_logs.items()]
            for text, on in chips:
                ttk.Label(self.chips, text=("✓ " if on else "– ") + text,
                          style="Chip.TLabel" if on else "ChipOff.TLabel").pack(side="left", padx=(0, 6))
            if not d.anything_to_collect:
                self.path_msg.configure(text="No logs or crash files to collect in this folder.")
            else:
                self.path_msg.configure(text="")
        else:
            self.path_msg.configure(text="Plutonium not found in: " + "; ".join(str(p) for p in d.searched)
                                    + ". Browse to the Plutonium folder (not the game folder).")
        self.tree.delete(*self.tree.get_children())
        for i, c in enumerate(d.crashes):
            self.tree.insert("", "end", iid=str(i),
                             values=(c.title(), c.when_text(), c.ago_text(), c.revision, core.human_size(c.total_bytes)))
        self._sync()

    def _browse(self):
        chosen = filedialog.askdirectory(title="Select the Plutonium folder")
        if chosen:
            self.disc = core.discover(Path(chosen))
            self._load_discovery()

    def _redetect(self):
        typed = self.path_var.get().strip()
        if typed and Path(typed).exists() and core.is_plutonium_dir(Path(typed)) and self.disc.root != Path(typed):
            self.disc = core.discover(Path(typed))
        else:
            self.disc = core.discover(staging=self.staging.get())
        self._load_discovery()

    def _clear_crash(self):
        self.tree.selection_remove(*self.tree.selection())
        self._sync()

    def _selected_crash(self) -> Optional[core.CrashEvent]:
        sel = self.tree.selection()
        return self.disc.crashes[int(sel[0])] if sel else None

    def _sync(self):
        crash = self._selected_crash()
        if crash:
            self.game.set(crash.game.value)
            self.crash_hint.configure(text=f"Game set from crash: {core.GAME_SHORT[crash.game]}")
        else:
            self.crash_hint.configure(text="No crash selected, choose the game below")
        for rb in self.game_rbs:
            rb.configure(state="disabled" if crash else "normal")
        ready = self.disc.found and self.disc.anything_to_collect and bool(self.game.get())
        self.btn.configure(state="normal" if ready else "disabled")

    # ---------- run ----------
    def _run(self):
        crash = self._selected_crash()
        req = core.ReportRequest(self.disc.root, crash, None if crash else Game(self.game.get()),
                                 all_events=self.all_events.get())
        self.btn.configure(state="disabled", text="Working...")
        self.result.pack_forget()
        self.log.configure(state="normal")
        self.log.delete("1.0", "end")
        self.log.configure(state="disabled")
        self.prog["value"] = 0
        core.run_report(req,
                        on_step=lambda k: self.events.put(("step", k)),
                        on_log=lambda s: self.events.put(("log", s)),
                        on_done=lambda p: self.events.put(("done", p)),
                        on_error=lambda m: self.events.put(("error", m)))

    def _append(self, line: str):
        tag = "head" if line and not line.startswith(("\t", " ")) else ("warn" if "WARNING" in line or "Error" in line else "")
        self.log.configure(state="normal")
        self.log.insert("end", line.replace("\t", "  ") + "\n", tag)
        self.log.see("end")
        self.log.configure(state="disabled")

    def _pump(self):
        try:
            while True:
                kind, val = self.events.get_nowait()
                if kind == "step":
                    keys = [k for k, _ in core.STEPS]
                    self.prog["value"] = keys.index(val)
                    self.prog_lbl.configure(text=dict(core.STEPS)[val] + "...")
                elif kind == "log":
                    if not val.startswith("<Element"):
                        self._append(val)
                elif kind == "done":
                    self.report_path = val
                    self.prog["value"] = len(core.STEPS)
                    self.prog_lbl.configure(text="Done")
                    size = core.human_size(val.stat().st_size) if val.exists() else ""
                    self.result_lbl.configure(text=f"✓  {val.name}  ({size})\n{val.parent}\n\n"
                                                   "Send this zip to the person handling your issue.")
                    self.result.pack(fill="x", pady=(10, 0))
                    self.btn.configure(text="Generate again")
                    self._sync()
                elif kind == "error":
                    self.prog_lbl.configure(text="Failed: " + val)
                    self._append("ERROR: " + val)
                    self.btn.configure(text="Generate report")
                    self._sync()
        except queue.Empty:
            pass
        self.after(50, self._pump)

    def _copy(self):
        self.clipboard_clear()
        self.clipboard_append(str(self.report_path))


if __name__ == "__main__":
    Dashboard().mainloop()
