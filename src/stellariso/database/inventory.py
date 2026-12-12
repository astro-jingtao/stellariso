"""Regeneration of the database-root derived artifacts.

``database.json`` (the machine inventory), ``README.md`` (the human
summary), the ``unified-parameters.md`` documentation snapshot, and the
``db_status.md``/``db_status.json`` report are derived state: they are
rebuilt from the product directories alone, never copied between
machines and never merged — a receiving machine regenerates its own
with :func:`refresh_database` (``stellariso.refresh_database``).
"""

from __future__ import annotations

from collections.abc import Callable
import json
from pathlib import Path

from stellariso._version import __version__
from stellariso.database.core import Database
from stellariso.database.manifest import utc_now_iso
from stellariso.database.scan import render_markdown, report_json, scan_database
from stellariso.progress import reporter, say_err
from stellariso.registry.docs import render_documentation

__all__ = ["refresh_database", "write_inventory"]


def write_inventory(root: Path) -> None:
    """Regenerate the database-root derived artifacts from the products."""

    products = Database(root).products
    inventory = {
        "stellariso_version": __version__,
        "generated_at": utc_now_iso(),
        "products": [
            {
                "family": p.family,
                "release": p.release,
                "label": p.label,
                "kind": p.kind,
                "url": p.url,
                "sha256": p.sha256,
                "size_bytes": p._primary_entry().get("size_bytes"),
            }
            for p in products
        ],
    }
    tmp = root / "database.json.tmp"
    with open(tmp, "w", encoding="utf-8", newline="\n") as _f:
        _f.write(json.dumps(inventory, indent=2, sort_keys=True) + "\n")
    tmp.replace(root / "database.json")

    lines = [
        "# stellariso isochrone database",
        "",
        f"Built by stellariso {__version__} on {inventory['generated_at']}.",
        "",
        "Each `<family>/<release or set>/<label>` directory is one product: "
        "its archived data (the official package archive, or the computed "
        "form tables with their acquisition records), any extracted data "
        "files, and a MANIFEST.json recording the source URL, sha256, size, "
        "retrieval time, file format, and the literature to cite. The "
        "database is self-contained: with the upstream websites gone, the "
        "manifests and the copied mapping documentation below still explain "
        "every file.",
        "",
        "The whole database, or any subset of its product directories, can "
        "be copied to another machine and opened there:",
        "",
        "```python",
        "import stellariso",
        f"db = stellariso.open_database({str(root)!r})",
        "grid = db.grid('mist/1.2', label='vvcrit0.4_full_isos')",
        "```",
        "",
        "## Products",
        "",
        "| Product | Kind | Size (bytes) | Source |",
        "|---|---|---|---|",
    ]
    for p in products:
        size = p._primary_entry().get("size_bytes")
        lines.append(
            f"| `{p.family}/{p.release}/{p.label}` | {p.kind} "
            f"| {size or '—'} | {p.url or 'manual'} |"
        )
    lines += [
        "",
        "## Citations",
        "",
    ]
    seen = set()
    for p in products:
        for citation in p.manifest.get("references", []):
            if citation not in seen:
                seen.add(citation)
                lines.append(f"- {citation}")
    with open(root / "README.md", "w", encoding="utf-8", newline="\n") as _f:
        _f.write("\n".join(lines) + "\n")

    with open(root / "unified-parameters.md", "w", encoding="utf-8", newline="\n") as _f:
        _f.write(render_documentation())


def refresh_database(database: str | Path, *, log: Callable[[str], None] | None = say_err) -> None:
    """Regenerate every database-root derived artifact from the products.

    The inventory (database.json), the human README, the mapping
    documentation snapshot, and the two-state status report
    (db_status.md/.json) are all recomputed from the product
    directories — the receiving end of any transfer runs this once
    after the data lands. A database is openable without it (a partial
    copy is a legal database); this only refreshes the derived view.

    Parameters
    ----------
    database : str or pathlib.Path
        The database root whose derived artifacts are regenerated.
    log : callable or None, optional
        Called with one line per report; ``None`` turns the reporting off.
    """
    log = reporter(log)

    root = Path(database)
    if not root.is_dir():
        raise NotADirectoryError(f"{root} is not a database directory")
    write_inventory(root)
    report = scan_database(root, log=log)
    with open(root / "db_status.md", "w", encoding="utf-8", newline="\n") as _f:
        _f.write(render_markdown(report))
    with open(root / "db_status.json", "w", encoding="utf-8", newline="\n") as _f:
        _f.write(json.dumps(report_json(report), indent=2, ensure_ascii=True) + "\n")
    log(f"refreshed database.json, README.md, unified-parameters.md, db_status.* at {root}")
