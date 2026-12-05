"""Shared rich rendering theme for the sillon interfaces (CLI and sillonlab).

This module only paints data already fetched through the engine — no database
or storage access happens here. It is the single home of the sillon palette
and the reusable table/panel/run-card builders, so the CLI and the analysis
library look identical. It works both in a terminal and in a Jupyter notebook
(rich handles the frontend).

The palette mirrors the sillon website: wake-blue carries structure (headers,
borders), foam-cyan is the highlight/active signal, ember is the single warm
accent, and the abyss/hull tones fill backgrounds.

`silloncore.__init__` does not import this module, so the core logic stays
free of any rich dependency.
"""

from datetime import datetime
from pathlib import Path

from silloncommon import timestamps

from rich.box import SIMPLE, SIMPLE_HEAVY
from rich.columns import Columns
from rich.console import Console, Group
from rich.panel import Panel
from rich.rule import Rule
from rich.table import Table
from rich.text import Text

console = Console()

# --- palette (shared with the website) -------------------------------------
_COLORS = {
    "abyss": "#0A1828",
    "hull": "#0E2438",
    "hull_2": "#102b44",
    "wake": "#1B6CA8",
    "foam": "#3DD4D4",
    "ember": "#F2A65A",
    "ember_soft": "#F4B97E",
    "spray": "#C7D7E3",
    "slate": "#5A7A94",
}


def c(name: str) -> str:
    """Return a palette hex by name (keeps style strings readable)."""
    return _COLORS[name]


# --- reusable style strings -------------------------------------------------
S_HEADER = f"bold {c('abyss')} on {c('foam')}"   # table headers: foam fill
S_BORDER = c("wake")                              # box borders: wake blue
S_TITLE = f"bold {c('spray')}"
S_LABEL = f"bold {c('slate')}"                    # left-hand field labels
S_VALUE = c("spray")                              # field values
S_ACCENT = c("foam")                             # highlighted values
S_EMBER = c("ember")                             # warm accent (tags etc.)
S_DIM = c("slate")
S_PANEL_BG = f"on {c('hull')}"                    # interior fill for panels
S_ZEBRA = [f"on {c('hull')}", f"on {c('hull_2')}"]  # alternating row fills

_STATUS_STYLE = {
    "SUCCESS": f"bold #6FCF8E on {c('hull')}",
    "FAILED": f"bold #E06C75 on {c('hull')}",
    "FAILURE": f"bold #E06C75 on {c('hull')}",
    "KILLED": f"bold #E06C75 on {c('hull')}",
    "CRASHED": f"bold #E06C75 on {c('hull')}",
    "RUNNING": f"bold {c('ember')} on {c('hull')}",
}


# --- small formatters -------------------------------------------------------
def status_text(status) -> Text:
    """A status rendered as a colored pill."""
    status = str(status or "N/A")
    style = _STATUS_STYLE.get(status, f"{c('slate')} on {c('hull')}")
    return Text(f" {status} ", style=style)


def human_size(nbytes: int) -> str:
    """Human-readable byte size (e.g. 1.5 KB)."""
    size = float(nbytes)
    for unit in ("B", "KB", "MB", "GB"):
        if size < 1024 or unit == "GB":
            return f"{size:.1f} {unit}" if unit != "B" else f"{int(size)} B"
        size /= 1024
    return f"{int(nbytes)} B"


def short_id(uuid: str, length: int = 8) -> str:
    """First `length` characters of a uuid, for compact run identification."""
    return str(uuid)[:length] if uuid else ""


def format_value(value, max_len: int = 60) -> str:
    """Render a parameter/result value compactly for display.

    Heavy array params/results stored as a `__sillon_array_ref__` marker (and
    raw ndarrays / very long lists) render as `array <dtype> (<shape>)` rather
    than dumping the marker dict or the whole array. Everything else is the
    plain string, truncated to `max_len`.
    """
    def _trunc(text):
        return text if len(text) <= max_len else text[: max_len - 3] + "..."

    # Glob-stored array marker.
    if isinstance(value, dict) and value.get("__sillon_array_ref__"):
        return _array_repr(value.get("dtype"), value.get("shape"))

    # A numpy scalar or array (duck-typed to avoid importing numpy here).
    if type(value).__module__ == "numpy" and hasattr(value, "shape"):
        size = getattr(value, "size", None)
        if size is not None and size <= 1:          # scalar / 0-d / single element
            try:
                return _trunc(str(value.item()))
            except Exception:
                return _trunc(str(value))
        if size is not None and size <= 12:         # tiny array → show the values
            return _trunc(str(value))
        return _array_repr(getattr(value, "dtype", None), list(getattr(value, "shape", ())))

    # A long sequence.
    if isinstance(value, (list, tuple)) and len(value) > 12:
        return f"{type(value).__name__} ({len(value)} items)"

    return _trunc(str(value))


def _array_repr(dtype, shape) -> str:
    shape = tuple(shape or ())
    shape_str = "(" + ", ".join(str(d) for d in shape) + ("," if len(shape) == 1 else "") + ")"
    return f"array {dtype or '?'} {shape_str}"


def relative_time(date_str: str) -> str:
    """A compact 'time ago' for either stored timestamp form.

    Accepts the display `%Y-%m-%d-%H:%M:%S` and the offset-aware ISO-8601 of
    `started_at` — a bundle's `created` is the latter, and printing that raw
    was the one place a wall of digits showed up in the output.

    Falls back to the raw string if it cannot be parsed.
    """
    then = timestamps.to_aware(date_str, date_str if "T" in str(date_str) else None)
    if then is None:
        return str(date_str)

    seconds = (datetime.now().astimezone() - then).total_seconds()
    if seconds < 0:
        return "just now"
    for unit, size in (("d", 86400), ("h", 3600), ("m", 60)):
        if seconds >= size:
            return f"{int(seconds // size)}{unit} ago"
    return "just now"


# --- builders ---------------------------------------------------------------
# Panels and tables size themselves to their content, so on a wide terminal
# they stop where the data stops instead of stretching a handful of columns
# across the whole screen. This caps the one element that has no content of its
# own to measure.
MAX_RULE_WIDTH = 100


def themed_table(**kwargs) -> Table:
    """A pre-themed rich Table (foam header, wake border, zebra rows).

    The caller adds columns/rows. Any kwargs override the defaults.
    """
    options = dict(
        show_header=True,
        header_style=S_HEADER,
        box=SIMPLE_HEAVY,
        border_style=S_BORDER,
        row_styles=S_ZEBRA,
        expand=False,
    )
    options.update(kwargs)
    return Table(**options)


def _rule(markup: str) -> None:
    """A section rule, capped so it stays a separator rather than a stripe.

    Everything else here sizes itself to its content, so a rule drawn across a
    200-column terminal would be the one element shouting.
    """
    console.print(Rule(markup), width=min(console.width, MAX_RULE_WIDTH))


def themed_panel(content, title: str = None, **kwargs) -> Panel:
    """A pre-themed rich Panel (wake border, hull fill, left-aligned title)."""
    options = dict(border_style=S_BORDER, style=S_PANEL_BG, padding=(1, 2), expand=False)
    options.update(kwargs)
    title_markup = f"[bold {c('spray')}]{title}[/]" if title else None
    return Panel(content, title=title_markup, title_align="left", **options)


# --- run card (shared by CLI `show` and sillonlab Run.show) -----------------
def render_run_card(report: dict):
    """Builds the full run-detail panel from a `build_run_report` payload.

    Args:
        report (dict): The manifest from `silloncore.engine.build_run_report`.

    Returns:
        Panel: A rich renderable (params, results+sizes, figures w/ provenance,
            analyses, tags, notes, status, runtime).
    """
    table = themed_table(box=SIMPLE)
    table.add_column("Parameter", style=c("foam"))
    table.add_column("Value", style=S_VALUE)
    for key, value in report["parameters"].items():
        table.add_row(key, format_value(value))

    def _sized_line(name, info=None):
        suffix = f" ({human_size(info['bytes'])})" if info and info.get("bytes") is not None else ""
        return Text.assemble((f"  {name}", S_VALUE), (suffix, S_DIM))

    def _result_line(name, info):
        # Show the value for small/inline results; size for big arrays/artifacts.
        if "value" in info:
            return Text.assemble(
                (f"  {name}  ", S_VALUE), (format_value(info["value"]), S_ACCENT)
            )
        return _sized_line(name, info)

    lines = [
        Text.assemble(("Run id     ", S_LABEL), (short_id(report.get("uuid")), S_DIM)),
        Text.assemble(("Timestamp  ", S_LABEL), (str(report["date"]), S_DIM)),
        Text.assemble(("Status     ", S_LABEL), status_text(report["status"])),
        Text.assemble(("Runtime    ", S_LABEL), (str(report["runtime"] or "N/A"), S_DIM)),
        Text(""),
        table,
        Text(""),
        Text("Results", style=f"bold {c('foam')}"),
    ]

    result_items = {
        name: info
        for name, info in report["results"].items()
        if info.get("kind") in ("result", "artifact")
    }
    lines += [_result_line(n, i) for n, i in result_items.items()] or [Text("  none", style=S_DIM)]

    if report["figures"]:
        lines.append(Text("Figures", style=f"bold {c('wake')}"))
        for name, meta in report["figures"].items():
            used = meta.get("used") or []
            provenance = f"  ← built from: {', '.join(used)}" if used else ""
            caption = f"  \"{meta['caption']}\"" if meta.get("caption") else ""
            lines.append(
                Text.assemble(
                    (f"  {name}", S_VALUE),
                    (provenance, S_DIM),
                    (caption, f"italic {c('slate')}"),
                )
            )

    if report["analyses"]:
        lines.append(Text("Analyses", style=f"bold {c('foam')}"))
        for name, meta in report["analyses"].items():
            info = meta.get("meta") or {}
            line = _sized_line(name, {"bytes": meta.get("size")})
            used = info.get("used") or []
            if used:
                line.append(f"  ← computed from: {', '.join(used)}", style=S_DIM)
            if info.get("comment"):
                line.append(f"  ({info['comment']})", style=S_DIM)
            lines.append(line)

    if report.get("parents"):
        parent_names = ", ".join(p.get("name", "?") for p in report["parents"])
        lines.append(Text.assemble(("Inherits   ", S_LABEL), (parent_names, c("wake"))))

    if report["tags"]:
        tag_text = Text("Tags       ", style=S_LABEL)
        for i, tag in enumerate(report["tags"]):
            if i:
                tag_text.append("  ", style=S_DIM)
            tag_text.append(f" {tag} ", style=f"{c('abyss')} on {c('ember')}")
        lines.append(tag_text)

    for note in report["notes"]:
        lines.append(Text(f"• {note}", style=f"italic {c('slate')}"))

    return themed_panel(Group(*lines), title=report["name"])


def print_context(data: dict, project_name: str = "") -> None:
    """Prints an engine `get_project_context` payload (overview or specific)."""
    if data["mode"] == "overview":
        _print_overview(data["runs"], project_name)
    else:
        _print_specific(data["runs"])


def _print_overview(runs: list, project_name: str) -> None:
    table = themed_table(padding=(0, 2))
    table.add_column("ID", style=S_DIM)
    table.add_column("Run Name", style=f"bold {c('spray')}")
    table.add_column("When", style=S_DIM)
    table.add_column("Params", justify="center", style=c("wake"))
    table.add_column("Assets", justify="center", style=c("foam"))
    table.add_column("Status", justify="center")

    for run in runs:
        table.add_row(
            short_id(run.get("uuid", "")),
            str(run["name"]),
            relative_time(run["timestamp"]),
            str(run["param_count"]),
            str(run["asset_count"]),
            status_text(run["status"]),
        )

    subtitle = Text(
        f"{len(runs)} run{'s' if len(runs) != 1 else ''} logged in the project",
        style=f"italic {c('ember')}",
    )
    console.print(
        themed_panel(Group(subtitle, Text(""), table), title=project_name or "Project")
    )


def _print_specific(runs: list) -> None:
    cards = []
    for run in runs:
        content = Group(
            Text.assemble(("Run Name  ", S_LABEL), (str(run["name"]), c("foam"))),
            Text.assemble(("Run id    ", S_LABEL), (short_id(run.get("uuid", "")), S_DIM)),
            Text.assemble(("Time      ", S_LABEL), (str(run["timestamp"]), S_DIM)),
            Text.assemble(
                ("Params    ", S_LABEL),
                (str(run["param_count"]), S_VALUE),
                ("   Assets  ", S_LABEL),
                (str(run["asset_count"]), c("foam")),
            ),
            Text.assemble(("Runtime   ", S_LABEL), (str(run.get("runtime", "N/A")), S_VALUE)),
            Text.assemble(("Language  ", S_LABEL), (str(run.get("language", "N/A")), S_VALUE)),
            Text.assemble(("Status    ", S_LABEL), status_text(run.get("status"))),
        )
        cards.append(themed_panel(content, title=run["name"]))
    console.print(Columns(cards, equal=True, expand=False))


def render_to_html(renderable, width: int = 100) -> str:
    """Render a rich renderable to standalone HTML (for Jupyter `_repr_html_`).

    Records into an off-screen console so nothing is also printed to stdout.
    """
    import io

    rec = Console(record=True, width=width, file=io.StringIO())
    rec.print(renderable)
    return rec.export_html(inline_styles=True)


__all__ = [
    "console",
    "c",
    "status_text",
    "human_size",
    "short_id",
    "format_value",
    "relative_time",
    "themed_table",
    "themed_panel",
    "render_run_card",
    "render_to_html",
    "print_context",
    "print_projects",
    "print_code_versions",
    "print_code_version_files",
    "print_code_version_runs",
    "print_code_version_diff",
    "print_diff",
    "print_source_diff",
    "print_diff_across",
    "print_similar_runs",
    "print_landing",
    "print_landing_outside_project",
    "print_export_result",
    "print_import_plan",
    "print_import_result",
    "print_scan_result",
    "print_init_result",
    "print_check_result",
    "Columns",
    "Group",
    "Text",
]


def print_projects(records: list) -> None:
    """Prints a `silloncore.projects.get_projects` payload.

    Projects whose directory is gone are shown dimmed rather than hidden, so an
    unmounted drive looks different from a project you never had.
    """
    table = themed_table(padding=(0, 2))
    table.add_column("Project", style=f"bold {c('spray')}")
    table.add_column("Runs", justify="center", style=c("wake"))
    table.add_column("Last activity", style=S_DIM)
    # The location is the answer to the question this command exists to ask, so
    # it wraps rather than being ellipsized away on a narrow terminal.
    table.add_column("Location", style=S_DIM, overflow="fold", ratio=1)

    missing = 0
    for record in records:
        if record["exists"]:
            name = Text(record["project_name"] or "(unnamed)")
            runs = "?" if record["run_count"] is None else str(record["run_count"])
            when = relative_time(record["last_activity"]) if record["last_activity"] else "—"
            location = Text(record["project_path"])
        else:
            missing += 1
            name = Text(record["project_name"] or "(unnamed)", style=S_DIM)
            runs = "—"
            when = "missing"
            location = Text(record["project_path"], style=S_DIM)
        table.add_row(name, runs, when, location)

    summary = f"{len(records)} projects registered on this machine"
    if missing:
        summary += f" — {missing} no longer on disk (sillon projects --prune)"
    subtitle = Text(summary, style=f"italic {c('ember')}")
    console.print(themed_panel(Group(subtitle, Text(""), table), title="Projects"))


def print_code_versions(groups: list) -> None:
    """Prints a `silloncore.engine.get_code_versions` payload."""
    table = themed_table(padding=(0, 2))
    table.add_column("Version", style=f"bold {c('spray')}")
    table.add_column("Runs", justify="center", style=c("wake"))
    table.add_column("First seen", style=S_DIM)
    table.add_column("Last seen", style=S_DIM)
    table.add_column("Constants", justify="center", style=S_DIM)
    table.add_column("Covers", style=S_DIM)

    unversioned = 0
    for group in groups:
        version = group["logic_version"]
        if not version:
            unversioned = group["run_count"]
            continue
        variants = group["constant_variants"]
        table.add_row(
            Text(short_id(version)),
            str(group["run_count"]),
            relative_time(group["first_seen"]) if group["first_seen"] else "—",
            relative_time(group["last_seen"]) if group["last_seen"] else "—",
            str(variants) if variants > 1 else "—",
            "entry script only" if group.get("partial") else "all code",
        )

    versioned = len([g for g in groups if g["logic_version"]])
    summary = f"{versioned} code version{'s' if versioned != 1 else ''} across this project"
    if unversioned:
        summary += f" — {unversioned} run(s) logged before code versioning"
    subtitle = Text(summary, style=f"italic {c('ember')}")
    console.print(themed_panel(Group(subtitle, Text(""), table), title="Code versions"))


def print_code_version_files(detail: dict) -> None:
    """Prints the per-file breakdown of one code version."""
    table = themed_table(padding=(0, 2))
    table.add_column("File", style=f"bold {c('spray')}", overflow="fold", ratio=1)
    table.add_column("Logic", style=S_DIM)
    table.add_column("Exact", style=S_DIM)

    for name, hashes in sorted(detail["files"].items()):
        table.add_row(
            Text(name),
            short_id(hashes.get("logic_hash", "")),
            short_id(hashes.get("source_hash", "")),
        )

    subtitle = Text(
        f"{detail['run_count']} run(s) used this version", style=f"italic {c('ember')}"
    )
    console.print(
        themed_panel(
            Group(subtitle, Text(""), table),
            title=f"version · {short_id(detail['logic_version'])}",
        )
    )


def print_code_version_runs(detail: dict) -> None:
    """Prints a `silloncore.engine.get_code_version_runs` payload."""
    table = themed_table(padding=(0, 2))
    table.add_column("Run", style=f"bold {c('spray')}", overflow="fold", ratio=1)
    table.add_column("Status")
    table.add_column("Date", style=S_DIM)
    table.add_column("Tags", style=c("wake"))
    for run in detail["runs"]:
        table.add_row(
            Text(run["name"]),
            status_text(run["status"]),
            relative_time(run["date"]) if run["date"] else "—",
            ", ".join(str(t) for t in run["tags"]) or "—",
        )
    count = len(detail["runs"])
    summary = f"{count} run{'s' if count != 1 else ''} used this version"
    if detail.get("partial"):
        summary += " — entry script only"
    subtitle = Text(summary, style=f"italic {c('ember')}")
    console.print(
        themed_panel(
            Group(subtitle, Text(""), table),
            title=f"version · {short_id(detail['logic_version'])}",
        )
    )


_CODE_STATUS = {
    "added": ("added", "#6FCF8E"),
    "removed": ("removed", "#E06C75"),
    "changed": ("logic changed", "#E06C75"),
    "constants": ("constants only", None),
    "cosmetic": ("comments or formatting", None),
}


def print_code_version_diff(result: dict) -> None:
    """Prints a `silloncore.engine.diff_code_versions` payload: which files
    moved, then the unified source diff."""
    old, new = (short_id(v) for v in result["versions"])
    moved = {n: f for n, f in result["files"].items() if f["status"] != "same"}
    title = f"{old} → {new}"
    if not moved:
        console.print(themed_panel(
            Text("The two versions have the same source.", style=S_DIM), title=title))
        return

    table = themed_table(padding=(0, 2))
    table.add_column("File", style=f"bold {c('spray')}", overflow="fold", ratio=1)
    table.add_column("Change")
    table.add_column("", style=S_DIM)
    for name, info in moved.items():
        label, colour = _CODE_STATUS.get(info["status"], (info["status"], None))
        note = "source not recorded" if info["missing"] else ""
        table.add_row(Text(name), Text(label, style=colour or c("ember")), note)
    same = len(result["files"]) - len(moved)
    subtitle = Text(f"{same} file(s) unchanged", style=f"italic {c('slate')}")
    if any(result.get("partial") or ()):
        subtitle.append(" — a version recovered by --backfill covers its entry script only")
    console.print(themed_panel(Group(table, Text(""), subtitle), title=title))
    print_source_diff(result["source_diff"])


def _fmt_delta(pct):
    if pct is None:
        return ""
    sign = "+" if pct > 0 else ""
    return f"({sign}{pct:.2f}%)" if abs(pct) < 1000 else f"({sign}{pct:.0f}%)"


def _describe_value(summary: dict) -> str:
    """One-line description of a compared value."""
    if not summary:
        return "—"
    if summary.get("kind") == "scalar":
        return format_value(summary.get("value"))
    if summary.get("kind") == "array":
        shape = summary.get("shape")
        return f"{summary.get('dtype')} {tuple(shape) if shape else ''}"
    if summary.get("kind") in ("sequence", "mapping"):
        return f"{summary['kind']} ({summary.get('length')})"
    return "—"


def print_diff(result: dict) -> None:
    """Prints a `silloncore.engine.diff` payload."""
    a, b = result["runs"]
    _rule(f"[bold {c('foam')}]{a['name']}  →  {b['name']}[/]")

    # --- parameters -------------------------------------------------------
    params = result["parameters"]
    if params["changed"] or params["added"] or params["removed"]:
        table = themed_table(padding=(0, 2))
        table.add_column("Parameter", style=f"bold {c('spray')}")
        table.add_column("From", style=S_DIM)
        table.add_column("To", style=c("foam"))
        table.add_column("Δ", style=c("ember"))

        for key, change in result["parameters"]["changed"].items():
            table.add_row(
                key,
                format_value(change["old"]),
                format_value(change["new"]),
                _fmt_delta(change["delta_pct"]),
            )
        for key in params["added"]:
            table.add_row(key, "—", "[#6FCF8E]added[/]", "")
        for key in params["removed"]:
            table.add_row(key, "[#E06C75]removed[/]", "—", "")

        subtitle = Text(
            f"{params['unchanged']} unchanged", style=f"italic {c('slate')}"
        )
        console.print(themed_panel(Group(table, Text(""), subtitle), title="Parameters"))
    else:
        console.print(f"[{c('slate')}]Parameters are identical.[/]")

    # --- code -------------------------------------------------------------
    code = result["code"]
    if not code["known"]:
        console.print(f"[{c('slate')}]Code version was not recorded for these runs.[/]")
    elif code["same_logic"] and not code["constants_differ"]:
        cosmetic = any(f["status"] == "cosmetic" for f in code["files"].values())
        note = " (comments or formatting only)" if cosmetic else ""
        console.print(
            f"\n[bold {c('ember')}]Code[/]  same logic "
            f"[{c('slate')}]{short_id(code['logic_version'][0] or '')}{note}[/]"
        )
    elif code["same_logic"]:
        differing = [n for n, f in code["files"].items() if f["status"] == "constants"]
        console.print(
            f"\n[bold {c('ember')}]Code[/]  same logic "
            f"[{c('slate')}]{short_id(code['logic_version'][0] or '')}[/] — "
            f"constants differ in {', '.join(differing)}"
        )
    else:
        moved = [n for n, f in code["files"].items() if f["status"] in ("changed", "added", "removed")]
        console.print(
            f"\n[bold #E06C75]Code[/]  logic changed — {', '.join(moved) or 'unknown files'}"
        )

    # --- results ----------------------------------------------------------
    results = result["results"]
    interesting = {n: r for n, r in results.items() if r["status"] != "same"}
    if interesting:
        table = themed_table(padding=(0, 2))
        table.add_column("Result", style=f"bold {c('spray')}")
        table.add_column("From", style=S_DIM)
        table.add_column("To", style=c("foam"))
        table.add_column("", style=c("ember"))

        for name, info in interesting.items():
            if info["status"] == "added":
                table.add_row(name, "—", "[#6FCF8E]added[/]", "")
            elif info["status"] == "removed":
                table.add_row(name, "[#E06C75]removed[/]", "—", "")
            elif info["status"] == "unknown":
                table.add_row(
                    name,
                    _describe_value(info["old"]),
                    _describe_value(info["new"]),
                    "too large to compare",
                )
            else:
                note = _fmt_delta(info["delta_pct"]) or {
                    "shape": "shape changed",
                    "dtype": "dtype changed",
                    "contents": "contents differ",
                }.get(info["reason"], "")
                table.add_row(
                    name,
                    _describe_value(info["old"]),
                    _describe_value(info["new"]),
                    note,
                )

        same = len(results) - len(interesting)
        subtitle = Text(f"{same} unchanged", style=f"italic {c('slate')}")
        console.print(themed_panel(Group(table, Text(""), subtitle), title="Results"))
    elif results:
        console.print(f"[{c('slate')}]Results are identical.[/]")

    # --- context ----------------------------------------------------------
    context = result["context"]
    if context["status"] or context["runtime"]:
        lines = []
        if context["status"]:
            lines.append(f"  status   {context['status'][0]} → {context['status'][1]}")
        if context["runtime"]:
            lines.append(f"  runtime  {context['runtime'][0]} → {context['runtime'][1]}")
        console.print(f"\n[bold {c('ember')}]Context[/]\n" + "\n".join(lines))


def print_source_diff(source_diff: str) -> None:
    """Prints the unified source diff of a `diff` payload."""
    from rich.syntax import Syntax

    if not source_diff.strip():
        console.print(f"[{c('slate')}]No source differences to show.[/]")
        return
    _rule(f"[bold {c('wake')}]Source[/]")
    console.print(Syntax(source_diff, "diff", theme="monokai", line_numbers=False))


def print_diff_across(result: dict) -> None:
    """Prints a `silloncore.engine.diff_across_runs` payload."""
    if not result["run_count"]:
        console.print(f"[{c('slate')}]No runs matched.[/]")
        return

    lines = []
    if result["varying"]:
        for key, values in result["varying"].items():
            shown = ", ".join(format_value(v) for v in values[:6])
            if len(values) > 6:
                shown += f", … ({len(values)} values)"
            lines.append(Text.assemble(("  varying   ", S_LABEL), (f"{key}: ", c("foam")), (shown, S_DIM)))
    else:
        lines.append(Text("  every parameter is identical across these runs", style=S_DIM))

    if result["constant"]:
        held = ", ".join(sorted(result["constant"]))
        lines.append(Text.assemble(("  constant  ", S_LABEL), (held, S_DIM)))

    versions = result["logic_versions"]
    if len(versions) == 1:
        lines.append(Text.assemble(("  code      ", S_LABEL), (f"one version ({short_id(versions[0])})", S_DIM)))
    elif len(versions) > 1:
        lines.append(
            Text.assemble(
                ("  code      ", S_LABEL),
                (f"{len(versions)} versions — these runs are not all comparable", "bold #E06C75"),
            )
        )

    subtitle = Text(f"{result['run_count']} runs", style=f"italic {c('ember')}")
    console.print(themed_panel(Group(subtitle, Text(""), *lines), title="Across runs"))


def print_similar_runs(result: dict) -> None:
    """Prints a `silloncore.engine.find_similar_runs` payload."""
    matches = result["matches"]
    if not matches:
        console.print(f"[{c('slate')}]No other runs to compare against.[/]")
        return

    table = themed_table(padding=(0, 2))
    table.add_column("Match", justify="right", style=c("wake"))
    table.add_column("Run", style=f"bold {c('spray')}")
    table.add_column("Differences", style=S_DIM, overflow="fold", ratio=1)
    table.add_column("Code", justify="center", style=S_DIM)

    for match in matches:
        if match["changes"]:
            changes = ", ".join(
                f"{key} {format_value(old)}→{format_value(new)}"
                for key, (old, new) in list(match["changes"].items())[:4]
            )
            if len(match["changes"]) > 4:
                changes += f", … (+{len(match['changes']) - 4})"
        elif match["only_in_other"] or match["missing_here"]:
            # No *shared* key differs, but the two runs are not describing the
            # same thing -- saying "identical parameters" here would be a lie.
            changes = "different parameter set"
        else:
            changes = "identical parameters"

        extra = []
        if match["only_in_other"]:
            extra.append(f"+{len(match['only_in_other'])} extra")
        if match["missing_here"]:
            extra.append(f"−{len(match['missing_here'])} missing")
        if extra:
            changes += f"  [{', '.join(extra)}]"

        table.add_row(
            f"{match['score'] * 100:.0f}%",
            match["name"],
            changes,
            "same" if match["same_code"] else "—",
        )

    subtitle = Text(
        f"most like {result['run']}", style=f"italic {c('ember')}"
    )
    console.print(themed_panel(Group(subtitle, Text(""), table), title="Similar runs"))


# --- the landing view -------------------------------------------------------

_LOGO = r"""   ___ _ _ _
  / __(_) | | ___  _ __
  \__ \ | | |/ _ \| '_ \
  |___/_|_|_|\___/|_| |_|"""


def _logo_block(version: str):
    """The wordmark, the tagline and the version, in the site's palette."""
    logo = Text(_LOGO, style=f"bold {c('foam')}")
    tail = Text.assemble(
        ("\n  ~~~  ", c("wake")),
        ("the wake your runs leave", f"italic {c('slate')}"),
        ("        v", S_DIM),
        (version, f"bold {c('ember')}"),
    )
    return Group(logo, tail)


def print_landing(summary: dict, version: str) -> None:
    """The view for a bare `sillon` inside a project."""
    name = summary["name"] or Path(summary["path"]).name
    header = Text.assemble(
        (name, f"bold {c('foam')}"),
        ("   ", ""),
        (summary["path"], S_DIM),
    )

    counts = summary["status_counts"]
    ok = counts.get("SUCCESS", 0)
    bad = counts.get("CRASHED", 0) + counts.get("FAILED", 0) + counts.get("KILLED", 0)
    running = counts.get("RUNNING", 0)

    health = Text()
    health.append(f"{ok} ok", style=c("foam") if ok else S_DIM)
    if bad:
        health.append(f" · {bad} crashed", style="bold #E06C75")
    if running:
        health.append(f" · {running} running", style=c("ember"))

    table = themed_table(padding=(0, 2), show_header=False, box=None)
    table.add_column("", style=S_LABEL)
    table.add_column("", style=f"bold {c('spray')}")
    table.add_column("", style=S_DIM)

    when = relative_time(summary["last_activity"]) if summary["last_activity"] else "never"
    table.add_row("Runs", str(summary["run_count"]), f"last {when}")
    table.add_row("", "", health)

    if summary["versions"]:
        current = short_id(summary["current_version"] or "")
        note = f"current {current}"
        if summary["partial_versions"]:
            note += "  (some recovered from the entry script only)"
        table.add_row(
            "Code",
            f"{summary['versions']} version{'s' if summary['versions'] != 1 else ''}",
            note,
        )
    else:
        table.add_row("Code", "not versioned", "sillon versions --backfill")

    table.add_row(
        "Storage",
        human_size(summary["bytes"]),
        "daemon running" if summary["daemon_running"] else "daemon idle",
    )

    console.print(
        themed_panel(
            Group(_logo_block(version), Text(""), header, Text(""), table),
            title=None,
        )
    )


def print_landing_outside_project(version: str) -> None:
    """The view for a bare `sillon` run anywhere else.

    Still a front door: it says what sillon is and how to find your projects,
    rather than an error and a non-zero exit.
    """
    body = Text.assemble(
        ("You are not inside a sillon project.\n\n", c("spray")),
        ("  sillon projects", f"bold {c('foam')}"),
        ("     every project on this machine, and where it is\n", S_DIM),
        ("  sillon --help", f"bold {c('foam')}"),
        ("       everything else", S_DIM),
    )
    console.print(
        themed_panel(Group(_logo_block(version), Text(""), body), title=None)
    )


# --- transfer (export / import) ---------------------------------------------
def print_export_result(result: dict) -> None:
    """Prints a `silloncore.engine.export_bundle` payload."""
    path = result["path"]
    lines = [
        Text.assemble(("  file     ", S_LABEL), (str(path), f"bold {c('foam')}")),
        Text.assemble(
            ("  holds    ", S_LABEL),
            (f"{len(result['runs'])} run{'s' if len(result['runs']) != 1 else ''}", S_VALUE),
            ("   ", ""),
            (human_size(result["bytes"]), S_DIM),
        ),
    ]
    if not result["with_data"]:
        lines.append(
            Text.assemble(
                ("  note     ", S_LABEL),
                ("index only — these runs import as stubs", f"italic {c('ember')}"),
            )
        )
    for missing in result.get("skipped_data") or []:
        lines.append(
            Text.assemble(
                ("  missing  ", S_LABEL),
                (f"{short_id(missing['uuid'])} has no {missing['group']} on disk", "bold #E06C75"),
            )
        )
    console.print(themed_panel(Group(*lines), title="Exported"))


def _source_line(source: dict) -> Text:
    """Where a bundle came from, in one line."""
    return Text.assemble(
        ("  from     ", S_LABEL),
        (source.get("project_name") or "?", f"bold {c('foam')}"),
        ("  on  ", S_DIM),
        (source.get("hostname") or "?", S_VALUE),
        ("   ", ""),
        (relative_time(source.get("created") or "") if source.get("created") else "", S_DIM),
    )


def print_import_plan(result: dict) -> None:
    """Prints what an import would do — the `--dry-run` and `--inspect` view."""
    source = result["source"]
    lines = [_source_line(source)]
    lines.append(
        Text.assemble(
            ("  wrote by ", S_LABEL),
            (f"sillon {source.get('sillon_version') or '?'}", S_DIM),
            ("   ", ""),
            ("with data" if source.get("has_data") else "index only",
             S_DIM if source.get("has_data") else f"italic {c('ember')}"),
        )
    )

    if result.get("inspect_only"):
        lines.append(
            Text.assemble(
                ("  holds    ", S_LABEL),
                (f"{source.get('run_count', 0)} runs", S_VALUE),
            )
        )
        console.print(themed_panel(Group(*lines), title="Bundle"))
        return

    lines.append(Text(""))
    new, here = result["new"], result["already_here"]
    lines.append(
        Text.assemble(
            ("  new      ", S_LABEL),
            (str(len(new)), f"bold {c('spray')}" if new else S_DIM),
            ("   already here  ", S_DIM),
            (str(len(here)), S_VALUE),
        )
    )

    if new:
        table = themed_table(padding=(0, 2), box=SIMPLE)
        table.add_column("Run", style=f"bold {c('spray')}")
        table.add_column("", style=S_DIM)
        for entry in new[:20]:
            renamed = entry["name"] != entry["original_name"]
            table.add_row(
                entry["name"],
                f"was {entry['original_name']} — the name is taken here" if renamed else "",
            )
        lines.extend([Text(""), table])
        if len(new) > 20:
            lines.append(Text(f"  … and {len(new) - 20} more", style=S_DIM))

    if result.get("stubs"):
        lines.append(
            Text.assemble(
                ("\n  stubs    ", S_LABEL),
                (f"{len(result['stubs'])} run(s) arrive without their data",
                 f"italic {c('ember')}"),
            )
        )
    for edge in (result.get("parents_missing") or [])[:5]:
        lines.append(
            Text.assemble(
                ("  lineage  ", S_LABEL),
                (f"{edge['run']}'s parent ", S_DIM),
                (edge["parent_name"] or short_id(edge["parent_uuid"]), S_VALUE),
                (" is in neither project", S_DIM),
            )
        )

    console.print(themed_panel(Group(*lines), title="Would import"))


def print_import_result(result: dict) -> None:
    """Prints a completed `silloncore.engine.import_from` payload."""
    lines = [_source_line(result["source"]), Text("")]

    imported = result["imported"]
    lines.append(
        Text.assemble(
            ("  added    ", S_LABEL),
            (f"{imported} run{'s' if imported != 1 else ''}",
             f"bold {c('foam')}" if imported else S_DIM),
        )
    )
    if result["already_here"]:
        lines.append(
            Text.assemble(
                ("  skipped  ", S_LABEL),
                (f"{len(result['already_here'])} already here", S_DIM),
            )
        )
    if result["files_copied"]:
        lines.append(
            Text.assemble(
                ("  data     ", S_LABEL),
                (f"{result['files_copied']} files", S_VALUE),
                (f"   {result['sources_copied']} new source blob(s)", S_DIM),
            )
        )

    for entry in result["renamed"]:
        lines.append(
            Text.assemble(
                ("  renamed  ", S_LABEL),
                (entry["from"], S_DIM),
                (" → ", S_DIM),
                (entry["to"], f"bold {c('spray')}"),
            )
        )
    if result.get("stubs"):
        lines.append(
            Text.assemble(
                ("  stubs    ", S_LABEL),
                (f"{len(result['stubs'])} run(s) have no data — `sillon check` lists them",
                 f"italic {c('ember')}"),
            )
        )
    for edge in (result.get("parents_missing") or [])[:5]:
        lines.append(
            Text.assemble(
                ("  lineage  ", S_LABEL),
                (f"{edge['run']}'s parent ", S_DIM),
                (edge["parent_name"] or short_id(edge["parent_uuid"]), S_VALUE),
                (" was not imported — the edge is kept", S_DIM),
            )
        )

    console.print(themed_panel(Group(*lines), title="Imported"))


def print_scan_result(result: dict) -> None:
    """Prints a `silloncore.engine.scan_and_import` payload.

    One row per project found, because the useful question after scanning a
    tree is which of these actually had anything in it.
    """
    table = themed_table(padding=(0, 2))
    table.add_column("Project", style=f"bold {c('spray')}")
    table.add_column("New", justify="right", style=c("foam"))
    table.add_column("Already here", justify="right", style=S_DIM)
    table.add_column("Location", style=S_DIM, overflow="fold", ratio=1)

    failed = []
    for entry in result["sources"]:
        if entry.get("error"):
            failed.append(entry)
            continue
        source = entry["source"]
        count = len(entry["new"]) if result["dry_run"] else entry.get("imported", 0)
        table.add_row(
            source.get("project_name") or Path(entry["path"]).name,
            str(count) if count else "—",
            str(len(entry.get("already_here") or [])),
            entry["path"],
        )

    verb = "would add" if result["dry_run"] else "added"
    subtitle = Text(
        f"{len(result['sources']) - len(failed)} project(s) under {result['root']} — "
        f"{verb} {result['imported']} run(s)",
        style=f"italic {c('ember')}",
    )
    body = [subtitle, Text(""), table]

    renamed = [
        entry
        for source in result["sources"]
        for entry in (source.get("renamed") or [])
    ]
    if renamed:
        body.append(
            Text.assemble(
                ("\n  renamed  ", S_LABEL),
                (f"{len(renamed)} name(s) were already taken here", S_DIM),
            )
        )
    for entry in failed:
        body.append(
            Text.assemble(
                ("\n  skipped  ", S_LABEL),
                (entry["error"], "bold #E06C75"),
            )
        )

    console.print(
        themed_panel(Group(*body), title="Scanned" if not result["dry_run"] else "Would scan")
    )


def print_init_result(result: dict) -> None:
    """Prints a `silloncore.projects.create_project` payload."""
    created = result["created"]
    lines = [
        Text.assemble(
            ("  project  ", S_LABEL),
            (result["project_name"] or "(unnamed)", f"bold {c('foam')}"),
        ),
        Text.assemble(("  path     ", S_LABEL), (str(result["path"]), S_DIM)),
        Text.assemble(("  storage  ", S_LABEL), (str(result["storage_root"]), S_DIM)),
    ]
    if not result["project_name"]:
        lines.append(
            Text.assemble(
                ("  note     ", S_LABEL),
                ("no name yet — the first run that passes project_name sets it",
                 f"italic {c('slate')}"),
            )
        )
    if not created:
        lines.append(
            Text.assemble(
                ("  note     ", S_LABEL),
                ("already a project; nothing was changed", f"italic {c('ember')}"),
            )
        )
    console.print(
        themed_panel(
            Group(*lines), title="Initialised" if created else "Already a project"
        )
    )


# A severity's colour and label. `broken` is already failing, `stale` will
# mislead, `tidy` is only wasted space.
_SEVERITY_STYLE = {
    "broken": ("bold #E06C75", "broken"),
    "stale": ("bold #E5C07B", "stale"),
    "tidy": ("", "tidy"),
}


def print_check_result(result: dict) -> None:
    """Prints a `silloncore.check.check_project` or `repair_project` payload."""
    repaired = result.get("repaired")
    findings = result.get("remaining") if repaired is not None else result["findings"]

    if not findings and not repaired:
        console.print(
            themed_panel(
                Group(
                    Text.assemble(
                        ("  ✔  ", f"bold {c('foam')}"),
                        (f"{result['run_count']} run(s), nothing out of place", S_VALUE),
                    ),
                    Text.assemble(("     ", ""), (result["project"], S_DIM)),
                ),
                title="Checked",
            )
        )
        return

    body = []
    if repaired:
        body.append(
            Text.assemble(
                ("  repaired ", S_LABEL),
                (f"{len(repaired)} finding(s)", f"bold {c('foam')}"),
                (f"   {human_size(result['freed_bytes'])} freed", S_DIM)
                if result.get("freed_bytes")
                else ("", ""),
            )
        )
        body.append(Text(""))

    if findings:
        table = themed_table(padding=(0, 2))
        table.add_column("", justify="left", style=S_DIM)
        table.add_column("What", style=S_VALUE, overflow="fold", ratio=1)
        for finding in findings:
            style, label = _SEVERITY_STYLE.get(finding["severity"], ("", "?"))
            table.add_row(Text(label, style=style), finding["message"])
        body.extend([table, Text("")])

        actionable = [f for f in findings if f["repairable"]]
        if actionable:
            body.append(
                Text.assemble(
                    ("  ", ""),
                    (f"{len(actionable)} of these can be fixed with ", S_DIM),
                    ("sillon check --repair", f"bold {c('foam')}"),
                )
            )
        else:
            body.append(
                Text(
                    "  nothing here can be fixed automatically — each needs a decision",
                    style=S_DIM,
                )
            )
    else:
        body.append(Text("  nothing left to report", style=S_DIM))

    console.print(
        themed_panel(Group(*body), title="Repaired" if repaired else "Checked")
    )
