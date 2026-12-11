"""Report the two-state status of a stellariso database (all families).

Compares what a database actually holds against every family's declared
design and writes the completion report: per family the source's own
declarations, then one line per product — ``complete``, or
``incomplete`` with the per-part detail (which part is missing, which
part is nonconforming and why) — plus the superseded directories and
the automatic-fetch plan. The report is the review artifact: marked
data is never deleted or refetched by this tool.

    python tools/database/db_status.py C:/Users/me/stellariso-database

The report goes to one of three places. By default ``db_status.md`` and
``db_status.json`` are written next to the database's inventory and the
console digest is printed on stdout. ``--stdout`` prints the full
markdown instead, so a file or a pipe receives markdown alone.
``--output PATH`` writes the full markdown to a path of your choosing
instead of the database root, and nothing into the database. The scan's
progress goes to stderr; ``--quiet`` turns it off. (The former per-family
``blueprint_status.*`` reports are superseded by this one; any old
files at the database root are left in place.)
"""

from __future__ import annotations

import argparse
import json
from pathlib import Path
import sys

from stellariso.database.scan import (
    render_markdown,
    render_summary,
    report_json,
    scan_database,
)
from stellariso.progress import say, say_err


def _write(path: Path, text: str) -> None:
    """Write ``text`` to ``path`` with LF line ends, creating its parent."""
    path.parent.mkdir(parents=True, exist_ok=True)
    with open(path, "w", encoding="utf-8", newline="\n") as _f:
        _f.write(text)


def main(argv: list[str] | None = None) -> int:
    """CLI entry point: scan the database and print the two-state report."""
    parser = argparse.ArgumentParser(
        description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter
    )
    parser.add_argument("database", type=Path, help="database root")
    destination = parser.add_mutually_exclusive_group()
    destination.add_argument(
        "--stdout",
        action="store_true",
        help="print the full markdown report instead of writing files",
    )
    destination.add_argument(
        "--output",
        type=Path,
        default=None,
        metavar="PATH",
        help="write the full markdown report to this path instead of the database "
        "root (an existing file is replaced; no db_status.json is written)",
    )
    parser.add_argument(
        "--families",
        nargs="*",
        default=None,
        help="scan only these families (default: every registered family)",
    )
    parser.add_argument(
        "--quiet",
        action="store_true",
        help="do not report the scan's progress; the digest and errors are still printed",
    )
    parser.add_argument(
        "--no-cache",
        action="store_true",
        help="bypass the database's quick-signature cache: every "
        "integrity and conformance check reads the file "
        "(the force-full-check mode; verification is never skippable)",
    )
    args = parser.parse_args(argv)

    if not args.database.is_dir():
        print(f"error: {args.database} is not a database directory", file=sys.stderr)
        return 2

    report = scan_database(
        args.database,
        families=args.families,
        cache=not args.no_cache,
        log=None if args.quiet else say_err,
    )
    markdown = render_markdown(report)
    if args.stdout:
        print(markdown, end="")
    elif args.output is not None:
        _write(args.output, markdown)
        say(f"wrote {args.output}")
    else:
        markdown_path = args.database / "db_status.md"
        _write(markdown_path, markdown)
        json_path = args.database / "db_status.json"
        _write(json_path, json.dumps(report_json(report), indent=2, ensure_ascii=True) + "\n")
        say(render_summary(report))
        say(f"wrote {markdown_path} and {json_path}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
