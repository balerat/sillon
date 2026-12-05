import hashlib
from pathlib import Path

import pytest
from PySide6.QtWidgets import QLabel, QMessageBox
from sillongui_fixtures import private_settings, project_dir, project_id, runs  # noqa: F401  (fixtures)
from sqlalchemy import text
from sqlalchemy.exc import OperationalError

import sillongui.views.main_window as main_window
from sillongui.models.run_model import UUID_ROLE
from sillongui.project import load_runs, open_project
from sillongui.views.main_window import MainWindow


def _digest(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def test_open_project_resolves_from_a_subdirectory(project_dir, project_id):
    project = open_project(project_dir / "analysis")
    assert project.root == project_dir.resolve()
    assert project.db_path == project_dir.resolve() / ".sillon" / "database.sql"
    assert project.project_id == project_id
    assert project.name == "lattice"


def test_open_project_outside_a_project_raises(tmp_path):
    with pytest.raises(FileNotFoundError):
        open_project(tmp_path)


def test_reading_leaves_the_database_untouched(project_dir):
    db = project_dir / ".sillon" / "database.sql"
    before = _digest(db)
    project = open_project(project_dir)

    assert [run["name"] for run in load_runs(project)] == ["first_run", "second_run", "third_run"]
    with pytest.raises(OperationalError, match="readonly"), project.engine.begin() as conn:
        conn.execute(text("UPDATE simulationtable SET name = 'x'"))

    project.engine.dispose()
    assert _digest(db) == before


def test_a_path_with_a_hash_opens_that_database_and_creates_nothing(project_dir):
    # The fixture's folder is "my project #1": a `#` once ended SQLite's URI
    # early under SQLAlchemy 2.1, which then opened -- and created -- "my project ".
    assert "#" in str(project_dir)
    before = sorted(project_dir.parent.iterdir())
    project = open_project(project_dir)

    assert len(load_runs(project)) == 3
    project.engine.dispose()
    assert sorted(project_dir.parent.iterdir()) == before


def _wait_for_rows(qtbot, window, count):
    qtbot.waitUntil(lambda: window.run_list.proxy.rowCount() == count, timeout=5000)


def test_window_lists_runs_newest_first(qtbot, project_dir, runs):
    window = MainWindow(open_project(project_dir))
    qtbot.addWidget(window)
    _wait_for_rows(qtbot, window, 3)

    names = [window.run_list.proxy.index(row, 0).data() for row in range(3)]
    assert names == ["third_run", "second_run", "first_run"]
    assert window.run_list.proxy.index(0, 0).data(UUID_ROLE) == runs[2][0]


def test_search_filters_on_any_column(qtbot, project_dir):
    window = MainWindow(open_project(project_dir))
    qtbot.addWidget(window)
    _wait_for_rows(qtbot, window, 3)

    window.run_list.query_bar.set_text("failed")  # a status, matched case-insensitively
    assert window.run_list.proxy.rowCount() == 1
    assert window.run_list.proxy.index(0, 0).data() == "second_run"

    window.run_list.query_bar.set_text("")
    assert window.run_list.proxy.rowCount() == 3


def test_status_bar_shows_resolved_paths_and_id(qtbot, project_dir, project_id):
    project = open_project(project_dir)
    window = MainWindow(project)
    qtbot.addWidget(window)

    labels = window.statusBar().findChildren(QLabel)
    shown = " | ".join(label.text() for label in labels)
    tips = " | ".join(label.toolTip() for label in labels)
    assert str(project.root) in shown  # not under the home folder here, so whole
    assert str(Path(".sillon") / "database.sql") in shown  # inside: said relative to it
    assert str(project.db_path) in tips  # and whole on hover
    assert project_id in shown
    assert "read-only" in shown


def test_a_database_outside_its_project_is_shown_whole(qtbot, project_dir, tmp_path):
    import dataclasses

    project = open_project(project_dir)
    elsewhere = dataclasses.replace(project, db_path=tmp_path / "elsewhere" / "database.sql")
    window = MainWindow(elsewhere)
    qtbot.addWidget(window)

    shown = " | ".join(label.text() for label in window.statusBar().findChildren(QLabel))
    assert str(elsewhere.db_path) in shown


def test_a_failed_load_is_shown_not_swallowed(qtbot, project_dir, monkeypatch):
    def boom(project):
        raise RuntimeError("database is on fire")

    monkeypatch.setattr(main_window, "load_runs", boom)
    window = MainWindow(open_project(project_dir))
    qtbot.addWidget(window)

    qtbot.waitUntil(lambda: window.findChild(QMessageBox) is not None, timeout=5000)
    assert "database is on fire" in window.findChild(QMessageBox).detailedText()


def test_runtime_reads_well_and_sorts_by_value(qtbot, project_dir):
    from sillongui.models.run_model import format_runtime

    assert [format_runtime(v) for v in ("0.0476", "32.5000607", "251.9", "7389.2", "0:00:01")] == [
        "48 ms", "32.5 s", "4 min 11 s", "2 h 03 min", "0:00:01",
    ]

    window = MainWindow(open_project(project_dir))
    qtbot.addWidget(window)
    _wait_for_rows(qtbot, window, 3)
    window.run_list.view.sortByColumn(4, main_window.Qt.AscendingOrder)  # Params: 1, 3, 3
    counts = [window.run_list.proxy.index(row, 4).data() for row in range(3)]
    assert counts == ["1", "3", "3"]


def test_home_paths_are_shortened_in_the_platforms_separators(monkeypatch, tmp_path):
    monkeypatch.setattr(main_window.Path, "home", lambda: tmp_path)
    assert main_window._home_short(tmp_path / "code" / "lattice") == str(
        Path("~") / "code" / "lattice"
    )
    assert main_window._home_short(tmp_path) == "~"
    elsewhere = tmp_path.parent / "other"
    assert main_window._home_short(elsewhere) == str(elsewhere)


def test_a_missing_standard_key_falls_back(qtbot):
    from PySide6.QtGui import QKeySequence

    empty = QKeySequence()
    assert main_window._key(empty, "Ctrl+,") == QKeySequence("Ctrl+,")
    assert main_window._key(QKeySequence("Ctrl+D"), "Ctrl+,") == QKeySequence("Ctrl+D")
