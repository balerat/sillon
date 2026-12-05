from silloncore.engine import (
    get_code_versions,
    get_code_version_files,
    get_code_version_runs,
    diff_code_versions,
    backfill_code_versions,
)
from silloncore.display import (
    print_code_versions,
    print_code_version_files,
    print_code_version_runs,
    print_code_version_diff,
)

USAGE = (
    "sillon versions                    every code version\n"
    "  sillon versions <version>          its files\n"
    "  sillon versions <version> list     the runs it produced\n"
    "  sillon versions diff <old> <new>   the source change between two versions"
)


def add_parser(command_subparser):
    versions_parser = command_subparser.add_parser(
        "versions",
        help="Group runs by the version of the code that produced them.",
        usage=USAGE,
    )
    versions_parser.add_argument(
        "version",
        nargs="?",
        type=str,
        help="A version hash or prefix (omit to list every version), or `diff`.",
    )
    versions_parser.add_argument(
        "more",
        nargs="*",
        default=[],
        metavar="...",
        help="`list` after a version; the two versions after `diff`.",
    )
    versions_parser.add_argument(
        "--backfill",
        action="store_true",
        help="Recover versions for runs logged before code versioning existed.",
    )
    versions_parser.add_argument(
        "--files",
        action="store_true",
        help="Show the per-file hashes of a version (implied when one is named).",
    )


def command(engine, storage_root, args):
    """CLI Versions Command Handler.

    A run's code version covers its entry script and the user's own modules,
    hashed so that a tuned constant does not read as a new version — the point
    being to answer "which of my runs used the code with the bug in it".
    """
    if args.get("backfill"):
        result = backfill_code_versions(engine, storage_root)
        print(
            f"✔ Recovered {result['updated']} version(s) across "
            f"{result['versions']} distinct code version(s)."
        )
        if result["skipped"]:
            print(f"  {result['skipped']} run(s) skipped — no source was recorded.")
        print("  These cover the entry script only; runs logged from now on also")
        print("  include your own modules.\n")

    version = args.get("version")
    more = list(args.get("more") or [])
    try:
        if version == "diff":
            if len(more) != 2:
                print("✖ Error: `sillon versions diff` takes two versions: <old> <new>.")
                return None
            result = diff_code_versions(engine, storage_root, more[0], more[1])
            print_code_version_diff(result)
            return result

        if version and more:
            if more != ["list"]:
                print(f"✖ Error: unknown `{' '.join(more)}` — try `sillon versions {version} list`.")
                return None
            detail = get_code_version_runs(engine, version)
            print_code_version_runs(detail)
            return detail

        if version:
            detail = get_code_version_files(engine, version)
            print_code_version_files(detail)
            return detail
    except LookupError as e:
        print(f"✖ Error: {e}")
        return None

    groups = get_code_versions(engine)
    print_code_versions(groups)
    return groups
