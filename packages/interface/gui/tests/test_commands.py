import hashlib
import zipfile

import silloncore.diff
from PySide6.QtWidgets import QMessageBox
from silloncommon.database import SimulationTable, sqlite_url
from sillongui_fixtures import (  # noqa: F401  (fixtures)
    open_window,
    private_settings,
    project_dir,
    project_id,
    runs,
    select_runs,
)
from sqlmodel import Session, create_engine

import sillongui.project as project_module
import sillongui.views.main_window as main_window


def _digest(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def _log(window) -> str:
    return window.output_view.log_view.toPlainText()


def _children(section) -> dict:
    """`{name: [baseline, target, change]}` for a diff section's rows."""
    return {
        section.child(i).text(0): [section.child(i).text(c) for c in (1, 2, 3)]
        for i in range(section.childCount())
    }


def _wait_for_diff(qtbot, window):
    output = window.output_view
    qtbot.waitUntil(lambda: output.diff_view.isVisibleTo(output), timeout=5000)


def test_actions_follow_the_selection(qtbot, project_dir, runs):
    window = open_window(qtbot, project_dir)
    assert not window.diff_action.isEnabled() and not window.export_action.isEnabled()

    select_runs(window, runs[0][0])
    assert not window.diff_action.isEnabled() and window.export_action.isEnabled()

    select_runs(window, runs[0][0], runs[2][0])
    assert window.diff_action.isEnabled() and window.export_action.isEnabled()

    select_runs(window, *(run[0] for run in runs))
    assert not window.diff_action.isEnabled() and window.export_action.isEnabled()


def test_diff_compares_older_to_newer_and_shows_a_table(qtbot, project_dir, runs):
    window = open_window(qtbot, project_dir)
    window.run_list.view.sortByColumn(0, main_window.Qt.DescendingOrder)  # any view order
    select_runs(window, runs[0][0], runs[2][0])

    window.diff_action.trigger()
    _wait_for_diff(qtbot, window)

    view = window.output_view.diff_view
    assert "first_run" in view.tree.headerItem().text(1)  # the older run is the baseline
    assert "third_run" in view.tree.headerItem().text(2)

    params = _children(view.section("Parameters"))
    assert params == {"lr": ["0.1", "0.05", "-50.00%"]}

    results = _children(view.section("Results"))
    assert results["score"] == ["0.25", "0.3", "changed (value) +20.00%"]
    assert results["coef"][2] == "same"

    assert window.tabs.currentWidget() is window.output_view
    assert "diff first_run → third_run: 1 parameter(s) and 1 result(s) changed" in _log(window)


def test_diff_reads_no_array_over_the_limit(qtbot, project_dir, runs, monkeypatch):
    # `curve` is 400 bytes and `field` 512: a 450-byte limit reads one, not the other.
    monkeypatch.setattr(project_module, "MAX_LOAD_BYTES", 450)
    monkeypatch.setattr(main_window, "diff_runs", project_module.diff_runs)
    read = []
    real = silloncore.diff.read_glob
    monkeypatch.setattr(
        silloncore.diff, "read_glob",
        lambda root, uuid, group, name: read.append(name) or real(root, uuid, group, name),
    )
    window = open_window(qtbot, project_dir)
    select_runs(window, runs[0][0], runs[2][0])

    window.diff_action.trigger()
    _wait_for_diff(qtbot, window)

    assert "field" not in read and "curve" in read
    field = _children(window.output_view.diff_view.section("Results"))["field"]
    assert field[0] == "float64 (8, 8)" and field[2].startswith("not compared")
    assert "1 not compared (too large to read)" in _log(window)


def test_the_real_limit_is_100_mb():
    assert project_module.MAX_LOAD_BYTES == 100 * 1024 * 1024


def test_export_writes_a_bundle_and_nothing_else(qtbot, project_dir, runs, tmp_path):
    db = project_dir / ".sillon" / "database.sql"
    before = _digest(db)
    window = open_window(qtbot, project_dir)
    select_runs(window, runs[0][0], runs[2][0])

    window.export_selected(destination=(tmp_path / "out", True))
    qtbot.waitUntil(lambda: "export: wrote" in _log(window), timeout=10000)

    (bundle,) = (tmp_path / "out").iterdir()
    with zipfile.ZipFile(bundle) as archive:
        names = archive.namelist()
    assert f"runs/{runs[0][0]}/glob/glob.hdf5" in names
    assert f"runs/{runs[2][0]}/glob/glob.hdf5" in names
    assert str(bundle) in _log(window)
    window.project.engine.dispose()
    assert _digest(db) == before


def test_export_says_when_a_run_has_no_data(qtbot, project_dir, runs, tmp_path):
    window = open_window(qtbot, project_dir)
    select_runs(window, runs[1][0])  # logged no arrays

    window.export_selected(destination=(tmp_path, True))
    qtbot.waitUntil(lambda: "export: wrote" in _log(window), timeout=10000)

    assert f"no glob data on disk for run {runs[1][0]}" in _log(window)


def test_a_failed_command_is_shown_and_kept_in_output(qtbot, project_dir, runs, monkeypatch):
    def boom(project, baseline, target):
        raise RuntimeError("diff exploded")

    monkeypatch.setattr(main_window, "diff_runs", boom)
    window = open_window(qtbot, project_dir)
    select_runs(window, runs[0][0], runs[2][0])

    window.diff_action.trigger()

    qtbot.waitUntil(lambda: window.findChild(QMessageBox) is not None, timeout=5000)
    assert "diff exploded" in window.findChild(QMessageBox).detailedText()
    assert "✖ Diff failed. RuntimeError: diff exploded" in _log(window)


def test_refresh_shows_new_runs_and_keeps_the_selection(qtbot, project_dir, runs):
    window = open_window(qtbot, project_dir)
    select_runs(window, runs[0][0])

    # A run logged while the window is open (written here as the daemon would).
    engine = create_engine(sqlite_url(project_dir / ".sillon" / "database.sql"))
    with Session(engine) as session:
        session.add(SimulationTable(
            uuid="aaaaaaaa-0000-0000-0000-000000000004", name="fourth_run",
            date="2026-06-04-10:00:00", status="SUCCESS", parameters={}, results={},
            meta_data={}, tag=[], note=[], hashes={}, runtime="0:00:01",
            platform="python", hostname="testhost", organisation="", author="tester",
            project="lattice", sillonversion="2.1.2",
        ))
        session.commit()
    engine.dispose()

    window.refresh_action.trigger()
    qtbot.waitUntil(lambda: window.run_list.proxy.rowCount() == 4, timeout=5000)

    assert window.run_list.proxy.index(0, 0).data() == "fourth_run"
    assert window.run_list.selected_uuids() == [runs[0][0]]


def test_the_code_section_shows_and_points_at_each_files_change(qtbot):
    from sillongui.views.output_view import DiffView

    view = DiffView()
    qtbot.addWidget(view)
    model_diff = "--- model.py @ a\n+++ model.py @ b\n@@ -1 +1 @@\n-x = a - b\n+x = a + b\n"
    run_diff = "--- run.py @ a\n+++ run.py @ b\n@@ -1 +1 @@\n-N = 5\n+N = 4\n"
    files = {
        "model.py": {"status": "changed", "diff": model_diff, "missing": False},
        "run.py": {"status": "constants", "diff": run_diff, "missing": False},
        "old.py": {"status": "changed", "diff": "", "missing": True},
        "util.py": {"status": "same", "diff": "", "missing": False},
    }
    view.show_diff({
        "runs": ({"name": "a"}, {"name": "b"}),
        "parameters": {"changed": {}, "added": [], "removed": [], "unchanged": 0},
        "results": {},
        "code": {"known": True, "same_logic": False, "constants_differ": True,
                 "files": files, "source_diff": model_diff + run_diff},
        "context": {},
    })

    code = _children(view.section("Code — logic differs"))
    assert code["model.py"][2] == "logic changed"
    assert code["run.py"][2] == "constants differ"
    assert code["old.py"][2] == "logic changed (source not recorded)"
    assert code["util.py"][2] == "same"
    assert view.source_diff.toPlainText() == model_diff + run_diff
    assert view.source_diff.isVisibleTo(view)

    section = view.section("Code")
    run_row = next(section.child(i) for i in range(section.childCount())
                   if section.child(i).text(0) == "run.py")
    view.tree.setCurrentItem(run_row)  # selecting a file shows its change
    assert view.source_diff.textCursor().block().text() == "--- run.py @ a"
    assert not view.show_file_change("util.py")
