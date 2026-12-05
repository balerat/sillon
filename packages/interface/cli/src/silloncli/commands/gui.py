"""`sillon gui`: opens the desktop browser on this project, detached.

The GUI runs as its own process, in its own session, with no terminal: the
command returns at once, and closing the terminal leaves the window open.
What the GUI prints (its log, any crash) goes to a log file instead, which the
command names. `sillon-gui` is the same program attached to the terminal, for
debugging.
"""

import contextlib
import importlib.metadata
import importlib.util
import os
import re
import subprocess
import sys
from pathlib import Path

from silloncore.display import console

# The log is kept to about this size: past it, it moves to `gui.log.1`.
MAX_LOG_BYTES = 1024 * 1024

# A GUI that cannot start (a broken install) fails within this, while a good
# start takes longer: wait this long, no more, before saying it is open.
EARLY_EXIT_SECONDS = 0.25


def add_parser(command_subparser):
    gui_parser = command_subparser.add_parser(
        "gui",
        help="Open the desktop browser on this project (returns at once; "
        "closing the terminal leaves it open).",
    )
    gui_parser.add_argument(
        "path",
        nargs="?",
        default=None,
        help="A path inside the project to open (default: the current directory).",
    )


def log_path() -> Path:
    """Where the detached GUI writes its log, by platform convention."""
    if sys.platform == "darwin":
        return Path.home() / "Library" / "Logs" / "sillon" / "gui.log"
    if os.name == "nt":
        base = Path(os.environ.get("LOCALAPPDATA") or Path.home() / "AppData" / "Local")
        return base / "sillon" / "gui.log"
    state = os.environ.get("XDG_STATE_HOME") or Path.home() / ".local" / "state"
    return Path(state) / "sillon" / "gui.log"


# What the `gui` extra installs, should sillon's metadata be unreadable.
_GUI_REQUIREMENTS = ("PySide6", "silx", "matplotlib", "qtawesome", "PyOpenGL", "pygments")


def _gui_requirements() -> list:
    """The distributions of sillon's `gui` extra, from the installed metadata,
    so this never drifts from pyproject.toml."""
    try:
        requires = importlib.metadata.requires("sillon") or []
    except importlib.metadata.PackageNotFoundError:
        return list(_GUI_REQUIREMENTS)
    names = [
        re.match(r"[A-Za-z0-9_.\-]+", spec).group(0)
        for spec in requires
        if re.search(r"""extra\s*==\s*["']gui["']""", spec)
    ]
    return names or list(_GUI_REQUIREMENTS)


def missing_gui_packages() -> list:
    """The packages the GUI needs that this Python lacks (empty when it can run).

    A plain `pip install sillon` has no GUI, and a virtual environment may hold
    some of its libraries for other reasons (PySide6, silx) but not the rest:
    checking only some lets the window die on start, its error in a log.
    """
    missing = []
    for name in _gui_requirements():
        try:
            importlib.metadata.version(name)
        except importlib.metadata.PackageNotFoundError:
            missing.append(name)
    if importlib.util.find_spec("sillongui") is None:
        missing.insert(0, "sillongui")
    return missing


def no_display_reason() -> str | None:
    """Why a window cannot open here, if that is known before trying.

    On Linux and the BSDs a window needs an X11 or Wayland display: over a
    plain SSH session there is none, and Qt would abort after its imports,
    too late for the early-exit check to see.
    """
    if sys.platform in ("darwin", "win32") or os.environ.get("QT_QPA_PLATFORM"):
        return None
    if os.environ.get("DISPLAY") or os.environ.get("WAYLAND_DISPLAY"):
        return None
    return "there is no display here (no DISPLAY or WAYLAND_DISPLAY)"


def interpreter() -> str:
    """The Python to run the GUI with: on Windows `pythonw.exe`, which opens
    no console window, where it sits beside `python.exe`."""
    if os.name == "nt":
        windowed = Path(sys.executable).with_name("pythonw.exe")
        if windowed.exists():
            return str(windowed)
    return sys.executable


def launch(path: Path, log: Path) -> subprocess.Popen:
    """Starts `python -m sillongui path`, detached, its output into `log`."""
    log.parent.mkdir(parents=True, exist_ok=True)
    if log.exists() and log.stat().st_size > MAX_LOG_BYTES:
        # On Windows another window may still write to it: rotate next time.
        with contextlib.suppress(OSError):
            log.replace(log.with_name(log.name + ".1"))

    options = {}
    if os.name == "nt":
        options["creationflags"] = (
            subprocess.DETACHED_PROCESS | subprocess.CREATE_NEW_PROCESS_GROUP
        )
    else:
        options["start_new_session"] = True  # no SIGHUP when the terminal closes
    with open(log, "ab") as out:
        out.write(f"\n--- sillon gui {path}\n".encode())
        out.flush()
        return subprocess.Popen(
            [interpreter(), "-m", "sillongui", str(path)],
            stdin=subprocess.DEVNULL,
            stdout=out,
            stderr=subprocess.STDOUT,
            cwd=str(path),
            close_fds=True,
            **options,
        )


def command(engine, storage_root, args):
    """CLI GUI Command Handler"""
    missing = missing_gui_packages()
    if missing:
        console.print(
            "[bold red]✖[/bold red] The GUI's libraries are not all installed "
            f"(missing: {', '.join(missing)}). Install them with:\n"
            "    [cyan]pip install 'sillon\\[gui]'[/cyan]   "
            "[dim](with uv: `uv pip install 'sillon\\[gui]'`)[/dim]",
            highlight=False,
        )
        return {"status": "error", "message": "missing: " + ", ".join(missing)}

    reason = no_display_reason()
    if reason:
        console.print(
            f"[bold red]✖[/bold red] Cannot open a window: {reason}. "
            "Run it on your own machine, or connect with `ssh -X`."
        )
        return {"status": "error", "message": reason}

    path = Path(args.get("path") or Path.cwd()).expanduser().resolve()
    log = log_path()
    process = launch(path, log)
    try:
        code = process.wait(timeout=EARLY_EXIT_SECONDS)
    except subprocess.TimeoutExpired:
        console.print(f"[bold green]✔[/bold green] Opening sillon for [cyan]{path}[/cyan]")
        console.print(f"[dim]  log: {log}[/dim]")
        return {"status": "success", "pid": process.pid, "log": str(log)}

    # Gone already: say why, from the log, rather than leave the user waiting.
    tail = log.read_text(errors="replace").strip().splitlines()[-8:]
    console.print(f"[bold red]✖[/bold red] The GUI exited at once (code {code}):")
    for line in tail:
        console.print(f"  {line}", markup=False, highlight=False)
    return {"status": "error", "code": code, "log": str(log)}
