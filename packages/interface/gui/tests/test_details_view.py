import h5py
from sillongui_fixtures import (  # noqa: F401  (fixtures)
    open_window,
    private_settings,
    project_dir,
    project_id,
    runs,
    select_runs,
    source,
)

import sillongui.project as project_module
from sillongui.project import glob_path


def _cells(table) -> dict:
    return {table.item(row, 0).text(): table.item(row, 1) for row in range(table.rowCount())}


def _wait_details(qtbot, window, count):
    qtbot.waitUntil(lambda: window.params_view.rowCount() == count, timeout=5000)


def test_a_run_shows_its_params_results_and_source(qtbot, project_dir, runs, source):
    window = open_window(qtbot, project_dir)
    select_runs(window, runs[0][0])
    _wait_details(qtbot, window, 3)

    params = _cells(window.params_view)
    assert params["lr"].text() == "0.1"
    assert params["optimizer"].text() == "adam"
    assert params["big_param"].text() == "float64 array (1000,)"  # from the marker

    results = _cells(window.results_view)
    assert results["score"].text() == "0.25"  # the simple float, read from the glob
    assert results["coef"].text() == "[ 1.5 , -2.  ,  3.25]"
    assert results["curve"].text() == "float64 array (50,)"
    assert results["field"].text() == "float64 array (8, 8)"

    assert window.source_view.code.toPlainText() == source


def test_big_arrays_are_described_not_read(qtbot, project_dir, runs, monkeypatch):
    read = []
    real = project_module.load_run_result
    monkeypatch.setattr(
        project_module,
        "load_run_result",
        lambda root, snapshot, name: read.append(name) or real(root, snapshot, name),
    )
    window = open_window(qtbot, project_dir)
    select_runs(window, runs[0][0])
    _wait_details(qtbot, window, 3)

    assert sorted(read) == ["coef", "score"]


def test_a_run_without_glob_still_shows_its_params(qtbot, project_dir, runs):
    window = open_window(qtbot, project_dir)
    select_runs(window, runs[1][0])
    _wait_details(qtbot, window, 1)

    assert _cells(window.params_view)["lr"].text() == "0.2"
    assert window.results_view.rowCount() == 0
    assert window.source_view.code.toPlainText() == ""
    assert "No source" in window.source_view.code.placeholderText()


def test_a_result_missing_from_the_glob_is_flagged_not_fatal(qtbot, project_dir, runs):
    window = open_window(qtbot, project_dir)
    with h5py.File(glob_path(window.project, runs[0][0]), "a") as g:
        del g["result/score"]

    select_runs(window, runs[0][0])
    _wait_details(qtbot, window, 3)

    results = _cells(window.results_view)
    assert results["score"].text().startswith("error:")
    assert "missing" in results["score"].text()
    assert results["coef"].text() == "[ 1.5 , -2.  ,  3.25]"  # the rest still shown


def test_switching_runs_replaces_and_several_clear(qtbot, project_dir, runs):
    window = open_window(qtbot, project_dir)
    select_runs(window, runs[0][0])
    _wait_details(qtbot, window, 3)

    select_runs(window, runs[1][0])
    _wait_details(qtbot, window, 1)
    assert _cells(window.params_view)["lr"].text() == "0.2"

    select_runs(window, runs[0][0], runs[2][0])
    assert window.params_view.rowCount() == 0
    assert window.results_view.rowCount() == 0
    assert window.source_view.code.toPlainText() == ""
