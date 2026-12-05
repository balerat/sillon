"""`compare_code`: the source change between two recorded sets of files."""

from silloncommon.codeversion import hash_file_source
from silloncommon.source_store import store_source

from silloncore.diff import ENTRY_PLACEHOLDER, compare_code

OLD = "def f(x):\n    return x - 1\n"
NEW = "def f(x):\n    return x + 1\n"
TUNED = "def f(x):\n    return x - 2\n"


def _files(storage, store=True, **sources):
    files = {}
    for name, text in sources.items():
        files[name.replace("_", ".")] = hashes = hash_file_source(text)
        if store:
            store_source(storage, hashes["source_hash"], text)
    return files


def test_each_changed_file_gets_its_own_diff(tmp_path):
    a = _files(tmp_path, run_py=OLD, util_py="x = 1\n")
    b = _files(tmp_path, run_py=NEW, util_py="x = 1\n", extra_py="y = 2\n")

    result = compare_code(tmp_path, a, b, "a", "b")

    run = result["files"]["run.py"]
    assert run["status"] == "changed"
    assert "-    return x - 1\n+    return x + 1\n" in run["diff"]
    assert run["diff"].startswith("--- run.py @ a\n+++ run.py @ b\n")
    assert result["files"]["util.py"] == {"status": "same", "diff": "", "missing": False}
    assert result["files"]["extra.py"]["status"] == "added"
    assert "+y = 2" in result["files"]["extra.py"]["diff"]
    # One file after another, in name order
    assert result["source_diff"] == result["files"]["extra.py"]["diff"] + run["diff"]


def test_a_tuned_constant_is_shown_and_named(tmp_path):
    result = compare_code(tmp_path, _files(tmp_path, run_py=OLD), _files(tmp_path, run_py=TUNED),
                          "a", "b")
    assert result["constants_differ"]
    assert result["files"]["run.py"]["status"] == "constants"
    assert "+    return x - 2" in result["files"]["run.py"]["diff"]


def test_an_entry_script_missing_from_the_store_is_read_from_the_run(tmp_path):
    a = _files(tmp_path, store=False, run_py=OLD)  # logged before the store
    b = _files(tmp_path, run_py=NEW)
    calls = []

    def main_a():
        calls.append(1)
        return OLD

    result = compare_code(tmp_path, a, b, "a", "b", main_a=main_a, main_b=lambda: NEW)
    assert not result["files"]["run.py"]["missing"]
    assert "+    return x + 1" in result["files"]["run.py"]["diff"]
    assert len(calls) == 1  # read once, however often it is needed


def test_a_file_no_one_kept_is_reported_missing(tmp_path):
    a = _files(tmp_path, store=False, run_py=OLD)
    result = compare_code(tmp_path, a, _files(tmp_path, run_py=NEW), "a", "b",
                          main_a=lambda: "something else")
    assert result["files"]["run.py"] == {"status": "changed", "diff": "", "missing": True}
    assert result["source_diff"] == ""


def test_a_backfilled_placeholder_pairs_with_the_entry_script(tmp_path):
    a = {ENTRY_PLACEHOLDER: _files(tmp_path, run_py=OLD)["run.py"]}
    b = _files(tmp_path, run_py=NEW, util_py="x = 1\n")

    result = compare_code(tmp_path, a, b, "a", "b", main_b=lambda: NEW)
    assert set(result["files"]) == {"run.py", "util.py"}
    assert result["files"]["run.py"]["status"] == "changed"


def test_main_sources_are_not_read_when_the_store_has_everything(tmp_path):
    def boom():
        raise AssertionError("read the run's main source for nothing")

    compare_code(tmp_path, _files(tmp_path, run_py=OLD), _files(tmp_path, run_py=NEW),
                 "a", "b", main_a=boom, main_b=boom)


def test_a_backfilled_placeholder_is_not_paired_with_an_unrelated_script(tmp_path):
    other = "import json\n\nprint(json.dumps({'unrelated': True}, indent=4))\n"
    a = {ENTRY_PLACEHOLDER: _files(tmp_path, run_py=OLD)["run.py"]}
    b = _files(tmp_path, tool_py=other)

    result = compare_code(tmp_path, a, b, "a", "b")
    assert result["files"][ENTRY_PLACEHOLDER]["status"] == "removed"
    assert result["files"]["tool.py"]["status"] == "added"
