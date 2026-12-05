"""`sillon gui` — the desktop browser, started detached from the terminal."""

import subprocess
import sys
from types import SimpleNamespace

import pytest
import silloncli.commands.gui as gui


class FakeProcess:
    pid = 4242

    def __init__(self, args, **options):
        self.args, self.options = args, options
        self.code = None

    def wait(self, timeout=None):
        if self.code is None:
            raise subprocess.TimeoutExpired(self.args, timeout)
        return self.code


@pytest.fixture
def launched(tmp_path, monkeypatch):
    started = []

    def popen(args, **options):
        process = FakeProcess(args, **options)
        started.append(process)
        return process

    monkeypatch.setattr(gui.subprocess, "Popen", popen)
    monkeypatch.setattr(gui, "log_path", lambda: tmp_path / "logs" / "gui.log")
    monkeypatch.setattr(gui, "missing_gui_packages", lambda: [])
    monkeypatch.setattr(gui, "no_display_reason", lambda: None)
    return started


def test_the_gui_starts_detached_with_its_output_in_a_log(launched, tmp_path):
    result = gui.command(None, None, {"path": str(tmp_path)})

    assert result["status"] == "success" and result["pid"] == 4242
    (process,) = launched
    assert process.args == [gui.interpreter(), "-m", "sillongui", str(tmp_path.resolve())]
    assert process.options["stdin"] is subprocess.DEVNULL  # nothing waits on the terminal
    assert process.options["stderr"] is subprocess.STDOUT
    if sys.platform != "win32":
        assert process.options["start_new_session"]  # no hang-up when the terminal closes
    assert f"sillon gui {tmp_path.resolve()}" in (tmp_path / "logs" / "gui.log").read_text()


def test_a_gui_that_dies_at_once_says_why(launched, tmp_path, monkeypatch):
    def popen(args, **options):
        process = FakeProcess(args, **options)
        process.code = 1
        options["stdout"].write(b"ModuleNotFoundError: No module named 'PySide6'\n")
        return process

    monkeypatch.setattr(gui.subprocess, "Popen", popen)
    result = gui.command(None, None, {"path": str(tmp_path)})
    assert result["status"] == "error" and result["code"] == 1


def test_a_missing_gui_is_said_not_launched(launched, monkeypatch, capsys):
    monkeypatch.setattr(gui, "missing_gui_packages", lambda: ["qtawesome", "PyOpenGL"])
    result = gui.command(None, None, {"path": None})
    assert "pip install 'sillon[gui]'" in capsys.readouterr().out
    assert result == {"status": "error", "message": "missing: qtawesome, PyOpenGL"}
    assert launched == []


def test_every_package_of_the_gui_extra_is_checked(monkeypatch):
    # A venv that has PySide6 and silx for other reasons, but not the rest of
    # the extra: the window would die on start, its error hidden in the log.
    from importlib.metadata import PackageNotFoundError

    present = {"PySide6", "silx", "matplotlib", "pygments"}

    def version(name):
        if name not in present:
            raise PackageNotFoundError(name)
        return "1"

    monkeypatch.setattr(gui.importlib.metadata, "version", version)
    assert gui.missing_gui_packages() == ["qtawesome", "PyOpenGL"]


def test_the_gui_requirements_are_read_from_sillons_metadata(monkeypatch):
    monkeypatch.setattr(gui.importlib.metadata, "requires", lambda _: [
        "sqlmodel", 'pandas; extra == "analysis"', 'PySide6>=6.10; extra == "gui"',
        "qtawesome ; extra == 'gui'", 'sillon[analysis,gui]; extra == "dev"',
    ])
    assert gui._gui_requirements() == ["PySide6", "qtawesome"]


def test_a_big_log_is_rotated(launched, tmp_path):
    log = tmp_path / "logs" / "gui.log"
    log.parent.mkdir()
    log.write_bytes(b"x" * (gui.MAX_LOG_BYTES + 1))
    gui.command(None, None, {"path": str(tmp_path)})
    assert (tmp_path / "logs" / "gui.log.1").stat().st_size > gui.MAX_LOG_BYTES
    assert log.stat().st_size < 1000


def test_no_display_is_said_before_launching(launched, monkeypatch):
    monkeypatch.setattr(gui, "no_display_reason", lambda: "there is no display here")
    result = gui.command(None, None, {"path": None})
    assert result["status"] == "error" and launched == []


def test_a_display_is_needed_only_where_x11_or_wayland_provide_it(monkeypatch):
    for name in ("DISPLAY", "WAYLAND_DISPLAY", "QT_QPA_PLATFORM"):
        monkeypatch.delenv(name, raising=False)
    monkeypatch.setattr(gui.sys, "platform", "linux")
    assert "no display" in gui.no_display_reason()
    monkeypatch.setenv("WAYLAND_DISPLAY", "wayland-0")
    assert gui.no_display_reason() is None
    monkeypatch.setattr(gui.sys, "platform", "win32")
    monkeypatch.delenv("WAYLAND_DISPLAY")
    assert gui.no_display_reason() is None


def test_windows_runs_the_gui_without_a_console(tmp_path, monkeypatch):
    (tmp_path / "python.exe").write_text("")
    (tmp_path / "pythonw.exe").write_text("")
    monkeypatch.setattr(gui, "os", SimpleNamespace(name="nt"))  # the module's view only
    monkeypatch.setattr(gui.sys, "executable", str(tmp_path / "python.exe"))
    assert gui.interpreter() == str(tmp_path / "pythonw.exe")


def test_a_log_held_open_elsewhere_is_rotated_later(launched, tmp_path, monkeypatch):
    log = tmp_path / "logs" / "gui.log"
    log.parent.mkdir()
    log.write_bytes(b"x" * (gui.MAX_LOG_BYTES + 1))

    def locked(self, target):
        raise PermissionError("in use by another process")  # as on Windows

    monkeypatch.setattr(gui.Path, "replace", locked)
    assert gui.command(None, None, {"path": str(tmp_path)})["status"] == "success"
