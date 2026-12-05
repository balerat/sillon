"""`sillon gui` — the desktop browser, started detached from the terminal."""

import subprocess
import sys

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
    monkeypatch.setattr(gui, "gui_installed", lambda: True)
    return started


def test_the_gui_starts_detached_with_its_output_in_a_log(launched, tmp_path):
    result = gui.command(None, None, {"path": str(tmp_path)})

    assert result["status"] == "success" and result["pid"] == 4242
    (process,) = launched
    assert process.args == [sys.executable, "-m", "sillongui", str(tmp_path.resolve())]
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


def test_a_missing_gui_is_said_not_launched(launched, monkeypatch):
    monkeypatch.setattr(gui, "gui_installed", lambda: False)
    result = gui.command(None, None, {"path": None})
    assert result == {"status": "error", "message": "sillongui is not installed"}
    assert launched == []


def test_a_big_log_is_rotated(launched, tmp_path):
    log = tmp_path / "logs" / "gui.log"
    log.parent.mkdir()
    log.write_bytes(b"x" * (gui.MAX_LOG_BYTES + 1))
    gui.command(None, None, {"path": str(tmp_path)})
    assert (tmp_path / "logs" / "gui.log.1").stat().st_size > gui.MAX_LOG_BYTES
    assert log.stat().st_size < 1000
