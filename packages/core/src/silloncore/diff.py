"""Comparing runs: what changed, and did it matter.

Two shapes of question, both answered here:

* **Pairwise** — *"these two runs disagree; why?"* Parameters with a real
  delta, whether the code differed and how, and whether the results actually
  moved.
* **N-way** — *"what was this sweep varying?"* The axis of variation across a
  set of runs, which is the question you have six months later when the sweep
  is a folder of names you no longer recognise.

Data is compared by **shape, dtype and hash**, never element-wise. Shape and
dtype come from the HDF5 header for free, so two arrays of different shape are
known to differ without either being read. Only arrays below a size threshold
are loaded to hash; bigger ones report what is known and say plainly that they
were not compared, rather than stalling a diff on a gigabyte.
"""

import math
from difflib import SequenceMatcher, unified_diff

from silloncommon.codeversion import source_hash
from silloncommon.source_store import read_source

from silloncore.glob import glob_descriptors, read_glob

# Arrays at or below this are loaded to hash and summarise; above it only the
# header is used. 64 MB keeps a diff interactive on ordinary results while
# still covering most of what people actually compare.
DEFAULT_MAX_COMPARE_BYTES = 64 * 1024 * 1024

__all__ = ["diff_runs", "compare_code", "diff_across", "percent_delta", "DEFAULT_MAX_COMPARE_BYTES"]


# ==========================================
#                 VALUES
# ==========================================


def percent_delta(old, new):
    """Relative change between two numbers, or None when that is meaningless.

    Returns None for non-numeric values, for booleans (where a percentage says
    nothing), and when the baseline is zero — a change from 0 has no defined
    relative size, and reporting `inf` would be worse than reporting nothing.
    """
    if isinstance(old, bool) or isinstance(new, bool):
        return None
    if not isinstance(old, (int, float)) or not isinstance(new, (int, float)):
        return None
    if old == 0 or not math.isfinite(old) or not math.isfinite(new):
        return None
    return (new - old) / abs(old) * 100.0


def _summarise_inline(value) -> dict:
    """Describe a value held in the database (small, already in memory)."""
    if isinstance(value, (list, tuple)):
        return {"kind": "sequence", "length": len(value)}
    if isinstance(value, dict):
        # A staged-array marker records its own shape and dtype.
        if value.get("__sillon_array_ref__"):
            return {
                "kind": "array",
                "shape": tuple(value.get("shape") or ()),
                "dtype": value.get("dtype"),
                "hash": value.get("hash"),
            }
        return {"kind": "mapping", "length": len(value)}
    return {"kind": "scalar", "value": value}


def _hash_and_stats(storage_root, uuid, group, name):
    """Load one dataset to hash it and take summary statistics."""
    from silloncommon.hashing import get_hash

    data = read_glob(storage_root, uuid, group, name)
    if data is None:
        return {}

    summary = {"hash": get_hash(data)}
    try:
        import numpy as np

        array = np.asarray(data)
        if array.size and np.issubdtype(array.dtype, np.number):
            summary["stats"] = {
                "min": float(np.min(array)),
                "max": float(np.max(array)),
                "mean": float(np.mean(array)),
            }
    except Exception:
        pass
    return summary


def _summarise_stored(storage_root, snapshot, name, descriptors, max_bytes):
    """Describe one stored result: header first, contents only if small enough."""
    descriptor = descriptors.get(name)
    if descriptor is None:
        # Not in the glob: an inline database value or an artifact path.
        return _summarise_inline(snapshot["results"].get(name))

    # A logged scalar lands in the glob as a 0-d dataset. Treated as an array it
    # would compare by hash and report "contents differ" — true but useless,
    # when what you want is 4.774 -> 4.767 (-0.15%). So read it back as a value.
    shape = descriptor["shape"]
    if not shape or math.prod(shape) == 1:
        value = read_glob(storage_root, snapshot["uuid"], "result", name)
        try:
            import numpy as np

            array = np.asarray(value)
            if array.size == 1:
                return {"kind": "scalar", "value": array.reshape(-1)[0].item()}
        except Exception:
            pass
        return {"kind": "scalar", "value": value}

    summary = {
        "kind": "array",
        "shape": shape,
        "dtype": descriptor["dtype"],
        "nbytes": descriptor["nbytes"],
    }
    if descriptor["nbytes"] <= max_bytes:
        summary.update(_hash_and_stats(storage_root, snapshot["uuid"], "result", name))
    else:
        summary["compared"] = False
    return summary


def _compare_summaries(old, new):
    """Decide whether two described values differ, and how confidently.

    Shape or dtype differences are conclusive on their own. Hashes settle the
    rest. When neither side was loaded, say so instead of guessing.
    """
    if old.get("kind") == "scalar" and new.get("kind") == "scalar":
        same = old.get("value") == new.get("value")
        return {
            "changed": not same,
            "reason": None if same else "value",
            "delta_pct": percent_delta(old.get("value"), new.get("value")),
        }

    if old.get("shape") != new.get("shape"):
        return {"changed": True, "reason": "shape", "delta_pct": None}
    if old.get("dtype") != new.get("dtype"):
        return {"changed": True, "reason": "dtype", "delta_pct": None}

    old_hash, new_hash = old.get("hash"), new.get("hash")
    if old_hash and new_hash:
        return {
            "changed": old_hash != new_hash,
            "reason": "contents" if old_hash != new_hash else None,
            "delta_pct": None,
        }

    if old.get("compared") is False or new.get("compared") is False:
        return {"changed": None, "reason": "too_large", "delta_pct": None}

    return {"changed": old != new, "reason": "value", "delta_pct": None}


# ==========================================
#                  CODE
# ==========================================


def _code_files(snapshot) -> dict:
    version = (snapshot.get("meta_data") or {}).get("sillon.code.version") or {}
    return version.get("files") or {}


# A version recovered by `backfill_code_versions` names its one file this way.
ENTRY_PLACEHOLDER = "<entry script>"


class _Lazy:
    """A value computed on first use: a run's main source is an HDF5 read,
    needed only when the source store lacks a file."""

    def __init__(self, compute):
        self._compute, self._done, self._value = compute, compute is None, None

    def get(self):
        if not self._done:
            self._value, self._done = self._compute(), True
        return self._value


def _read_text(storage_root, hashes: dict, main: _Lazy):
    """A file's text from the source store; for an entry script logged before
    the store kept it, the run's own copy (same hash, same text)."""
    digest = hashes.get("source_hash")
    if not digest:
        return None
    text = read_source(storage_root, digest)
    if text is None:
        recorded = main.get()
        if recorded is not None and source_hash(recorded) == digest:
            text = recorded
    return text


# Below this, a placeholder and a file are unrelated scripts, not two versions of one.
_SAME_SCRIPT = 0.5


def _closest(storage_root, hashes: dict, main: _Lazy, candidates: dict, other_main: _Lazy):
    """The candidate file most like the script behind `hashes`, if any is alike."""
    for name, candidate in candidates.items():
        if candidate.get("source_hash") == hashes.get("source_hash"):
            return name
    text = _read_text(storage_root, hashes, main)
    if text is None:
        return None
    best, score = None, _SAME_SCRIPT
    for name, candidate in candidates.items():
        other = _read_text(storage_root, candidate, other_main)
        if other is None:
            continue
        ratio = SequenceMatcher(None, text, other, autojunk=False).quick_ratio()
        if ratio > score:
            best, score = name, ratio
    return best


def _file_status(a: dict, b: dict) -> str:
    if a.get("logic_hash") != b.get("logic_hash"):
        return "changed"
    if a.get("ast_hash") != b.get("ast_hash"):
        return "constants"  # same program, different literals
    if a.get("source_hash") != b.get("source_hash"):
        return "cosmetic"  # comments or formatting only
    return "same"


def compare_code(storage_root, files_a: dict, files_b: dict, label_a: str, label_b: str,
                 main_a=None, main_b=None) -> dict:
    """Compares two sets of recorded code files, down to the changed lines.

    Args:
        storage_root: The project's storage root (holds the source store).
        files_a, files_b (dict): `{name: {"source_hash", "ast_hash",
            "logic_hash"}}`, as in `sillon.code.version`.
        label_a, label_b (str): What each side is called in the diff headers
            (a run name, a version prefix).
        main_a, main_b (callable, optional): Return the side's recorded main
            source, used when the store lacks the entry script. Called at most
            once, and only when needed.

    Returns:
        dict: `{"files": {name: {"status", "diff", "missing"}},
            "constants_differ", "source_diff"}`. `status` is one of
            added, removed, changed, constants, cosmetic, same; `diff` is that
            file's unified diff; `missing` is True when its text could not be
            read, so no diff could be made.
    """
    mains = (_Lazy(main_a), _Lazy(main_b))
    files_a, files_b = dict(files_a), dict(files_b)
    # A backfilled version knows its entry script only as a placeholder: pair
    # it with the file it most resembles on the other side rather than report
    # one file removed and another added.
    for this, other, sides in ((files_a, files_b, mains), (files_b, files_a, mains[::-1])):
        if ENTRY_PLACEHOLDER in this and ENTRY_PLACEHOLDER not in other:
            name = _closest(storage_root, this[ENTRY_PLACEHOLDER], sides[0],
                            {n: h for n, h in other.items() if n not in this}, sides[1])
            if name:
                this[name] = this.pop(ENTRY_PLACEHOLDER)

    files, diffs, constants = {}, [], False
    for name in sorted(set(files_a) | set(files_b)):
        a, b = files_a.get(name), files_b.get(name)
        if a is None:
            status = "added"
        elif b is None:
            status = "removed"
        else:
            status = _file_status(a, b)
        constants = constants or status == "constants"
        info = {"status": status, "diff": "", "missing": False}
        if status != "same":
            text_a = "" if a is None else _read_text(storage_root, a, mains[0])
            text_b = "" if b is None else _read_text(storage_root, b, mains[1])
            if text_a is None or text_b is None:
                info["missing"] = True
            else:
                info["diff"] = "".join(
                    unified_diff(
                        text_a.splitlines(keepends=True),
                        text_b.splitlines(keepends=True),
                        fromfile="/dev/null" if a is None else f"{name} @ {label_a}",
                        tofile="/dev/null" if b is None else f"{name} @ {label_b}",
                    )
                )
                if info["diff"] and not info["diff"].endswith("\n"):
                    info["diff"] += "\n"
                diffs.append(info["diff"])
        files[name] = info

    return {"files": files, "constants_differ": constants, "source_diff": "".join(diffs)}


def _diff_code(storage_root, snap_a, snap_b) -> dict:
    """Compare the code behind two runs, using the recorded version hashes.

    The useful distinction, and the reason code versions exist: *same logic,
    only a constant differs* is a comparable pair; a changed expression is not.
    """
    from silloncore.engine import load_run_source

    files_a, files_b = _code_files(snap_a), _code_files(snap_b)
    version_a = snap_a.get("logic_version")
    version_b = snap_b.get("logic_version")

    compared = compare_code(
        storage_root, files_a, files_b, snap_a["name"], snap_b["name"],
        main_a=lambda: load_run_source(storage_root, snap_a),
        main_b=lambda: load_run_source(storage_root, snap_b),
    )
    return {
        "logic_version": (version_a, version_b),
        "same_logic": bool(version_a) and version_a == version_b,
        "known": bool(files_a or files_b or version_a or version_b),
        **compared,
    }


# ==========================================
#                PAIRWISE
# ==========================================


def diff_runs(engine, storage_root, snapshot_a, snapshot_b, max_bytes=None) -> dict:
    """Compare two runs: parameters, code, results and execution context.

    Args:
        engine (Engine): The active SQLAlchemy database engine.
        storage_root (str | Path): The project storage root.
        snapshot_a (dict): Baseline run snapshot from `get_run_snapshot`.
        snapshot_b (dict): Target run snapshot.
        max_bytes (int, optional): Largest array to load for hashing. Bigger
            results are reported by shape and dtype and flagged as not compared.

    Returns:
        dict: `{"runs", "parameters", "code", "results", "context"}`.
    """
    max_bytes = DEFAULT_MAX_COMPARE_BYTES if max_bytes is None else max_bytes

    # --- parameters -------------------------------------------------------
    params_a = snapshot_a.get("parameters") or {}
    params_b = snapshot_b.get("parameters") or {}
    changed, unchanged = {}, 0
    for key in sorted(set(params_a) & set(params_b)):
        old, new = params_a[key], params_b[key]
        if old == new:
            unchanged += 1
            continue
        changed[key] = {"old": old, "new": new, "delta_pct": percent_delta(old, new)}

    parameters = {
        "changed": changed,
        "added": sorted(set(params_b) - set(params_a)),
        "removed": sorted(set(params_a) - set(params_b)),
        "unchanged": unchanged,
    }

    # --- results ----------------------------------------------------------
    desc_a = glob_descriptors(storage_root, snapshot_a["uuid"], "result")
    desc_b = glob_descriptors(storage_root, snapshot_b["uuid"], "result")
    names_a = set(snapshot_a.get("results") or {})
    names_b = set(snapshot_b.get("results") or {})

    results = {}
    for name in sorted(names_a | names_b):
        if name not in names_a:
            results[name] = {"status": "added"}
            continue
        if name not in names_b:
            results[name] = {"status": "removed"}
            continue

        old = _summarise_stored(storage_root, snapshot_a, name, desc_a, max_bytes)
        new = _summarise_stored(storage_root, snapshot_b, name, desc_b, max_bytes)
        verdict = _compare_summaries(old, new)
        results[name] = {
            "status": {True: "changed", False: "same", None: "unknown"}[verdict["changed"]],
            "reason": verdict["reason"],
            "delta_pct": verdict["delta_pct"],
            "old": old,
            "new": new,
        }

    # --- context ----------------------------------------------------------
    def _pair(key):
        a, b = snapshot_a.get(key), snapshot_b.get(key)
        return (a, b) if a != b else None

    return {
        "runs": [
            {
                "name": snap["name"],
                "uuid": snap["uuid"],
                "date": snap.get("date"),
                "status": snap.get("status"),
            }
            for snap in (snapshot_a, snapshot_b)
        ],
        "parameters": parameters,
        "code": _diff_code(storage_root, snapshot_a, snapshot_b),
        "results": results,
        "context": {"status": _pair("status"), "runtime": _pair("runtime")},
    }


# ==========================================
#                  N-WAY
# ==========================================


def diff_across(entries: list) -> dict:
    """What varies, and what is held fixed, across a set of runs.

    The question a sweep leaves behind: which knobs were actually turned?

    Args:
        entries (list[dict]): Run index entries (from `select_run_index`), or
            anything with `name`, `parameters` and `logic_version`.

    Returns:
        dict: `{"run_count", "varying", "constant", "logic_versions"}`, where
            `varying` maps a parameter to its distinct values and `constant`
            maps a parameter to the single value every run shared.
    """
    if not entries:
        return {"run_count": 0, "varying": {}, "constant": {}, "logic_versions": []}

    keys = set()
    for entry in entries:
        keys |= set(entry.get("parameters") or {})

    varying, constant = {}, {}
    for key in sorted(keys):
        values, hashable = [], True
        for entry in entries:
            value = (entry.get("parameters") or {}).get(key)
            try:
                hash(value)
            except TypeError:
                hashable = False
            values.append(value)

        present_in_all = all(key in (e.get("parameters") or {}) for e in entries)
        distinct = list(dict.fromkeys(values)) if hashable else values

        if present_in_all and hashable and len(distinct) == 1:
            constant[key] = distinct[0]
        else:
            varying[key] = distinct if hashable else ["<unhashable>"]

    versions = list(dict.fromkeys(e.get("logic_version") for e in entries))

    return {
        "run_count": len(entries),
        "varying": varying,
        "constant": constant,
        "logic_versions": [v for v in versions if v],
    }


# ==========================================
#               RESEMBLANCE
# ==========================================


def similarity(params_a: dict, params_b: dict) -> dict:
    """How alike two parameter sets are.

    Scored over the union of their keys, so a run that simply logged fewer
    parameters is not flattered by the ones it left out.

    Returns:
        dict: `{"score": 0..1, "shared": int, "differing": [keys],
            "only_in_a": [keys], "only_in_b": [keys]}`.
    """
    keys_a, keys_b = set(params_a), set(params_b)
    union = keys_a | keys_b
    if not union:
        return {
            "score": 1.0, "shared": 0, "differing": [],
            "only_in_a": [], "only_in_b": [], "distance": 0.0,
        }

    shared = [k for k in keys_a & keys_b if params_a[k] == params_b[k]]
    differing = sorted(k for k in keys_a & keys_b if params_a[k] != params_b[k])

    # Structural overlap alone cannot tell `ridge 0.0 -> 0.1` from
    # `degree 3 -> 1`: both are one key out of four. So numeric differences
    # also get a magnitude, used only to order runs that tie on overlap.
    gaps = []
    for key in differing:
        delta = percent_delta(params_a[key], params_b[key])
        gaps.append(min(abs(delta) / 100.0, 1.0) if delta is not None else 1.0)

    return {
        "score": len(shared) / len(union),
        "shared": len(shared),
        "differing": differing,
        "only_in_a": sorted(keys_a - keys_b),
        "only_in_b": sorted(keys_b - keys_a),
        "distance": sum(gaps) / len(gaps) if gaps else 0.0,
    }


def rank_similar(target: dict, entries: list, limit: int = 10) -> list:
    """Runs most like a given one, by how much of its configuration they share.

    Answers "did I do something close to this?" — the useful version of
    duplicate detection, since an exact-match check only fires on a perfect
    repeat and says nothing about the near misses.

    Args:
        target (dict): The run index entry to compare against.
        entries (list[dict]): Candidate entries.
        limit (int): How many to return.

    Returns:
        list[dict]: Newest-scoring first, each `{"name", "uuid", "score",
            "differing", "changes", "same_code"}`, where `changes` maps a
            differing parameter to its `(target value, candidate value)`.
    """
    target_params = target.get("parameters") or {}
    ranked = []

    for entry in entries:
        if entry["uuid"] == target["uuid"]:
            continue
        params = entry.get("parameters") or {}
        verdict = similarity(target_params, params)
        ranked.append(
            {
                "name": entry["name"],
                "uuid": entry["uuid"],
                "score": verdict["score"],
                "distance": verdict["distance"],
                "differing": verdict["differing"],
                "changes": {
                    key: (target_params.get(key), params.get(key))
                    for key in verdict["differing"]
                },
                "only_in_other": verdict["only_in_b"],
                "missing_here": verdict["only_in_a"],
                "same_code": bool(target.get("logic_version"))
                and target.get("logic_version") == entry.get("logic_version"),
            }
        )

    # Overlap first; among ties, whichever changed least.
    ranked.sort(key=lambda r: (-r["score"], r["distance"], r["name"]))
    return ranked[:limit]
