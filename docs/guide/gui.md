# The desktop browser

`sillon gui` opens a window on the project you are standing in: every run in a
list you can sort and query, and the selected run's parameters, results,
source, data and figures beside it. It is for looking around, comparing runs
and tidying up. Logging stays in your code, analysis in sillonlab.

```bash
cd ~/projects/lattice
sillon gui
```

The command returns at once. The window is a process of its own, so you can
keep using the terminal, or close it: the window stays open.

## Install

The GUI is an optional extra, so a cluster node that only logs runs does not
pull in Qt:

```bash
pip install "sillon[gui]"
```

It brings PySide6 (Qt), silx (the data viewer), matplotlib, qtawesome,
PyOpenGL and pygments. A plain `pip install sillon` has none of the GUI, even
if your environment has Qt or silx for other reasons: `sillon gui` then lists
what is missing and how to install it, rather than opening a window that dies.
With uv, `uv pip install "sillon[gui]"` or `uv add "sillon[gui]"`.

## Opening a project

```bash
sillon gui                      # the project containing the current directory
sillon gui ~/projects/lattice   # or any path inside a project
sillon-gui                      # the same window, attached to the terminal
```

Like every `sillon` command, `sillon gui` finds the project by walking up from
the directory you give it, so `analysis/` or `scripts/` work as well as the
project root.

### Several projects

Each window shows one project. To look at another, open another window:

```bash
sillon projects                         # where your projects are
sillon gui ~/projects/lattice
sillon gui ~/projects/sweep             # a second window, beside the first
```

Windows are independent: close one and the others stay. They share one saved
layout, the last window closed's, which the next window opens with.

`sillon-gui` is the same program without the detaching: it keeps the terminal
and prints its log there. Use it when something goes wrong. The detached
window writes its log to a file instead, which `sillon gui` names when it
starts:

| Platform | Log |
|---|---|
| macOS | `~/Library/Logs/sillon/gui.log` |
| Linux | `~/.local/state/sillon/gui.log` (or under `$XDG_STATE_HOME`) |
| Windows | `%LOCALAPPDATA%\sillon\gui.log` |

The status bar always shows which project, which database and which
`project_id` the window has open. Hover over them for the full paths. If the
database is outside the project, it is shown in full, because that is the case
worth noticing.

## The run list

The left pane lists every run, newest first, with its status, date, runtime
and how many parameters and assets it logged. Click a column header to sort by
it. Select several runs with ⇧ or ⌘ (Ctrl on Linux and Windows).

The box above the list both filters and queries:

- **Plain words** filter as you type, on the text of any column: `crashed`,
  `eighp`, `2026-10`.
- **Query terms** go to the same engine as `sillon query` and `project.query()`.
  Terms combine with AND, and the line under the box says how many runs match.

| Term | Means |
|---|---|
| `lr=0.1`, `lr>0.05`, `optimizer!=adam` | a parameter condition (`=`, `!=`, `<`, `<=`, `>`, `>=`) |
| `optimizer~ad` | the parameter contains `ad`, ignoring case |
| `param.lr<1`, `meta.sillon.language=python` | a named section: `param.`, `meta.`, `result.`, `analysis.` |
| `result.score<0.3` | a result, read from the run's data |
| `tag:baseline`, `status:success`, `author:ana`, `host:gpu1`, `name:sweep_3` | run fields |
| `after:2026-09-01`, `before:2026-10-01` | dates |
| `has:eigvec`, `has:param.lr`, `has:artifact.plot` | the run logged it |

Values are read as Python literals where they can be (`0.1`, `True`, `'a b'`),
as on the command line. Quote a value that has spaces: `note~"two words"`. The
box completes names from the project as you type, and the **?** at its right
end shows this table. Press Esc to clear the box, and Esc again to go back to
the list.

## A run's tabs

Select one run to fill the tabs on the right.

- **Params** and **Results**: names and values. Small arrays are shown whole.
  Bigger ones are described by shape and type and left to the Data tab.
- **Source**: the code the run recorded, highlighted, with every file it
  imported from your project listed beside it.
- **Data**: the run's HDF5 data in silx's tree and viewer: curves, images,
  tables. A frame bigger than 32 MB is shown as a preview of its first corner,
  and a note above the viewer says which part is shown. The GUI never reads
  more than 100 MB of any one array.
- **Figures**: the figures the run logged, with their captions and the
  parameters and results they were built from. Click one of those names to
  jump to it. PNG, JPEG and SVG are drawn here. PDF and anything else opens in
  your default application.
- **Output**: what the window has done (diffs, exports, renames, deletions)
  and anything that went wrong.

**Lineage** is not built yet. Until it is, use [`sillon lineage`](provenance.md).

## Acting on runs

The toolbar, the **Run** menu and a right-click on the run list offer the same
commands. Each one is the function behind the CLI command it names, not a copy
of it.

| Command | Does | Same as |
|---|---|---|
| **Diff** | compares two selected runs, the older one as the baseline; when the code differs, the changed lines are shown under the table, and selecting a file in the Code section jumps to its change | `sillon diff --source` |
| **Export…** | bundles the selected runs into a folder you pick | `sillon export` |
| **Rename…** | renames the selected run; a name already taken is refused | `sillon rename` |
| **Delete…** | permanently deletes the selected runs and their data | `sillon delete` |
| **Refresh** | reads the run list again | |

**Delete** asks first, lists the runs, and has Cancel as the default button.
What it removes cannot be brought back. Rename and Delete name runs by uuid,
so two runs with the same name are never confused.

## Read-only by default

Browsing goes through a read-only connection: SQLite itself refuses to write
through it, and opening a project never migrates or re-registers it. Rename
and Delete are the only commands that change a project, and they do it the way
`sillon rename` and `sillon delete` do.

The window reads data files without locking them. A run that is still logging
can keep writing while you look at it.

## Shortcuts

On Linux and Windows, read Ctrl for ⌘.

| Keys | Does |
|---|---|
| ⌘F | jump to the query box |
| Esc | clear the query box; again to leave it |
| ⌘1 … ⌘7 | switch tabs |
| ⌘D | diff the two selected runs |
| ⌘E | export the selected runs |
| F2 | rename the selected run |
| ⌘⌫ or Delete | delete the selected runs (when the run list has focus) |
| ⌘R (F5 on Windows) | refresh |
| ⌃⌘S (Ctrl+B on Linux and Windows) | show or hide the run list |
| ⌘/ | show or hide the status bar |
| ⌘+, ⌘−, ⌘0 | bigger text, smaller text, actual size |
| ⌘, | settings |

## Settings

**Settings…** (⌘,, in the application menu on macOS and the File menu
elsewhere) changes the look as you go:

- **Text size**, from 80 % to 140 %; ⌘+ and ⌘− step through the same sizes.
- **Rows**: comfortable or compact.
- **Translucency** (macOS): the window blurs what is behind it, with an
  opacity slider.
- **Dates**: show recent runs as "3 h ago", "yesterday", "4 days ago". Runs
  older than a week keep their date.
- **Layout**: reopen with the last window size, panes, tab and sort order.

Settings belong to the GUI, not to a project. They are kept in
`~/.config/sillon/sillon-gui.ini` on macOS and Linux, and in
`%APPDATA%\sillon\sillon-gui.ini` on Windows.

## Troubleshooting

**`sillon gui` says the GUI exited at once.** It prints the end of the log.
Usually a package is missing or broken. Reinstall with
`pip install "sillon[gui]"`, or run `sillon-gui` to see the whole error.

**Nothing appears.** Look at the log named above.

**`sillon gui` says there is no display.** On Linux a window needs an X11 or
Wayland session, and a plain SSH login to a cluster has neither. Connect with
`ssh -X` to send the window to your own screen, or bring the runs over with
[`sillon export`](transfer.md) and open them locally.

**The run list looks out of date.** Press ⌘R. The window reads the project
when it opens and after its own commands, not as other processes write to it.
