import os
from pathlib import Path
from typing import Optional

from silloncore.check import check_project as engine_check, repair_project as engine_repair
from silloncommon import registry
from silloncommon.project_config import find_project_root
from silloncore.project_paths import (
    resolve_storage_root,
    resolve_engine,
    resolve_project_name,
)
from silloncore.engine import (
    get_project_context,
    get_run_details,
    add_metadata_to_runs,
    query_runs,
    delete_run as engine_delete_run,
    rename_run as engine_rename_run,
    trace as engine_trace,
    get_code_versions as engine_code_versions,
    get_code_version_runs as engine_code_version_runs,
    diff_code_versions as engine_diff_code_versions,
    prune_runs as engine_prune,
    get_project_context,
    diff as engine_diff,
    diff_across_runs as engine_diff_across,
    find_similar_runs as engine_find_similar,
    export_bundle as engine_export,
    import_from as engine_import,
    scan_and_import as engine_scan_import,
)

from sillonlab.display import print_context
from sillonlab.run import Run, RunCollection


def _as_list(value) -> Optional[list]:
    """Normalizes a user argument to a list (str -> [str], None -> None)."""
    if value is None:
        return None
    if isinstance(value, str):
        return [value]
    return list(value)


class Project:
    """The entry point of sillonlab: a loaded sillon project.

    Wraps the silloncore engine so logged runs can be explored from a python
    script or a jupyter notebook, the same way silloncli does from the shell.

    Example:
        ```python
        import sillonlab as sl

        project = sl.load_project("path/to/project")
        runs = project.runs()                # RunCollection of all runs
        run = project.get("integration_alpha")
        run.parameters                       # {"learning_rate": 0.01, ...}
        run.load_result("final_loss")        # read back from the HDF5 glob
        ```

    Attributes:
        path (Path): The root path of the project.
        storage_root (Path): The folder holding the database, glob and
            artifact storage (the `.sillon` folder by default).
        engine (Engine): The SQLAlchemy engine connected to the project
            database.
    """

    def __init__(self, project_path=None) -> None:
        """Loads a sillon project from disk.

        The project containing `project_path` is found by searching upward, so
        a notebook in `analysis/` opens the project it belongs to rather than
        failing — which is where you are when you want to look something up.

        Args:
            project_path (str | Path, optional): A path inside the project, or
                the project root. Defaults to the current working directory.

        Raises:
            FileNotFoundError: If no `.sillon` directory or database is found.
        """
        start = Path(project_path or Path.cwd()).expanduser().resolve()
        found = find_project_root(start)
        if found is None:
            raise FileNotFoundError(
                f"Not a sillon project: no .sillon directory in {start} "
                "or any directory above it."
            )
        self.path = found
        self._sillon_dir = self.path / ".sillon"
        # Storage-root and engine resolution is shared with the CLI (silloncore).
        self.storage_root = resolve_storage_root(self.path)
        self.engine = resolve_engine(self.path)
        # The project's own name, from its config rather than this machine's
        # registry, so it survives being copied or moved. "" when unset.
        self.name = resolve_project_name(self.path)
        # A project carries its identity in its own config, so `mv`-ing one is
        # reasonable; it just leaves this machine's registry pointing at where
        # it used to be. Opening it is the moment we can notice.
        registry.register_if_moved(self.path)

    # ---------------------------------------------------------
    # Run access
    # ---------------------------------------------------------

    def show(self, *run_names: str) -> None:
        """Pretty-prints the project's runs, like `sillon list` does.

        With no argument, an overview table of every run. With run names, a
        detail card per run. Works in a terminal and in a jupyter notebook.

        Args:
            *run_names (str): Optional run names to target.
        """
        print_context(
            get_project_context(self.engine, list(run_names)),
            project_name=self.name or self.path.name,
        )

    def runs(self) -> RunCollection:
        """Loads all the runs of the project.

        Returns:
            RunCollection: Lazy `Run` handles, sorted by timestamp.
        """
        overview = get_project_context(self.engine)
        return RunCollection(
            [
                Run(
                    name=run_data["name"],
                    engine=self.engine,
                    storage_root=self.storage_root,
                    context=run_data,
                )
                for run_data in overview["runs"]
            ]
        )

    def query(
        self,
        has_parameter=None,
        has_metadata=None,
        has_result=None,
        has_analysis=None,
        has_artifact=None,
        has_tag=None,
        tags=None,
        parameters=None,
        metadata=None,
        results=None,
        analyses=None,
        fields=None,
        before=None,
        after=None,
        **param_conditions,
    ) -> RunCollection:
        """Finds the runs matching value/predicate and presence criteria.

        Value conditions map a name to a plain value (equality) or a callable
        predicate, and can target `parameters`, `metadata`, `results`, or
        `analyses`. Bare keyword arguments are a shorthand for parameter
        conditions. `fields` filters on top-level columns (status, author,
        git hash, ...). `before`/`after` filter on the run date. Presence
        filters (`has_*`, `tags`) keep only runs that have the named item.

        Cheap criteria (parameters, metadata, tags, date, fields, presence) are
        resolved entirely from the database; result/analysis value conditions
        read the glob, but only for runs that already passed the cheap filters.

        Example:
            ```python
            project.query(optimizer="adam")                       # param equality
            project.query(learning_rate=lambda lr: lr < 0.1)      # param predicate
            project.query(metadata={"sillon.language": "python"})
            project.query(tags="baseline", after="2026-06-01")
            project.query(fields={"status": "SUCCESS"})
            project.query(results={"final_loss": lambda v: v < 0.05})
            project.query(tags="prod", results={"loss": lambda v: v < 0.1})
            ```

        Args:
            has_parameter (str | list, optional): Parameter name(s) that must exist.
            has_metadata (str | list, optional): Metadata name(s) that must exist.
            has_result (str | list, optional): Result/artifact name(s) that must exist.
            has_analysis (str | list, optional): Analysis name(s) that must exist.
            has_artifact (str | list, optional): Artifact name(s) that must exist.
            has_tag (str | list, optional): Tag(s) the run must have.
            tags (str | list, optional): Alias for `has_tag`.
            parameters (dict, optional): Parameter value/predicate conditions.
            metadata (dict, optional): Metadata value/predicate conditions.
            results (dict, optional): Result value/predicate conditions.
            analyses (dict, optional): Analysis value/predicate conditions.
            fields (dict, optional): Conditions on top-level columns (e.g.
                `{"status": "SUCCESS", "author": "doph"}`).
            before (datetime | str, optional): Keep runs created before this date.
            after (datetime | str, optional): Keep runs created after this date.
            **param_conditions: Shorthand parameter value/predicate conditions.

        Returns:
            RunCollection: The matching runs.
        """
        merged_parameters = {**(parameters or {}), **param_conditions} or None
        merged_tags = (_as_list(has_tag) or []) + (_as_list(tags) or [])
        names = query_runs(
            self.engine,
            self.storage_root,
            parameters=merged_parameters,
            metadata=metadata,
            results=results,
            analyses=analyses,
            fields=fields,
            has_parameter=_as_list(has_parameter),
            has_metadata=_as_list(has_metadata),
            has_result=_as_list(has_result),
            has_analysis=_as_list(has_analysis),
            has_artifact=_as_list(has_artifact),
            has_tag=merged_tags or None,
            before=before,
            after=after,
        )
        return RunCollection(
            [
                Run(name=name, engine=self.engine, storage_root=self.storage_root)
                for name in names
            ]
        )

    def get(self, run_name: str) -> Run:
        """Loads a single run by name or uuid.

        Args:
            run_name (str): The name or uuid of the run.

        Raises:
            LookupError: If the run does not exist in the project database.

        Returns:
            Run: The loaded run handle.
        """
        run = Run(name=run_name, engine=self.engine, storage_root=self.storage_root)
        run._load_snapshot()  # Fail early if the run does not exist
        return run

    # ---------------------------------------------------------
    # Run annotation and comparison
    # ---------------------------------------------------------

    def add(self, run_names, notes=None, tags=None) -> dict:
        """Appends notes or tags to existing runs, like `sillon add`.

        Args:
            run_names (str | list): The run name(s) to annotate.
            notes (str | list, optional): Note(s) to append.
            tags (str | list, optional): Tag(s) to append.

        Returns:
            dict: The engine status payload of the operation.
        """
        return add_metadata_to_runs(
            self.engine,
            run_names=_as_list(run_names),
            notes=_as_list(notes),
            tags=_as_list(tags),
        )

    def delete_run(self, run) -> dict:
        """Permanently deletes a run (its stored data and database row).

        Args:
            run (Run | str): A `Run` handle, or the run name/uuid to delete.

        Returns:
            dict: `{"status": "success", "deleted": str, "freed_bytes": int}`,
                or an error status if the run does not exist.
        """
        name = run.name if isinstance(run, Run) else run
        return engine_delete_run(self.engine, self.storage_root, name)

    def rename(self, run, new_name: str) -> dict:
        """Renames a run, rejecting the rename if `new_name` is already taken.

        Args:
            run (Run | str): A `Run` handle, or the run name/uuid to rename.
            new_name (str): The new run name.

        Returns:
            dict: `{"status": "success", "old": ..., "new": ...}` or an error
                status.
        """
        name = run.name if isinstance(run, Run) else run
        return engine_rename_run(self.engine, name, new_name)

    def trace(self, file_or_hash) -> list:
        """Finds which run(s) own a file, by its content hash.

        Pass a file path (it gets hashed) or a hash string. Useful to trace a
        stray figure/artifact back to the run that produced it.

        Args:
            file_or_hash (str | Path): A file path or a SHA-256 hash.

        Returns:
            list[dict]: One `{run_name, run_uuid, kind, name}` per match.
        """
        return engine_trace(self.engine, file_or_hash)

    def diff(self, run_name1: str, run_name2: str, max_bytes: int = None) -> dict:
        """Compares two runs: parameters, code, results and context.

        Richer than `compare`, which only reaches parameters, status, runtime
        and a source-text diff. This also reports whether the code differed *in
        logic* or only in a tuned constant, and whether the results moved —
        arrays by shape, dtype and hash rather than element by element.

        Example:
            ```python
            d = project.diff("baseline", "refined")
            d["code"]["same_logic"]          # was this a fair comparison?
            d["parameters"]["changed"]       # {key: {old, new, delta_pct}}
            d["results"]["rmse"]["delta_pct"]
            ```

        Args:
            run_name1 (str): Baseline run name, uuid, or uuid prefix.
            run_name2 (str): Target run.
            max_bytes (int, optional): Largest result to load for comparison.
                Bigger ones are compared by shape and dtype only.

        Raises:
            LookupError: If either run cannot be found.

        Returns:
            dict: `{"runs", "parameters", "code", "results", "context"}`.
        """
        return engine_diff(self.engine, self.storage_root, run_name1, run_name2, max_bytes)

    def diff_across(self, run_names=None, **query) -> dict:
        """What varies, and what is held fixed, across a set of runs.

        The question a sweep leaves behind months later: which knobs were
        actually turned?

        Example:
            ```python
            project.diff_across(has_tag="sweep")
            # {"varying": {"degree": [1,2,3,4,5], "ridge": [0.0, 0.1]},
            #  "constant": {"seed": 7, "solver": "lstsq"}, ...}
            ```

        Args:
            run_names (list[str], optional): Explicit runs. Omit to use every
                run matching the filters.
            **query: Cheap filters (`has_tag`, `fields`, `parameters`, ...).

        Returns:
            dict: `{"run_count", "varying", "constant", "logic_versions", "runs"}`.
        """
        return engine_diff_across(self.engine, run_names, **query)

    def like(self, run, limit: int = 10) -> list:
        """The runs most similar to this one, by shared configuration.

        "Did I do something close to this?" — more useful than an exact-match
        check, which only fires on a perfect repeat and tells you nothing about
        the near misses.

        Example:
            ```python
            for match in project.like("happy_perlman"):
                print(f"{match['score']:.0%}", match["name"], match["changes"])
            ```

        Args:
            run (str | Run): The run to compare against.
            limit (int): How many matches to return.

        Raises:
            LookupError: If the run cannot be found.

        Returns:
            list[dict]: `{"name", "uuid", "score", "differing", "changes",
                "same_code"}`, best match first.
        """
        name = run.name if isinstance(run, Run) else run
        return engine_find_similar(self.engine, name, limit)["matches"]

    def versions(self) -> list:
        """The project's runs grouped by the code version that produced them.

        The notebook counterpart of `sillon versions`. A version covers the
        entry script and your own modules, hashed so a tuned constant does not
        read as a change — see the Code versions guide.

        Example:
            ```python
            for group in project.versions():
                print(group["logic_version"][:8], group["run_count"])

            current = project.versions()[0]["logic_version"]
            clean = project.query(fields={"logic_version": current})
            ```

        Returns:
            list[dict]: `{"logic_version", "run_count", "runs", "first_seen",
                "last_seen", "constant_variants", "files", "partial"}`, most
                recent first.
        """
        return engine_code_versions(self.engine)

    def version_runs(self, version: str) -> "RunCollection":
        """The runs one code version produced, newest first.

        The notebook counterpart of `sillon versions <version> list`.

        Example:
            ```python
            buggy = project.version_runs("c8d012")
            print(len(buggy), "runs used the code with the bug")
            for run in buggy:
                print(run.name)
            ```

        Args:
            version (str): A version hash or an unambiguous prefix.

        Raises:
            LookupError: If no version matches, or a prefix matches several.

        Returns:
            RunCollection: The runs, loaded lazily like any query result.
        """
        detail = engine_code_version_runs(self.engine, version)
        return RunCollection(
            [
                Run(name=run["name"], engine=self.engine, storage_root=self.storage_root)
                for run in detail["runs"]
            ]
        )

    def version_diff(self, old: str, new: str, show: bool = True) -> dict:
        """The source change between two code versions, file by file.

        The notebook counterpart of `sillon versions diff <old> <new>`.

        Example:
            ```python
            versions = project.versions()
            change = project.version_diff(versions[1]["logic_version"],
                                          versions[0]["logic_version"])
            print(change["files"]["model.py"]["diff"])
            ```

        Args:
            old (str): The baseline version (hash or unambiguous prefix).
            new (str): The version compared with it.
            show (bool): Print the summary and the coloured diff.

        Raises:
            LookupError: If either version cannot be found unambiguously.

        Returns:
            dict: `{"versions", "partial", "files", "constants_differ",
                "source_diff"}`; each file is `{"status", "diff", "missing"}`,
                status being added, removed, changed, constants, cosmetic or
                same.
        """
        result = engine_diff_code_versions(self.engine, self.storage_root, old, new)
        if show:
            from silloncore.display import print_code_version_diff

            print_code_version_diff(result)
        return result

    def prune(self, run_names=None, before=None, keep_metadata: bool = True) -> dict:
        """Frees disk space by deleting the stored data of selected runs.

        With `keep_metadata` the database rows survive, so you still know what
        you ran and with which parameters — only the heavy data goes. Set it
        False to remove the rows too, which is irreversible.

        Requires a scope: pass `run_names` or `before`, never neither.

        Args:
            run_names (list[str], optional): Runs to prune.
            before (str, optional): Prune runs older than this date or age.
            keep_metadata (bool): Keep the database rows. Defaults to True.

        Returns:
            dict: `{"pruned", "freed_bytes", ...}`.
        """
        return engine_prune(
            self.engine, self.storage_root,
            run_names=run_names, before=before, keep_metadata=keep_metadata,
        )

    # ---------------------------------------------------------
    # Moving runs between projects
    # ---------------------------------------------------------

    def export(self, run_names=None, dest=None, with_data: bool = True, **query) -> dict:
        """Writes runs to a portable bundle another machine can import.

        A different thing from `Run.report()`, which produces a zip for a
        person to read and is lossy by design. A bundle is complete and is
        meant to be read back by sillon.

        Example:
            ```python
            project.export(tags="sweep", dest="/Volumes/share/")
            project.export(["deg3"], dest="deg3.sillon")
            ```

        Args:
            run_names (list[str], optional): Explicit runs. Omit to use every
                run matching `query`, or the whole project when there is none.
            dest (str | Path, optional): A file to write, or a directory to
                write a self-describing name into.
            with_data (bool): Include the heavy data. Defaults to True; False
                writes an index-only bundle whose runs import as stubs.
            **query: The same cheap filters as `query()` (`tags`, `before`, ...).

        Returns:
            dict: `{"path", "runs", "bytes", "with_data", "skipped_data"}`.
        """
        tags = query.pop("tags", None)
        if tags is not None:
            query["has_tag"] = _as_list(tags)
        return engine_export(
            self.engine,
            self.storage_root,
            self.path,
            run_names=_as_list(run_names),
            dest=dest,
            with_data=with_data,
            **query,
        )

    def import_from(self, path, with_data: bool = True, dry_run: bool = False) -> dict:
        """Adds every run a source has and this project does not.

        The source is a bundle file, or **another project directory** on this
        machine — crossing a machine boundary needs a bundle, merging two
        projects that are both right here does not.

        Union, never overwrite: a run already here is left alone, and an
        incoming name that is taken gets suffixed with where it came from. Safe
        to repeat — re-importing is how you find out whether a source has
        anything new in it.

        Example:
            ```python
            project.import_from("lattice~laptop.sillon", dry_run=True)
            project.import_from("~/old-phd/shaking")
            ```

        Args:
            path (str | Path): A bundle file, or a project directory.
            with_data (bool): Copy the heavy data. Defaults to True.
            dry_run (bool): Report what would happen and change nothing.

        Returns:
            dict: What was (or would be) imported — see
                `silloncore.engine.import_from`.
        """
        return engine_import(
            self.engine, self.storage_root, path,
            with_data=with_data, dry_run=dry_run,
        )

    def import_tree(self, root, with_data: bool = True, dry_run: bool = False) -> dict:
        """Finds every project under a directory and imports each of them.

        For a history of projects made wherever the script happened to be.
        This project is left out of its own scan.

        Example:
            ```python
            project.import_tree("~/Code/phd", dry_run=True)
            ```

        Args:
            root (str | Path): The directory to search.
            with_data (bool): Copy the heavy data. Defaults to True.
            dry_run (bool): Report what would happen and change nothing.

        Returns:
            dict: `{"root", "sources", "imported", "skipped"}` — see
                `silloncore.engine.scan_and_import`.
        """
        return engine_scan_import(
            self.engine, self.storage_root, self.path, root,
            with_data=with_data, dry_run=dry_run,
        )

    # ---------------------------------------------------------
    # Health
    # ---------------------------------------------------------

    def check(self) -> dict:
        """Everything in the project that no longer adds up.

        Runs whose data is gone, data no run claims, lineage pointing at runs
        that are not here, source blobs referenced but not stored, a storage
        root that has moved, a registry entry that disagrees.

        Example:
            ```python
            for finding in project.check()["findings"]:
                print(finding["severity"], finding["message"])
            ```

        Returns:
            dict: `{"project", "run_count", "findings", "counts", "healthy"}`.
        """
        return engine_check(self.engine, self.storage_root, self.path)

    def repair(self) -> dict:
        """Applies the fixes from `check()` that cannot lose anything.

        Re-registers the project, and deletes data and source blobs no run
        refers to. Never touches a run row: anything whose fix is a judgement
        call is reported and left alone.

        Returns:
            dict: The check result, plus `{"repaired", "freed_bytes",
                "remaining"}`.
        """
        return engine_repair(self.engine, self.storage_root, self.path)

    # ---------------------------------------------------------
    # Container protocol
    # ---------------------------------------------------------

    def __getitem__(self, key) -> Run:
        if isinstance(key, str):
            return self.get(key)
        return self.runs()[key]

    def __len__(self):
        return len(self.runs())

    def __iter__(self):
        return iter(self.runs())

    def __repr__(self):
        label = self.name or self.path.name
        return f"Project({label} @ {self.path})"


def load_project(name_or_path=None) -> Project:
    """Loads a sillon project by registered name, or by path.

    With no argument, the project you are inside — searching upward, so a
    notebook in a subdirectory opens the project it belongs to.

    A name is matched against this machine's registry, case-insensitively and
    by unique prefix, so the output of `list_projects()` can be used directly.
    A path wins over a name when both would match.

    Example:
        ```python
        sl.load_project()                    # the one I am in
        sl.load_project("Shaking Lattice")   # by name, from anywhere
        sl.load_project("~/Code/phd/shaking")
        ```

    Args:
        name_or_path (str | Path, optional): A registered project name, a path
            inside a project, or a project root.

    Raises:
        FileNotFoundError: If a path is given and no project contains it.
        LookupError: If a name matches nothing, or matches several projects.

    Returns:
        Project: The loaded project.
    """
    if name_or_path is None:
        return Project(None)

    # A path that exists and is (or is inside) a project is unambiguous, so it
    # takes precedence over the registry -- a project named after a directory
    # you happen to be standing in must not shadow that directory.
    candidate = Path(name_or_path).expanduser()
    if candidate.exists() and find_project_root(candidate) is not None:
        return Project(candidate)

    from silloncore.projects import find_project

    record = find_project(str(name_or_path))
    if record is not None:
        return Project(record["project_path"])

    # Nothing matched. Which error depends on what they seem to have meant.
    if candidate.exists() or os.sep in str(name_or_path):
        return Project(candidate)  # raises FileNotFoundError, with the path in it
    raise LookupError(
        f"No registered project matches '{name_or_path}'. "
        "Use sillonlab.list_projects() to see what is registered "
        "(a name must be unique, or give the path instead)."
    )
