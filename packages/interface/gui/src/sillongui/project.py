"""The project the GUI is looking at, opened read-only.

Browsing never writes to a project. `sillonlab.Project` and `resolve_engine`
both migrate the schema on open (and sillonlab re-registers moved projects),
so the GUI builds its own read-only engine on the same database file and then
calls the same engine query functions the CLI uses.

Two commands do change a project, as the user asks for them: `rename_run`
and `delete_runs`, the engine functions behind `sillon rename` and `sillon
delete`, on an engine opened as the CLI opens it (`resolve_engine`), used for
that one command and closed. Runs are named by uuid: names need not be unique.
"""

import logging
import math
import sqlite3
from dataclasses import dataclass
from pathlib import Path
from urllib.parse import quote

from silloncommon import project_config
from silloncommon.codeversion import source_hash
from silloncommon.database import select_run_index
from silloncommon.source_store import read_source
from silloncore.engine import delete_run as engine_delete_run
from silloncore.engine import diff as engine_diff
from silloncore.engine import (
    export_bundle,
    get_project_context,
    get_run_snapshot,
    load_run_figure,
    load_run_result,
    load_run_source,
    query_runs,
)
from silloncore.engine import rename_run as engine_rename_run
from silloncore.glob import glob_descriptors
from silloncore.project_paths import resolve_db_path, resolve_engine, resolve_project_name
from sqlalchemy import create_engine
from sqlalchemy.engine import Engine
from sqlalchemy.pool import NullPool

__all__ = [
    "ProjectHandle",
    "ArraySummary",
    "SourceFile",
    "open_project",
    "glob_path",
    "load_runs",
    "load_run_details",
    "diff_runs",
    "export_runs",
    "rename_run",
    "delete_runs",
    "MAX_LOAD_BYTES",
]

logger = logging.getLogger(__name__)

# The most the GUI reads from disk for any one array. Bigger ones are
# described from their HDF5 header instead (a diff marks them "not compared").
MAX_LOAD_BYTES = 100 * 1024 * 1024

# Arrays up to this many elements are read and shown; bigger ones are
# described from their HDF5 header and left to the Data tab.
SMALL_ARRAY = 20


@dataclass(frozen=True)
class ProjectHandle:
    """Where a project resolved to, and a read-only engine on its database."""

    root: Path
    storage_root: Path
    db_path: Path
    project_id: str
    name: str
    engine: Engine


def readonly_engine(db_path: Path) -> Engine:
    """A SQLAlchemy engine that SQLite itself refuses to write through.

    The connection is made here, not from a SQLAlchemy URL: SQLAlchemy 2.1
    decodes a URL's escapes before SQLite sees them, so a `#` or `?` in the
    path would end SQLite's URI early -- dropping `mode=ro` and opening (so
    creating) a different, empty file. Each use opens its own connection
    (NullPool), so worker threads never share one.
    """
    # Percent-encoded: a space, `#` or `?` in the path would otherwise end the URI.
    uri = f"file:{quote(Path(db_path).as_posix(), safe='/:')}?mode=ro"
    return create_engine(
        "sqlite://",
        creator=lambda: sqlite3.connect(uri, uri=True, check_same_thread=False),
        poolclass=NullPool,
    )


def open_project(start=None) -> ProjectHandle:
    """Resolves the project containing `start` (default: cwd), read-only.

    Raises:
        FileNotFoundError: If no project contains `start`, or it has no database.
    """
    start = Path(start or Path.cwd()).expanduser().resolve()
    root = project_config.find_project_root(start)
    if root is None:
        raise FileNotFoundError(
            f"Not a sillon project: no .sillon directory in {start} "
            "or any directory above it."
        )
    db_path = resolve_db_path(root)
    return ProjectHandle(
        root=root,
        storage_root=project_config.resolve_storage_root(root),
        db_path=db_path,
        project_id=project_config.project_id(root),
        name=resolve_project_name(root),
        engine=readonly_engine(db_path),
    )


def glob_path(project: ProjectHandle, uuid: str) -> Path:
    """A run's HDF5 glob — the same location `silloncore.glob` reads."""
    return project.storage_root / "glob" / uuid / "glob.hdf5"


def load_runs(project: ProjectHandle) -> list[dict]:
    """Every run of the project as `sillon list` sees it, oldest first."""
    return get_project_context(project.engine)["runs"]


def find_runs(project: ProjectHandle, criteria: dict) -> set:
    """The names of the runs matching `criteria`, by `sillon query`'s engine.

    `criteria` are `query_runs` arguments (see `sillongui.query`). Result and
    analysis conditions read the globs of the runs that pass the rest.
    """
    return set(query_runs(project.engine, project.storage_root, **criteria))


def load_vocabulary(project: ProjectHandle) -> dict:
    """The names a query can use, for completion: one pass over the run index.

    Returns:
        dict: sorted lists under `parameters`, `results`, `artifacts`,
            `analyses`, `metadata`, `tags` and `statuses`.
    """
    found = {key: set() for key in
             ("parameters", "results", "artifacts", "analyses", "metadata", "tags", "statuses")}
    for entry in select_run_index(project.engine):
        found["parameters"].update(entry["parameters"] or {})
        found["results"].update(entry["results"] or {})
        found["artifacts"].update(entry["artifacts"] or {})
        found["analyses"].update(entry["analyses"] or {})
        found["metadata"].update(entry["meta_data"] or {})
        for tag in entry["tag"] or []:
            # Older runs nested their tags in a list; offer the names inside.
            found["tags"].update(tag if isinstance(tag, list) else [tag])
        if entry.get("status"):
            found["statuses"].add(entry["status"])
    return {key: sorted(map(str, names), key=str.lower) for key, names in found.items()}


@dataclass(frozen=True)
class ArraySummary:
    """An array too big for a table cell: what it is, not what it holds."""

    dtype: str
    shape: tuple

    def __str__(self):
        return f"{self.dtype} array {self.shape}"


@dataclass(frozen=True)
class SourceFile:
    """One file of a run's code. `text` is None when the store lacks it."""

    name: str
    text: str | None
    entry: bool


def _run_sources(project: ProjectHandle, snapshot: dict) -> list:
    """The entry script and the user's own modules, entry first.

    The files are the run's code version, read from the content-addressed
    source store; the entry is the one whose hash matches the recorded main
    source. Third-party libraries are never recorded, so never listed. Runs
    from before code versions carry only the main source.
    """
    main = load_run_source(project.storage_root, snapshot)
    entry_hash = source_hash(main) if main else None
    version = (snapshot.get("meta_data") or {}).get("sillon.code.version") or {}
    files = []
    for name, hashes in (version.get("files") or {}).items():
        digest = hashes.get("source_hash")
        text = read_source(project.storage_root, digest) if digest else None
        entry = digest is not None and digest == entry_hash
        if text is None and entry:
            # Logged before the source store kept it: the run's own copy is
            # the same text, as the hash says.
            text = main
        files.append(SourceFile(name, text, entry))
    if main and not any(f.entry for f in files):
        files.append(SourceFile("main script", main, True))
    return sorted(files, key=lambda f: (not f.entry, f.name.lower()))


@dataclass(frozen=True)
class FigureFile:
    """One figure a run logged. `path` is None when its file is not on disk."""

    name: str
    path: Path | None
    format: str
    caption: str | None
    used: tuple


def _run_figures(project: ProjectHandle, snapshot: dict) -> list:
    """The run's figures, in logging order, located as `sillon show` does."""
    figures = []
    for name, row in snapshot["figures"].items():
        meta = row.get("meta") or {}
        path = load_run_figure(project.storage_root, snapshot, name)
        used = meta.get("used") or []
        figures.append(
            FigureFile(
                name=name,
                path=path if path.is_file() else None,
                format=str(meta.get("format") or path.suffix.lstrip(".")).lower(),
                caption=meta.get("caption"),
                used=tuple([used] if isinstance(used, str) else used),
            )
        )
    return figures


def _parameter_value(value):
    # Heavy parameter arrays live in the glob; the database keeps a marker
    # that already carries the shape and dtype, so there is nothing to read.
    if isinstance(value, dict) and value.get("__sillon_array_ref__"):
        return ArraySummary(value.get("dtype", "?"), tuple(value.get("shape", ())))
    return value


def load_run_details(project: ProjectHandle, uuid: str) -> dict:
    """A run's parameters, results, code and figures, ready for display.

    Values come from the same engine functions `sillon show` uses. A result
    that cannot be read becomes its exception, logged, rather than failing
    the whole run.

    Returns:
        dict: `{"name", "parameters": [(name, value)], "results": [(name,
            value)], "sources": [SourceFile], "figures": [FigureFile]}`.
    """
    snapshot = get_run_snapshot(project.engine, uuid)
    if snapshot is None:
        raise LookupError(f"Run {uuid} is not in {project.db_path}.")

    stored = glob_descriptors(project.storage_root, uuid, "result")
    results = []
    names = list(snapshot["results"])
    names += [name for name in snapshot["artifacts"] if name not in snapshot["results"]]
    for name in names:
        info = stored.get(name)
        if info is not None and math.prod(info["shape"]) > SMALL_ARRAY:
            results.append((name, ArraySummary(info["dtype"], info["shape"])))
            continue
        try:
            results.append((name, load_run_result(project.storage_root, snapshot, name)))
        except Exception as exc:
            logger.exception("Could not read result %r of run %s", name, uuid)
            results.append((name, exc))

    return {
        "name": snapshot["name"],
        "parameters": [
            (name, _parameter_value(value)) for name, value in snapshot["parameters"].items()
        ],
        "results": results,
        "sources": _run_sources(project, snapshot),
        "figures": _run_figures(project, snapshot),
    }


def diff_runs(project: ProjectHandle, baseline: str, target: str) -> dict:
    """`sillon diff baseline target`, reading no array over MAX_LOAD_BYTES.

    Returns:
        dict: `silloncore.diff.diff_runs`'s result.
    """
    return engine_diff(project.engine, project.storage_root, baseline, target, MAX_LOAD_BYTES)


def export_runs(project: ProjectHandle, uuids: list, folder, with_data: bool) -> dict:
    """`sillon export` of these runs into `folder`, under the engine's own name.

    Writes the bundle file only. Files are streamed into it, never loaded.

    Returns:
        dict: `{"path", "runs", "bytes", "with_data", "skipped_data"}`.
    """
    # Created first: the engine treats a `dest` that is not an existing
    # directory as a file name (its trailing-slash check never fires, as
    # `Path` drops the slash), so a new folder would become the bundle file.
    folder = Path(folder)
    folder.mkdir(parents=True, exist_ok=True)
    return export_bundle(
        project.engine,
        project.storage_root,
        project.root,
        run_names=list(uuids),
        dest=folder,
        with_data=with_data,
    )


# -- The commands that change a project -- #


def _command_engine(project: ProjectHandle) -> Engine:
    """The engine `sillon` itself would use, for one changing command."""
    return resolve_engine(project.root)


def rename_run(project: ProjectHandle, uuid: str, new_name: str) -> dict:
    """`sillon rename`: `{"status": "success", "old", "new"}`, or
    `{"status": "error", "message"}` when the name is taken or the run gone."""
    engine = _command_engine(project)
    try:
        return engine_rename_run(engine, uuid, new_name)
    finally:
        engine.dispose()


def delete_runs(project: ProjectHandle, uuids: list) -> list[dict]:
    """`sillon delete`: each run's data and database row, permanently.

    One `engine.delete_run` result per uuid: `{"status": "success", "deleted":
    name, "freed_bytes"}` or `{"status": "error", "message"}`.
    """
    engine = _command_engine(project)
    try:
        results = []
        for uuid in uuids:
            result = engine_delete_run(engine, project.storage_root, uuid)
            logger.info("Deleted run %s: %s", uuid, result)
            results.append(result)
        return results
    finally:
        engine.dispose()
