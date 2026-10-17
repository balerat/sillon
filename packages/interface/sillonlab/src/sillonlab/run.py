from pathlib import Path
from typing import Any, List, Optional, overload

from silloncommon.access_log import record_read
from silloncore.engine import (
    get_run_snapshot,
    match_run,
    load_run_result,
    load_run_parameter,
    load_run_artifact,
    load_run_source,
    load_run_figure,
    load_run_analysis,
    add_run_analysis,
    add_metadata_to_runs,
    delete_run as _engine_delete_run,
    rename_run as _engine_rename_run,
    find_children as _engine_find_children,
    fetch_run_result,
    get_run_sizes,
    export_run,
    build_run_report,
    export_run_report,
)
from silloncore.display import render_run_card, render_to_html

from sillonlab.display import print_run, print_run_table


def _as_list(value):
    """Normalizes a str/list/None argument to a list (or None)."""
    if value is None:
        return None
    return [value] if isinstance(value, str) else list(value)


class Run:
    """A lazy handle on a single logged simulation run.

    The object is cheap to create: it only holds the run name and the project
    pointers. All the data is fetched through the silloncore engine on first
    access and cached, so a notebook can hold hundreds of handles for free.

    Attributes:
        name (str): The human-readable name of the run.
        uuid (str): The unique identifier of the run (available after the
            first data access).
        timestamp (str): The creation date of the run.
        status (str): The final execution status of the run.
    """

    def __init__(
        self,
        name: str = None,
        engine=None,
        storage_root: Path = None,
        context: dict = None,
        uuid: str = None,
    ) -> None:
        """Initializes the run handle.

        Args:
            name (str, optional): The run name (or uuid) used to query the
                engine. Optional only when `uuid` is given.
            engine (Engine): The active SQLAlchemy engine of the project.
            storage_root (Path): The root folder holding the `glob` and
                `artifact` directories of the project.
            context (dict, optional): A summary dictionary as returned by
                `silloncore.engine.get_project_context` to pre-fill the
                lightweight fields. Defaults to None.
            uuid (str, optional): The run's uuid. When given it is what the
                handle looks the run up by, and `name` is only a label until
                the snapshot loads. Names are not unique — two machines
                merged into one project can each contribute a `deg3` — so
                anything that already knows the uuid should pass it.
        """
        self.engine = engine
        self.storage_root = Path(storage_root)

        context = context or {}
        self.uuid = uuid or context.get("uuid")
        self._name = name
        self.timestamp = context.get("timestamp")
        self.status = context.get("status")

        if self.uuid is None and name is None:
            raise ValueError("A Run needs a name or a uuid.")

        # When the handle was built from a uuid, any name we were handed is a
        # label from elsewhere -- a lineage edge carries the name the parent
        # had on the machine where the link was made, which an import may have
        # had to change. So it is a hint for error messages, not the name, and
        # `.name` resolves it on first read.
        self._name_is_authoritative = uuid is None or name is None
        self._snapshot = None

    # ---------------------------------------------------------
    # Internal loading helper
    # ---------------------------------------------------------

    def _load_snapshot(self) -> dict:
        """Fetches and caches the full run snapshot from the engine."""
        if self._snapshot is None:
            # The uuid is the run's identity; the name is a label that another
            # machine may also have used. Look up by uuid whenever we have one.
            snapshot = get_run_snapshot(self.engine, self.uuid or self.name)
            if snapshot is None:
                raise LookupError(self._missing_message())
            self._snapshot = snapshot
            self._name = snapshot["name"]
            self._name_is_authoritative = True
            self.uuid = snapshot["uuid"]
            self.timestamp = snapshot["date"]
            self.status = snapshot["status"]
        return self._snapshot

    @property
    def name(self) -> str:
        """The run's name in *this* project.

        Reading it loads the snapshot when the handle was built from a uuid,
        because until then the only name available came from somewhere else
        and may belong to a different run locally.
        """
        if not self._name_is_authoritative and self._snapshot is None:
            self._load_snapshot()
        return self._name

    @name.setter
    def name(self, value: str) -> None:
        self._name = value
        self._name_is_authoritative = True

    def _missing_message(self) -> str:
        """Why a lookup failed — naming both halves of the identity.

        A uuid that is not here usually means a lineage edge whose other end
        was never imported, and saying only the name makes that look like a
        typo. `sillon check` lists these.
        """
        if self.uuid and self._name:
            return (
                f"Run '{self._name}' ({self.uuid}) is not in this project. "
                "A lineage edge can point at a run that was never imported."
            )
        if self.uuid:
            return f"No run with uuid '{self.uuid}' in this project."
        return f"Run '{self._name}' not found in the project database."

    # ---------------------------------------------------------
    # Tracked data as properties
    # ---------------------------------------------------------

    @property
    def parameters(self) -> dict:
        """All logged parameters of the run as a dictionary."""
        return dict(self._load_snapshot()["parameters"])

    @property
    def results(self) -> List[str]:
        """The names of all logged results and artifacts of the run."""
        snapshot = self._load_snapshot()
        return list(snapshot["results"].keys()) + list(snapshot["artifacts"].keys())

    @property
    def metadata(self) -> dict:
        """All logged metadata of the run as a dictionary."""
        return dict(self._load_snapshot()["meta_data"])

    @property
    def tags(self) -> list:
        """The tags attached to the run."""
        return list(self._load_snapshot()["tag"] or [])

    @property
    def notes(self) -> list:
        """The notes attached to the run."""
        return list(self._load_snapshot()["note"] or [])

    @property
    def runtime(self) -> Optional[str]:
        """The execution duration of the run."""
        return self._load_snapshot()["runtime"]

    @property
    def figures(self) -> dict:
        """The figures logged during the run, with their provenance metadata.

        Each entry maps the figure name to its metadata: the `used` key lists
        the parameters/results the figure was built from.
        """
        return {
            name: dict(figure["meta"] or {})
            for name, figure in self._load_snapshot()["figures"].items()
        }

    @property
    def analyses(self) -> dict:
        """The post-processed analyses attached to the run, with their context."""
        return {
            name: dict(analysis["meta"] or {})
            for name, analysis in self._load_snapshot()["analyses"].items()
        }

    def parents(self) -> "RunCollection":
        """Runs this run derives from (lineage) — as walkable `Run` handles.

        Inheritance copies nothing; it only records the link. Walk back to read
        a parent's parameters, e.g. `run.parents()[0].load_parameter("lr")`.

        The edge carries both the uuid and the name the parent had when the
        link was made. The handle follows the **uuid**: a project that two
        machines were merged into can hold more than one run called `deg3`,
        and the name in the edge would then find the wrong one.
        """
        return RunCollection(
            [
                Run(
                    name=edge.get("name"),
                    uuid=edge.get("uuid"),
                    engine=self.engine,
                    storage_root=self.storage_root,
                )
                for edge in (self._load_snapshot().get("parents") or [])
                if edge.get("uuid") or edge.get("name")
            ]
        )

    def parent_links(self) -> list:
        """The raw parent edges (`[{"uuid", "name"}, ...]`)."""
        return list(self._load_snapshot().get("parents") or [])

    def children(self) -> "RunCollection":
        """Runs that derive from this run (reverse lineage), as `Run` handles."""
        self._load_snapshot()  # ensure self.uuid is populated
        return RunCollection(
            [
                Run(
                    name=child["name"],
                    uuid=child["uuid"],
                    engine=self.engine,
                    storage_root=self.storage_root,
                )
                for child in _engine_find_children(self.engine, self.uuid)
            ]
        )

    # ---------------------------------------------------------
    # Loading functions
    # ---------------------------------------------------------

    def _items_read_from_me(self) -> list:
        """Which of this run's values this process has loaded.

        An analysis is normally computed from data you just loaded, and the
        access log already knows what that was — so `used=` can be inferred
        instead of retyped. Explicit beats inferred whenever you pass it.
        """
        from silloncommon.access_log import reads

        try:
            self._load_snapshot()
            for entry in reads():
                if entry["uuid"] == str(self.uuid):
                    return list(entry["items"])
        except Exception:
            pass
        return []

    def _note_read(self, item: str = None) -> None:
        """Record that this process pulled this run's data.

        A run logged afterwards in the same process picks this up and records a
        parent edge, so deriving from an earlier run needs no `inherit=`. See
        `silloncommon.access_log`.

        Only *data* loads call this. Browsing a project — listing runs, reading
        `.parameters`, building a dataframe — records nothing, because looking
        at a run is not deriving from it.
        """
        try:
            self._load_snapshot()  # populates self.uuid
            record_read(self.uuid, self.name, item)
        except Exception:
            # Provenance is a bonus; it must never break a load.
            pass


    def _load_parameter(self, name: str) -> Any:
        # Heavy array parameters are read back from the glob; light ones come
        # straight from the database (engine handles both transparently).
        return load_run_parameter(self.storage_root, self._load_snapshot(), name)

    def _load_metadata(self, name: str) -> Any:
        snapshot = self._load_snapshot()
        if name not in snapshot["meta_data"]:
            raise LookupError(f"Invalid metadata '{name}' for run '{self.name}'.")
        return snapshot["meta_data"][name]

    @staticmethod
    def _load_many(loader, names: tuple, kind: str):
        if len(names) == 0:
            raise ValueError(f"Error loading {kind}: please provide a {kind} name.")
        if not all(isinstance(name, str) for name in names):
            raise ValueError(f"Error loading {kind}: names must be strings.")
        if len(names) == 1:
            return loader(names[0])
        return [loader(name) for name in names]

    def load_parameter(self, *names: str) -> Any:
        """Loads one or more parameter values by name.

        Args:
            *names (str): The parameter name(s) to load.

        Returns:
            Any: The value if one name is given, otherwise a list of values.
        """
        for name in names:
            self._note_read(name)
        return self._load_many(self._load_parameter, names, "parameter")

    def load_result(self, *names: str) -> Any:
        """Loads one or more results by name, through the engine.

        Heavy results saved to the HDF5 glob are read back from disk. Results
        logged as artifacts return the path to the stored copy. Plain values
        or external paths are returned as stored in the database.

        Args:
            *names (str): The result name(s) to load.

        Returns:
            Any: The value if one name is given, otherwise a list of values.
        """
        snapshot = self._load_snapshot()
        for name in names:
            self._note_read(name)
        return self._load_many(
            lambda name: load_run_result(self.storage_root, snapshot, name),
            names,
            "result",
        )

    def load_metadata(self, *names: str) -> Any:
        """Loads one or more metadata values by name, or all of them.

        Args:
            *names (str): The metadata name(s) to load. If omitted, the whole
                metadata dictionary is returned.

        Returns:
            Any: The full dictionary, a single value, or a list of values.
        """
        if len(names) == 0:
            return self.metadata
        return self._load_many(self._load_metadata, names, "metadata")

    def load_artifact(self, name: str) -> Path:
        """Resolves the on-disk location of a saved artifact.

        Args:
            name (str): The result name the artifact was logged under.

        Returns:
            Path: The path to the artifact file, or to its folder if the
                artifact holds several files.
        """
        self._note_read(name)
        return load_run_artifact(self.storage_root, self._load_snapshot(), name)

    def load_source(self) -> Optional[str]:
        """Loads the main script source code recorded for the run."""
        return load_run_source(self.storage_root, self._load_snapshot())

    def load_figure(self, name: str) -> Path:
        """Resolves the on-disk location of a figure logged during the run.

        Args:
            name (str): The name the figure was logged under.

        Returns:
            Path: The path to the figure file (e.g., to open or display in
                a notebook with `IPython.display.Image`).
        """
        self._note_read(name)
        return load_run_figure(self.storage_root, self._load_snapshot(), name)

    def fetch(self, name: str, dest=None) -> Path:
        """Fetches a result, artifact, or figure as a file on disk.

        Artifacts and figures are copied as-is; glob results are saved as
        `.npy` (or `.txt` for strings). Use `load_result` instead to get the
        value directly in memory.

        Args:
            name (str): The result, artifact, or figure name to fetch.
            dest (str | Path, optional): The destination directory. Defaults
                to the current working directory.

        Returns:
            Path: The path of the fetched copy.
        """
        return fetch_run_result(self.storage_root, self._load_snapshot(), name, dest)

    def sizes(self) -> dict:
        """Measures the storage footprint of every stored item of the run.

        Returns:
            dict: Mapping of item names to `{"kind": str, "bytes": int}`.
        """
        return get_run_sizes(self.storage_root, self._load_snapshot())

    def export(self, dest=None, format: str = "npz") -> dict:
        """Exports the stored data of the run into a portable file.

        Args:
            dest (str | Path, optional): Output file (or folder for "npy").
                Defaults to `<run_name>_export.<ext>` in the current directory.
            format (str): One of "npz", "npy", "hdf5". The hdf5 export also
                embeds the parameters and run identity. Defaults to "npz".

        Returns:
            dict: `{"path": Path, "exported": [names], "skipped": [names]}`.
        """
        return export_run(self.storage_root, self._load_snapshot(), dest, format)

    def report(self, dest=None, with_data: bool = False) -> Path:
        """Writes the run up as a zip for a person to read.

        Not a *bundle*: this is lossy on purpose and nothing reads it back. To
        move runs to another project or machine, see `Project.export`.

        The report answers "what did this run use and do": a JSON manifest, a
        readable `report.md`, the recorded entry script, and optionally the
        run's data as HDF5. Ideal to archive a run or drop it in a thesis
        appendix.

        Args:
            dest (str | Path, optional): Output zip path. Defaults to
                `<run_name>_report.zip` in the current directory.
            with_data (bool): Also embed results/analyses as HDF5. Defaults
                to False.

        Returns:
            Path: The path of the written zip.
        """
        return export_run_report(
            self.engine, self.storage_root, self._load_snapshot(), dest, with_data
        )

    def manifest(self) -> dict:
        """Returns the structured run report as a dictionary (no file written)."""
        return build_run_report(self.engine, self.storage_root, self._load_snapshot())

    # ---------------------------------------------------------
    # Annotation functions
    # ---------------------------------------------------------

    def _annotate(self, **kwargs) -> dict:
        out = add_metadata_to_runs(self.engine, [self.name], **kwargs)
        self._snapshot = None  # Invalidate the cache so new data is visible
        return out

    def add_note(self, note) -> dict:
        """Appends one or more notes to the run.

        Args:
            note (str | list): The note(s) to append.
        """
        return self._annotate(notes=[note] if isinstance(note, str) else list(note))

    def add_tag(self, tag) -> dict:
        """Appends one or more tags to the run.

        Args:
            tag (str | list): The tag(s) to append.
        """
        return self._annotate(tags=[tag] if isinstance(tag, str) else list(tag))

    def add_metadata(self, key_or_dict, value=None) -> dict:
        """Merges metadata into the run.

        Args:
            key_or_dict (str | dict): A metadata key, or a dictionary of
                metadata key/value pairs.
            value (Any, optional): The value when a single key is given.
        """
        if isinstance(key_or_dict, str):
            if value is None:
                raise ValueError(f"You provided a metadata key '{key_or_dict}' but no value.")
            metadata = {key_or_dict: value}
        else:
            metadata = dict(key_or_dict)
        return self._annotate(metadata=metadata)

    def add_analysis(self, name: str, data, used=None, **info) -> dict:
        """Attaches post-processed data to the run for later reuse.

        Use this when you derive new data from the run after the fact: for
        example, if the simulation fitted a function, store `f(x)` evaluated
        on your grid of interest and reload it later with `load_analysis`.

        `used` records which of the run's own values the analysis was computed
        from — the same idea as `log_figure(used=...)`, so a derived quantity
        does not lose its origin the moment you compute it:

        ```python
        spectrum = np.fft.rfft(run.load_result("field"))
        run.add_analysis("spectrum", spectrum, used=["field"])
        ```

        Omit it and sillon fills it in from what this process actually loaded
        from this run, which is usually exactly right.

        Args:
            name (str): The analysis name.
            data (Any): The processed data to store (array-like).
            used (str | list, optional): The run's results/parameters this was
                computed from. Inferred from what you loaded when omitted.
            **info: Free-form context saved with the analysis (e.g.
                `comment="evaluated on fine grid"`).

        Returns:
            dict: The stored analysis row (name, hash, date...).
        """
        if used is None:
            used = self._items_read_from_me()
        elif isinstance(used, str):
            used = [used]
        info["used"] = sorted(set(used or []))

        row = add_run_analysis(
            self.engine, self.storage_root, self._load_snapshot(), name, data, info
        )
        self._snapshot = None  # Invalidate the cache so new data is visible
        return row

    def load_analysis(self, name: str) -> Any:
        """Loads back a post-processed analysis attached to the run.

        Args:
            name (str): The analysis name to load.

        Returns:
            Any: The stored analysis data.
        """
        self._note_read(name)
        return load_run_analysis(self.storage_root, self._load_snapshot(), name)

    # ---------------------------------------------------------
    # Analysis helpers
    # ---------------------------------------------------------

    def to_dataframe(self, metadata: bool = False, results: bool = False):
        """Builds a single-row pandas DataFrame of the run.

        Args:
            metadata (bool): If True, metadata keys are added as columns.
            results (bool): If True, results are loaded and added as columns.

        Returns:
            pandas.DataFrame: A one-row summary of the run.
        """
        return RunCollection([self]).to_dataframe(metadata=metadata, results=results)

    # ---------------------------------------------------------
    # Deletion
    # ---------------------------------------------------------

    def delete(self) -> dict:
        """Permanently deletes this run — its stored data and database row.

        This is irreversible: the run's glob, artifacts and figures are removed
        from disk and its database entry (with linked artifacts/figures/
        analyses) is dropped. After this call the handle is stale.

        Returns:
            dict: `{"status": "success", "deleted": str, "freed_bytes": int}`,
                or an error status if the run no longer exists.
        """
        out = _engine_delete_run(self.engine, self.storage_root, self.name)
        self._snapshot = None  # Invalidate the cache; the run is gone
        return out

    def rename(self, new_name: str) -> dict:
        """Renames the run, rejecting the rename if `new_name` is already taken.

        Args:
            new_name (str): The new run name.

        Returns:
            dict: `{"status": "success", "old": ..., "new": ...}` or an error
                status (e.g. the name clashes with an existing run).
        """
        out = _engine_rename_run(self.engine, self.name, new_name)
        if out["status"] == "success":
            self.name = out["new"]
            self._snapshot = None  # Invalidate the cache; name changed
        return out

    # ---------------------------------------------------------
    # Display
    # ---------------------------------------------------------

    def show(self) -> None:
        """Pretty-prints the run as a detail card (terminal or notebook)."""
        print_run(self)

    def _repr_html_(self) -> str:
        """Renders the themed run card as HTML for Jupyter."""
        return render_to_html(render_run_card(self.manifest()))

    def __repr__(self):
        status = f" [{self.status}]" if self.status else ""
        return f"Run({self.name}{status})"


class RunCollection:
    """A list-like container of `Run` objects with analysis helpers."""

    def __init__(self, runs: List[Run]) -> None:
        self._runs = list(runs)

    def __len__(self):
        return len(self._runs)

    def __iter__(self):
        return iter(self._runs)

    @overload
    def __getitem__(self, key:int|str) -> Run: ...
    @overload
    def __getitem__(self, key:slice) -> "RunCollection": ...

    def __getitem__(self, key):
        if isinstance(key, str):
            # Names are known without a database round trip, so try them first.
            for run in self._runs:
                if run.name == key:
                    return run
            # `uuid` is only populated once a run's snapshot is loaded, so a
            # uuid lookup on a freshly returned query() collection used to miss
            # every time. Load lazily, and only if the name pass found nothing.
            for run in self._runs:
                if run.uuid is None:
                    run._load_snapshot()
                if run.uuid == key:
                    return run
            raise KeyError(f"No run named '{key}' in the collection.")
        if isinstance(key, slice):
            return RunCollection(self._runs[key])
        return self._runs[key]

    def __repr__(self):
        return f"RunCollection({[run.name for run in self._runs]})"

    def _repr_html_(self) -> str:
        """Renders the themed summary table as HTML for Jupyter."""
        from rich.console import Console

        from silloncore.display import themed_table, status_text, short_id, relative_time, c

        table = themed_table()
        table.add_column("ID", style="dim")
        table.add_column("Run Name")
        table.add_column("When")
        table.add_column("Params", justify="center")
        table.add_column("Results", justify="center")
        table.add_column("Tags")
        table.add_column("Status", justify="center")
        for run in self._runs:
            params = run.parameters  # forces snapshot load (populates uuid)
            table.add_row(
                short_id(run.uuid or ""),
                run.name,
                relative_time(run.timestamp),
                str(len(params)),
                str(len(run.results)),
                ", ".join(run.tags),
                status_text(run.status),
            )
        rec = Console(record=True, width=110)
        rec.print(table)
        return rec.export_html(inline_styles=True)

    def list(self) -> List[str]:
        """Returns the names of all runs in the collection."""
        return [run.name for run in self._runs]

    def filter(self, predicate) -> "RunCollection":
        """Returns a new collection of the runs matching the predicate.

        Args:
            predicate (Callable[[Run], bool]): A function tested on each run.
        """
        return RunCollection([run for run in self._runs if predicate(run)])

    def sort_by(self, key, reverse: bool = False) -> "RunCollection":
        """Returns a new collection ordered by `key`.

        `key` is either a callable taking a Run, or the name of a parameter or
        result to order on -- so the common question ("my five best runs") is
        one call:

        ```python
        best = project.query(status="SUCCESS").sort_by("final_loss")[:5]
        worst_first = runs.sort_by(lambda r: r.runtime, reverse=True)
        ```

        Runs missing the named key sort last, whatever the direction, so a
        partially-logged run never displaces a real result. But a key that
        **no** run has raises, rather than quietly returning the collection in
        the order it already had — a typo there would otherwise hand you the
        first five runs you happened to log and let you call them the best.

        Args:
            key (Callable[[Run], Any] | str): A key function, or a parameter or
                result name.
            reverse (bool): Descending order. Defaults to False.

        Raises:
            LookupError: If no run in the collection has `key`.
            TypeError: If the values cannot be ordered against each other.

        Returns:
            RunCollection: A new collection; the original is left untouched.
        """
        if callable(key):
            return RunCollection(sorted(self._runs, key=key, reverse=reverse))

        missing = object()

        def _lookup(run):
            if key in run.parameters:
                value = run.parameters[key]
                # A heavy parameter keeps only a reference in the database --
                # the array itself is in the glob. Resolve it, as this already
                # did for results, instead of trying to order the markers.
                if isinstance(value, dict) and value.get("__sillon_array_ref__"):
                    try:
                        return run.load_parameter(key)
                    except (LookupError, OSError):
                        return missing
                return value
            if key in run.results:
                try:
                    return run.load_result(key)
                except LookupError:
                    return missing
            return missing

        decorated = [(_lookup(run), run) for run in self._runs]
        present = [(value, run) for value, run in decorated if value is not missing]
        absent = [run for value, run in decorated if value is missing]

        if self._runs and not present:
            raise LookupError(
                f"Cannot sort by '{key}': no run in this collection has a "
                f"parameter or result of that name. "
                f"`runs[0].parameters` and `.results` list what is available."
            )

        try:
            present.sort(key=lambda pair: pair[0], reverse=reverse)
        except (TypeError, ValueError) as exc:
            # Mixed types, or values that are not orderable at all (arrays:
            # numpy returns an array from `<`, which `sort` cannot act on).
            kinds = sorted({type(value).__name__ for value, _ in present})
            if len(kinds) > 1:
                hint = (
                    f"Sort on something comparable, or coerce them: "
                    f"sort_by(lambda r: float(r.parameters['{key}']))."
                )
            else:
                hint = (
                    f"Sort on a number derived from them: "
                    f"sort_by(lambda r: r.load_parameter('{key}').mean())."
                )
            raise TypeError(
                f"Cannot order runs by '{key}': its values are "
                f"{' and '.join(kinds)}, which cannot be compared. {hint}"
            ) from exc

        return RunCollection([run for _, run in present] + absent)

    def where(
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
    ) -> "RunCollection":
        """Filters the collection on value/predicate and presence criteria.

        Same criteria as `Project.query` (parameters, metadata, results,
        analyses, fields, tags, date, and `has_*` presence), but applied to the
        runs already in this collection. Cheap criteria are checked before any
        glob is read.

        Example:
            ```python
            runs.where(optimizer="adam", learning_rate=lambda v: v < 0.1)
            runs.where(metadata={"sillon.language": "python"})
            runs.where(tags="baseline", after="2026-06-01")
            runs.where(results={"final_loss": lambda v: v < 0.05})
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
            fields (dict, optional): Conditions on top-level columns.
            before (datetime | str, optional): Keep runs created before this date.
            after (datetime | str, optional): Keep runs created after this date.
            **param_conditions: Shorthand parameter value/predicate conditions.

        Returns:
            RunCollection: The matching runs.
        """
        merged_parameters = {**(parameters or {}), **param_conditions} or None
        merged_tags = (_as_list(has_tag) or []) + (_as_list(tags) or [])

        def matches(run: Run) -> bool:
            return match_run(
                run.storage_root,
                run._load_snapshot(),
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

        return self.filter(matches)

    def show(self) -> None:
        """Pretty-prints the collection as a summary table."""
        print_run_table(self._runs)

    def to_dataframe(self, metadata: bool = False, results: bool = False):
        """Builds a pandas DataFrame summarizing the collection.

        Each row is a run with its name, timestamp, status, runtime and one
        column per logged parameter.

        Args:
            metadata (bool): If True, metadata keys are added as columns.
                Defaults to False.
            results (bool): If True, results are loaded (glob reads included)
                and added as columns. Defaults to False.

        Returns:
            pandas.DataFrame: The summary table, one row per run.
        """
        try:
            import pandas as pd
        except ImportError as e:
            raise ImportError(
                "pandas is required for to_dataframe(): pip install pandas"
            ) from e

        rows = []
        for run in self._runs:
            # Load first: timestamp and status are plain attributes that stay
            # None until the snapshot is fetched. Runs from Project.runs() are
            # pre-filled, runs from Project.query() are not -- reading them
            # inside the dict literal gave query() results two all-null columns
            # and no error.
            parameters = run.parameters  # forces _load_snapshot()
            row = {
                "name": run.name,
                "timestamp": run.timestamp,
                "status": run.status,
                "runtime": run.runtime,
            }
            row.update(parameters)
            if metadata:
                row.update(run.metadata)
            if results:
                for result_name in run.results:
                    row[result_name] = run.load_result(result_name)
            rows.append(row)

        return pd.DataFrame(rows)
