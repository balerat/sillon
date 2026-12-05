import os
import subprocess
import sys

import h5py
import numpy as np
from PySide6.QtWidgets import QMessageBox
from sillongui_fixtures import (  # noqa: F401  (fixtures)
    open_window,
    private_settings,
    project_dir,
    project_id,
    runs,
    select_runs,
)

import sillongui.views.data_view as data_view_module
from sillongui.project import glob_path, open_project
from sillongui.views.data_view import display_data


def _wait_open(qtbot, view, uuid):
    qtbot.waitUntil(
        lambda: view.h5file is not None and view.uuid == uuid, timeout=5000
    )


def test_selecting_a_run_opens_its_glob_in_the_tree(qtbot, project_dir, runs):
    window = open_window(qtbot, project_dir)
    view = window.data_view
    uuid = runs[0][0]

    select_runs(window, uuid)
    _wait_open(qtbot, view, uuid)

    assert view.h5file.filename == str(glob_path(window.project, uuid))
    assert view.tree.findHdf5TreeModel().rowCount() == 1
    assert view.stack.currentIndex() == 1  # the tree, not the message


def test_a_dataset_picked_in_the_tree_reaches_the_viewer(qtbot, project_dir, runs):
    window = open_window(qtbot, project_dir)
    view = window.data_view
    select_runs(window, runs[0][0])
    _wait_open(qtbot, view, runs[0][0])

    view.tree.setSelectedH5Node(view.h5file["result/field"])
    assert view.viewer.data() is not None
    assert view.viewer.data().shape == (8, 8)


def test_changing_run_closes_the_previous_file(qtbot, project_dir, runs):
    window = open_window(qtbot, project_dir)
    view = window.data_view
    select_runs(window, runs[0][0])
    _wait_open(qtbot, view, runs[0][0])
    first = view.h5file

    select_runs(window, runs[2][0])
    _wait_open(qtbot, view, runs[2][0])

    assert not first.id.valid  # closed
    assert view.h5file.id.valid
    assert view.tree.findHdf5TreeModel().rowCount() == 1  # not stacked up


def test_a_run_without_data_says_so(qtbot, project_dir, runs):
    window = open_window(qtbot, project_dir)
    view = window.data_view
    select_runs(window, runs[1][0])

    assert view.h5file is None
    assert view.stack.currentIndex() == 0
    assert "no HDF5 data" in view.message.text()


def test_several_runs_selected_shows_none(qtbot, project_dir, runs):
    window = open_window(qtbot, project_dir)
    view = window.data_view
    select_runs(window, runs[0][0])
    _wait_open(qtbot, view, runs[0][0])
    opened = view.h5file

    select_runs(window, runs[0][0], runs[2][0])

    assert view.h5file is None and not opened.id.valid
    assert view.stack.currentIndex() == 0


# The GUI side runs in a fresh interpreter: whether locking is off depends on
# `sillongui` being imported before h5py, which pytest's own imports decide
# here. The child does what the app does, then plays the daemon.
_GUI_THEN_DAEMON = """
import os, subprocess, sys
import sillongui                                   # first, as in `sillon-gui`
from silloncore.glob import read_glob
from sillongui.views.data_view import open_glob

path, storage_root, uuid = sys.argv[1:]
held = open_glob(path)                             # the Data tab's handle
assert read_glob(storage_root, uuid, "result", "score") == 0.25  # an engine read, alongside

# The daemon, logging an analysis: append mode, default locking, own process.
daemon_env = {k: v for k, v in os.environ.items() if k != "HDF5_USE_FILE_LOCKING"}
daemon = subprocess.run(
    [sys.executable, "-c",
     "import sys, h5py\\nwith h5py.File(sys.argv[1], 'a') as g: g['analysis/late'] = [1, 2, 3]",
     path],
    env=daemon_env, capture_output=True, text=True,
)
sys.exit(daemon.stderr if daemon.returncode else 0)
"""


def test_the_gui_does_not_block_the_daemon(project_dir, runs):
    """The daemon appends to globs; the GUI must not hold a lock against it."""
    project = open_project(project_dir)
    uuid = runs[0][0]
    env = {k: v for k, v in os.environ.items() if k != "HDF5_USE_FILE_LOCKING"}
    done = subprocess.run(
        [sys.executable, "-c", _GUI_THEN_DAEMON,
         str(glob_path(project, uuid)), str(project.storage_root), uuid],
        env=env, capture_output=True, text=True, timeout=60,
    )
    assert done.returncode == 0, done.stderr


def test_an_unreadable_glob_is_reported(qtbot, project_dir, runs):
    window = open_window(qtbot, project_dir)
    glob_path(window.project, runs[0][0]).write_bytes(b"not an hdf5 file")
    view = window.data_view  # the tab, opened

    select_runs(window, runs[0][0])

    qtbot.waitUntil(lambda: "Could not open" in view.message.text(), timeout=5000)
    assert window.findChild(QMessageBox) is not None
    assert view.h5file is None


def test_closing_the_window_closes_the_file(qtbot, project_dir, runs):
    window = open_window(qtbot, project_dir)
    select_runs(window, runs[0][0])
    _wait_open(qtbot, window.data_view, runs[0][0])
    opened = window.data_view.h5file

    window.close()

    assert not opened.id.valid


def test_a_frame_over_budget_is_previewed_not_read_whole(tmp_path):
    with h5py.File(tmp_path / "big.h5", "w") as f:
        f["two_d"] = np.arange(100 * 50, dtype="f8").reshape(100, 50)
        f["three_d"] = np.zeros((4, 100, 50))
        f["one_d"] = np.arange(1000.0)
        f["wide"] = np.zeros((3, 1000))
        f["small"] = np.zeros((10, 10))
        f["text"] = "hello"
    with h5py.File(tmp_path / "big.h5", "r") as f:
        budget = 800  # bytes: a hundred float64s

        data, note = display_data(f["two_d"], budget)
        assert data.shape == (2, 50) and data[1, 0] == 50.0
        assert "0–1 of 100 × 0–49 of 50" in note

        data, note = display_data(f["three_d"], budget)
        assert data.shape == (2, 50) and note.startswith("Preview of [0][")

        assert display_data(f["one_d"], budget)[0].shape == (100,)
        assert display_data(f["wide"], budget)[0].shape == (1, 100)  # a row alone is too wide

        # Frames that fit (a 3D stack of small frames too) go through lazily.
        for name in ("small", "text"):
            data, note = display_data(f[name], budget)
            assert data == f[name] and note is None
        assert display_data(f["three_d"], 50 * 100 * 8)[0] == f["three_d"]


def test_the_viewer_says_when_it_shows_a_preview(qtbot, project_dir, runs, monkeypatch):
    monkeypatch.setattr(data_view_module, "PREVIEW_BYTES", 128)  # 16 floats
    window = open_window(qtbot, project_dir)
    view = window.data_view
    select_runs(window, runs[0][0])
    _wait_open(qtbot, view, runs[0][0])

    view.tree.setSelectedH5Node(view.h5file["result/field"])  # (8, 8) float64
    assert view.viewer.data().shape == (2, 8)
    assert view.notice.isVisibleTo(view) and "Preview" in view.notice.text()

    view.tree.setSelectedH5Node(view.h5file["result/coef"])  # 3 floats: fits
    assert view.viewer.data().shape == (3,)
    assert not view.notice.isVisibleTo(view)


def test_the_data_viewer_waits_for_its_tab(qtbot, project_dir, runs):
    window = open_window(qtbot, project_dir)
    select_runs(window, runs[0][0])
    assert window.data_tab.view is None  # silx not built, no file opened

    window.show()
    qtbot.waitExposed(window)
    window.tabs.setCurrentWidget(window.data_tab)
    qtbot.waitUntil(lambda: window.data_tab.view is not None, timeout=5000)
    _wait_open(qtbot, window.data_tab.view, runs[0][0])  # the selected run, handed over
