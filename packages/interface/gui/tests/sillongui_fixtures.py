"""Shared fixtures. Not a conftest: pyapi tests import their own `conftest`
by name, and a second module called that shadows it under `make test`."""

import tempfile

import h5py
import numpy as np
import pytest
import toml
from PySide6.QtCore import QItemSelectionModel, QSettings
from silloncommon.codeversion import source_hash
from silloncommon.database import FigureTable, SimulationTable, sqlite_url
from silloncommon.source_store import store_source
from sqlmodel import Session, SQLModel, create_engine

from sillongui import preferences
from sillongui.models.run_model import UUID_ROLE
from sillongui.project import open_project
from sillongui.views.main_window import MainWindow

# The GUI's settings file, never the user's: for the whole session as soon as
# any test imports this, and a fresh one per test with `private_settings`.
QSettings.setPath(
    QSettings.IniFormat, QSettings.UserScope, tempfile.mkdtemp(prefix="sillongui-settings-")
)


@pytest.fixture(autouse=True)
def private_settings(tmp_path):
    """Each test its own settings file (autouse where imported)."""
    QSettings.setPath(QSettings.IniFormat, QSettings.UserScope, str(tmp_path / "settings"))
    preferences._current = None
    yield
    preferences._current = None


PROJECT_ID = "9c0ffee0-0000-4000-8000-000000000001"
SOURCE = "import sillonpy as sp\nprint('hello')\n"
# The first run's own module, and one its code version names but the store lost.
HELPER = 'def helper():\n    """Two\n    lines."""\n    return 42\n'
LOST = "x = 1\n"

# Logged by the runs that have a glob (the first and the last).
RESULTS = {"score": "score", "coef": "coef", "curve": "curve", "field": "field"}
PARAMETERS = {
    "lr": 0.1,
    "optimizer": "adam",
    # A heavy array parameter: the database keeps only this marker.
    "big_param": {
        "__sillon_array_ref__": True, "pointer": "big_param",
        "shape": [1000], "dtype": "float64",
    },
}

CODE_VERSION = {
    "sillon.code.version": {
        "logic_version": "abc",
        "files": {
            name: {"source_hash": source_hash(text)}
            for name, text in (("run.py", SOURCE), ("helpers.py", HELPER), ("lost.py", LOST))
        },
    }
}

# The first run's figures: (name, storage folder, file name, meta). "lost"
# has a row but no file, as after a hand-cleaned storage folder.
FIGURES = [
    ("fit", "f1", "fit.png", {
        "format": "png", "caption": "Linear fit of the curve",
        "used": ["lr", "score", "not_logged"],
    }),
    ("map", "f2", "map.svg", {"format": "svg", "used": "field"}),
    ("report", "f3", "report.pdf", {"format": "pdf"}),
    ("lost", "f4", "lost.png", {"format": "png"}),
]
SVG = (
    '<svg xmlns="http://www.w3.org/2000/svg" width="40" height="20">'
    '<rect width="40" height="20" fill="#3DD4D4"/></svg>'
)

RUNS = [
    # (uuid, name, date, status) — oldest first
    ("aaaaaaaa-0000-0000-0000-000000000001", "first_run", "2026-06-01-10:00:00", "SUCCESS"),
    ("aaaaaaaa-0000-0000-0000-000000000002", "second_run", "2026-06-02-10:00:00", "FAILED"),
    ("aaaaaaaa-0000-0000-0000-000000000003", "third_run", "2026-06-03-10:00:00", "SUCCESS"),
]


@pytest.fixture()
def project_dir(tmp_path):
    """A minimal project; the space and '#' exercise the read-only URI."""
    root = tmp_path / "my project #1"
    sillon_dir = root / ".sillon"
    sillon_dir.mkdir(parents=True)
    (root / "analysis").mkdir()
    with open(sillon_dir / "config.toml", "w") as config:
        toml.dump({"Environment": {"project_id": PROJECT_ID, "project_name": "lattice"}}, config)
    for text in (SOURCE, HELPER):  # not LOST
        store_source(sillon_dir, source_hash(text), text)
    engine = create_engine(sqlite_url(sillon_dir / "database.sql"))
    SQLModel.metadata.create_all(engine)
    with Session(engine) as session:
        for uuid, name, date, status in RUNS:
            has_glob = uuid != RUNS[1][0]
            is_last = uuid == RUNS[2][0]
            session.add(
                SimulationTable(
                    uuid=uuid, name=name, date=date, status=status,
                    parameters=(
                        {**PARAMETERS, "lr": 0.05} if is_last
                        else PARAMETERS if has_glob else {"lr": 0.2}
                    ),
                    results=RESULTS if has_glob else {},
                    meta_data=CODE_VERSION if uuid == RUNS[0][0] else {},
                    tag=[], note=[], hashes={}, runtime="0:00:01",
                    platform="python", hostname="testhost", organisation="",
                    author="tester", project="lattice", sillonversion="2.1.2",
                    figures=[
                        FigureTable(name=name, hsh=name, path=folder, meta=meta, date=date)
                        for name, folder, _, meta in FIGURES
                    ] if uuid == RUNS[0][0] else [],
                )
            )
        session.commit()
    engine.dispose()

    # Arrays for the first and last runs; the middle one logged none.
    for uuid in (RUNS[0][0], RUNS[2][0]):
        glob_dir = sillon_dir / "glob" / uuid
        glob_dir.mkdir(parents=True)
        with h5py.File(glob_dir / "glob.hdf5", "w") as g:
            # The last run differs from the first in `lr` and `score` only.
            g.create_dataset("result/score", data=0.3 if uuid == RUNS[2][0] else 0.25)
            g.create_dataset("result/coef", data=np.array([1.5, -2.0, 3.25]))
            g.create_dataset("result/curve", data=np.linspace(0, 1, 50))
            g.create_dataset("result/field", data=np.arange(64.0).reshape(8, 8))
            g.create_dataset("parameter/big_param", data=np.arange(1000.0))
            g.create_dataset("metadata/main_source", data=SOURCE)
    _write_figures(sillon_dir / "figure" / RUNS[0][0])
    return root


def _write_figures(folder):
    import matplotlib

    matplotlib.use("Agg")
    from matplotlib.figure import Figure

    for name, sub, filename, _ in FIGURES:
        if name == "lost":
            continue
        target = folder / sub / filename
        target.parent.mkdir(parents=True)
        if filename.endswith(".png"):
            figure = Figure(figsize=(4, 3), dpi=50)
            figure.add_subplot().plot([0, 1, 2], [0, 1, 4])
            figure.savefig(target)
        elif filename.endswith(".svg"):
            target.write_text(SVG)
        else:
            target.write_bytes(b"%PDF-1.4\n%%EOF\n")


@pytest.fixture()
def runs():
    """The fixture project's runs: `(uuid, name, date, status)`, oldest first."""
    return RUNS


@pytest.fixture()
def project_id():
    return PROJECT_ID


@pytest.fixture()
def source():
    """The main source recorded for the runs that have a glob."""
    return SOURCE


def open_window(qtbot, project_dir):
    window = MainWindow(open_project(project_dir))
    qtbot.addWidget(window)
    qtbot.waitUntil(lambda: window.run_list.proxy.rowCount() == 3, timeout=5000)
    return window


def select_runs(window, *uuids):
    """Selects exactly the rows of these runs, like a (ctrl-)click would."""
    selection = window.run_list.view.selectionModel()
    selection.clearSelection()
    for row in range(window.run_list.proxy.rowCount()):
        index = window.run_list.proxy.index(row, 0)
        if index.data(UUID_ROLE) in uuids:
            selection.select(index, QItemSelectionModel.Select | QItemSelectionModel.Rows)
