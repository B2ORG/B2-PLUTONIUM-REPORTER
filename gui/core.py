"""Shared, UI-agnostic glue between the GUI drafts and the existing App pipeline.

App.py is not modified. The GUI subclass below only replaces the interactive
prompts (path, crashdump, game) with values chosen in the window, and reports
progress per pipeline step. Everything else runs through the original code.
"""
from __future__ import annotations

import contextlib
import datetime as dt
import io
import os
import re
import sys
import threading
from dataclasses import dataclass, field
from pathlib import Path
from typing import Callable, Optional

import App as app_module
from App import App
from Crashdump import Crashdump
from Game import Game
from Plutonium import Plutonium

from main import VERSION

GAME_NAMES = {
    Game.T4: "Call of Duty: World at War",
    Game.T5: "Call of Duty: Black Ops",
    Game.T6: "Call of Duty: Black Ops II",
}

GAME_SHORT = {Game.T4: "World at War", Game.T5: "Black Ops", Game.T6: "Black Ops II"}

MODE_NAMES = {"sp": "Campaign / Zombies", "mp": "Multiplayer", "zm": "Zombies"}

# (key, label) in pipeline order
STEPS = [
    ("path", "Locate Plutonium"),
    ("logs", "Plutonium logs"),
    ("configs", "Configs"),
    ("hashes", "File checksums"),
    ("hardware", "Hardware info"),
    ("events", "Windows event log"),
    ("power", "Power settings"),
    ("report", "Write report"),
]


@dataclass
class CrashEvent:
    """One crash = all files that share the same plutonium-rXXXX-tXxx-date prefix."""
    common: str
    dumps: list[Crashdump]
    total_bytes: int

    @property
    def first(self) -> Crashdump:
        return self.dumps[0]

    @property
    def game(self) -> Game:
        return self.first.get_game()

    @property
    def when(self) -> dt.datetime:
        return self.first.get_datetime()

    @property
    def revision(self) -> str:
        return self.common.split("-")[1]

    @property
    def mode_code(self) -> str:
        return self.common.split("-")[2]  # e.g. t6zm

    def title(self) -> str:
        mode = MODE_NAMES.get(self.mode_code[2:], self.mode_code[2:])
        return f"{GAME_SHORT[self.game]} · {mode}"

    def when_text(self) -> str:
        return self.when.strftime("%d %b %Y, %H:%M")

    def ago_text(self) -> str:
        delta = dt.datetime.now() - self.when
        if delta.days >= 2:
            return f"{delta.days} days ago"
        if delta.days == 1:
            return "yesterday"
        hours = delta.seconds // 3600
        if hours >= 1:
            return f"{hours} h ago"
        return f"{max(delta.seconds // 60, 1)} min ago"


@dataclass
class Discovery:
    root: Optional[Path]
    searched: list[Path]
    has_crashdumps: bool = False
    has_logs: dict[Game, bool] = field(default_factory=dict)
    crashes: list[CrashEvent] = field(default_factory=list)

    @property
    def found(self) -> bool:
        return self.root is not None

    @property
    def anything_to_collect(self) -> bool:
        return self.has_crashdumps or any(self.has_logs.values())


def candidate_paths(staging: bool) -> list[Path]:
    return Plutonium.candidate_roots(staging)


def is_plutonium_dir(path: Path) -> bool:
    return Plutonium().set_root(path).is_valid_plutonium_directory()


def find_installs(staging: bool = False) -> list[Path]:
    """Every valid Plutonium folder among the candidates, in auto-detect order."""
    found: list[Path] = []
    seen: set[str] = set()
    for p in candidate_paths(staging):
        key = os.path.normcase(str(p.resolve()))
        if key not in seen and is_plutonium_dir(p):
            seen.add(key)
            found.append(p)
    return found


def discover(root: Optional[Path] = None, staging: bool = False) -> Discovery:
    searched = [root] if root else candidate_paths(staging)
    found = next((p for p in searched if p and is_plutonium_dir(p)), None)
    disc = Discovery(found, searched)
    if not found:
        return disc

    pluto = Plutonium().set_root(found)
    _fill_flags(pluto, disc)
    disc.crashes = _list_crashes(pluto) if disc.has_crashdumps else []
    return disc


def _fill_flags(pluto: Plutonium, disc: Discovery) -> None:
    # Mirrors the checks at the end of App.set_plutonium_path
    disc.has_crashdumps = bool(pluto.path_crashdumps().exists() and len(list(pluto.path_crashdumps().iterdir())))
    disc.has_logs = {
        Game.T4: bool(pluto.path_main_for(Game.T4).exists() and len(list(pluto.path_main_for(Game.T4).glob("console.log*")))),
        Game.T5: bool(pluto.path_main_for(Game.T5).exists() and len(list(pluto.path_main_for(Game.T5).glob("console.log*")))),
        Game.T6: bool(pluto.path_main_for(Game.T6).exists() and len(list(pluto.path_main_for(Game.T6).glob("console_zm.log*")))),
    }


def _list_crashes(pluto: Plutonium) -> list[CrashEvent]:
    # Same grouping as App._select_crashdump: one entry per common file prefix
    groups: dict[str, list[Crashdump]] = {}
    sizes: dict[str, int] = {}
    for dump in pluto.path_crashdumps().iterdir():
        match: Optional[re.Match] = re.search(Crashdump.get_common_exp(), str(dump))
        if match is None:
            continue
        try:
            parsed = Crashdump.from_filename(dump.name)
        except Exception:
            continue
        common = match.group(1)
        groups.setdefault(common, []).append(parsed)
        try:
            sizes[common] = sizes.get(common, 0) + dump.stat().st_size
        except OSError:
            pass
    events = [CrashEvent(c, d, sizes.get(c, 0)) for c, d in groups.items()]
    events.sort(key=lambda e: e.when, reverse=True)
    return events


def human_size(n: int) -> str:
    for unit in ("B", "KB", "MB", "GB"):
        if n < 1024 or unit == "GB":
            return f"{n:.0f} {unit}" if unit == "B" else f"{n:.1f} {unit}"
        n /= 1024
    return f"{n} B"


@dataclass
class ReportRequest:
    root: Path
    crash: Optional[CrashEvent]  # None = "not a crash / crash not listed"
    game: Optional[Game]  # required when crash is None
    all_events: bool = False
    output_dir: Path = field(default_factory=Path.cwd)


class ReportCancelled(Exception):
    pass


class _GuiApp(App):
    """App with the three console prompts answered by the GUI."""

    def __init__(self, req: ReportRequest, on_step: Callable[[str], None]):
        super().__init__(VERSION)
        self._req = req
        self._on_step = on_step
        self._runtime_alltime_events = req.all_events

    def set_plutonium_path(self):
        self._on_step("path")
        print("Finding Plutonium path")
        self._plutonium.set_root(self._req.root)
        print(f"\tSet Plutonium root path to: {self._plutonium.get_root()}")
        disc = Discovery(self._req.root, [self._req.root])
        _fill_flags(self._plutonium, disc)
        self._has_crashdumps = disc.has_crashdumps
        self._has_t4_logs = disc.has_logs[Game.T4]
        self._has_t5_logs = disc.has_logs[Game.T5]
        self._has_t6_logs = disc.has_logs[Game.T6]
        print(f"\tChecked for log presence: crashdumps={self._has_crashdumps} t4={self._has_t4_logs} t5={self._has_t5_logs} t6={self._has_t6_logs}")
        return self

    def _select_crashdump(self):
        if self._req.crash is None:
            return None
        common = self._req.crash.common
        return [d for d in self._req.crash.dumps if d.matches_common(common)]

    def collect_relevant_logs(self):
        self._on_step("logs")
        return super().collect_relevant_logs()

    def collect_configs(self):
        self._on_step("configs")
        return super().collect_configs()

    def collect_file_hashes(self):
        self._on_step("hashes")
        return super().collect_file_hashes()

    def collect_hardware_data(self):
        self._on_step("hardware")
        return super().collect_hardware_data()

    def collect_event_log_entries(self):
        self._on_step("events")
        return super().collect_event_log_entries()

    def collect_power_settings(self):
        self._on_step("power")
        return super().collect_power_settings()

    def compose_report(self, report_path: Path):
        self._on_step("report")
        return super().compose_report(report_path)


class _LineWriter(io.TextIOBase):
    def __init__(self, sink: Callable[[str], None]):
        self._sink = sink
        self._buf = ""

    def write(self, s: str) -> int:
        self._buf += s
        while "\n" in self._buf:
            line, self._buf = self._buf.split("\n", 1)
            self._sink(line)
        return len(s)

    def flush(self) -> None:
        if self._buf:
            self._sink(self._buf)
            self._buf = ""


_GAME_ANSWER = {Game.T4: "1", Game.T5: "2", Game.T6: "3"}


def run_report(
    req: ReportRequest,
    on_step: Callable[[str], None],
    on_log: Callable[[str], None],
    on_done: Callable[[Path], None],
    on_error: Callable[[str], None],
) -> threading.Thread:
    """Run the original pipeline on a worker thread. Callbacks fire on that thread."""

    def answer_prompt(prompt: str = "") -> str:
        # Only reached for the game prompt (crash not chosen) or App.error_if
        if prompt.strip() == ">" and req.game is not None:
            return _GAME_ANSWER[req.game]
        raise ReportCancelled(prompt.strip() or "The reporter asked for input it could not get from the window")

    def work():
        try:
            import pythoncom  # WMI needs COM initialised on this thread
            pythoncom.CoInitialize()
        except ImportError:
            pass

        report_path = req.output_dir / f"b2-report-{int(dt.datetime.now().timestamp())}.zip"
        writer = _LineWriter(on_log)
        app_module.input = answer_prompt  # shadows builtins.input inside App.py only
        try:
            with contextlib.redirect_stdout(writer):
                print(f"B2 PLUTONIUM REPORTER V{VERSION}")
                (_GuiApp(req, on_step)
                    .set_plutonium_path()
                    .collect_relevant_logs()
                    .collect_configs()
                    .collect_file_hashes()
                    .collect_hardware_data()
                    .collect_event_log_entries()
                    .collect_power_settings()
                    .compose_report(report_path))
                writer.flush()
            on_done(report_path)
        except ReportCancelled as exc:
            on_error(str(exc))
        except SystemExit:
            on_error("The reporter stopped early.")
        except Exception as exc:
            import traceback
            on_log(traceback.format_exc())
            on_error(f"{type(exc).__name__}: {exc}")
        finally:
            del app_module.input

    t = threading.Thread(target=work, daemon=True)
    t.start()
    return t


def reveal_in_explorer(path: Path) -> None:
    import subprocess
    subprocess.Popen(["explorer", "/select,", str(path)])


def resource_path(name: str) -> Path:
    """Bundled files live in PyInstaller's extraction dir when frozen, at the repo root otherwise."""
    base = getattr(sys, "_MEIPASS", None)
    root = Path(base) if base else Path(__file__).resolve().parent.parent
    return root / name


def staging_flag() -> bool:
    return "--staging" in sys.argv


def all_events_flag() -> bool:
    return "--all-events" in sys.argv
