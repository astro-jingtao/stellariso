"""Transfer: merge databases, export selections, verify, move with rsync.

Invariants every path here obeys (they hold for the builder too):

1. Archived data is never overwritten and never deleted; a merge only
   adds what is missing.
2. A product holding any nonconforming part is never auto-completed by
   a merge, on either side: the source's disowned parts do not
   propagate, and a target needing review is left untouched (a
   checksum proves integrity, not design membership).
3. A conflicting part (both sides archived, shas disagree) is never
   resolved automatically: both values are recorded and a human
   decides.
4. Root-level derived artifacts (database.json, README, db_status) are
   regenerated from the merged directories, never copied or merged.

``merge_database`` imports one local database (or any partial copy of
one — an rsync'd subset is itself a legal database) into another, keyed
by directory relative path with the manifest identity triple
cross-checked. ``export_database`` writes a declarative selection to
``<db>/export/<name>/`` — the machine-readable ``transfer.json``
carrying every file of every selected product with its recorded sha
(extracted content included; extraction is local materialization state,
never a completeness condition), the ``files.rsync`` and ``files.txt``
path tables, and a README with the receiving procedure. ``verify``
recomputes every recorded checksum; ``rsync_command`` assembles (and
optionally runs) the transport itself.
"""

from __future__ import annotations

from collections.abc import Callable, Iterable
from dataclasses import dataclass, field
import json
import os
from pathlib import Path
import shutil
import subprocess
import time
import uuid

from stellariso._version import __version__
from stellariso.database.design import (
    PartDesign,
    ProductDesign,
    SelectionCriteria,
    adapter_for,
)
from stellariso.database.inventory import refresh_database
from stellariso.database.manifest import read_manifest, utc_now_iso, write_manifest
from stellariso.database.scan import DatabaseReport, ProductScan, scan_database
from stellariso.database.signature_cache import SignatureCache
from stellariso.exceptions import ManifestError
from stellariso.integrity import sha256_file
from stellariso.progress import Progress, child_stdout, reporter, say_err

__all__ = [
    "ExportResult",
    "MergeConflict",
    "MergeReport",
    "VerifyReport",
    "export_database",
    "merge_database",
    "rsync_command",
    "run_rsync",
    "verify_transfer",
]


def _selected(
    report: DatabaseReport, criteria: SelectionCriteria | None
) -> Iterable[tuple[str, str, ProductScan]]:
    """The located products of a scan a criteria selects."""
    for family in report.families.values():
        for key, scan in sorted(family.products.items()):
            if scan.directory is None:
                continue
            if criteria is not None:
                if not adapter_for(scan.design.family).matches_criteria(scan.design, criteria):
                    continue
                if scan.state not in criteria.states:
                    continue
                if criteria.target_only and key not in family.committed_keys:
                    continue
            yield family, key, scan


def _part_sha(manifest: dict, part_name: str) -> str | None:
    entry = (manifest.get("parts") or {}).get(part_name) or {}
    return entry.get("sha256")


# -- merge ----------------------------------------------------------------------


@dataclass(frozen=True)
class MergeConflict:
    """One part left untouched because source and target disagree."""

    product: str
    part: str
    source_sha: str | None
    target_sha: str | None


@dataclass
class MergeReport:
    """What one merge did, product by product."""

    source: Path
    target: Path
    merged_products: list[str] = field(default_factory=list)  # whole directories
    built_products: list[str] = field(default_factory=list)  # new dirs, ok parts only
    completed_parts: list[tuple[str, str]] = field(default_factory=list)
    kept_products: list[str] = field(default_factory=list)
    conflicts: list[MergeConflict] = field(default_factory=list)
    source_needs_review: list[str] = field(default_factory=list)
    target_needs_review: list[str] = field(default_factory=list)
    source_superseded: list[dict] = field(default_factory=list)
    identity_mismatches: list[str] = field(default_factory=list)

    @property
    def changed(self) -> bool:
        """Whether the merge changed anything in the target."""
        return bool(self.merged_products or self.built_products or self.completed_parts)

    def summary(self) -> str:
        """A short human summary of what the merge did."""
        lines = [
            f"merge {self.source} -> {self.target}: "
            f"{len(self.merged_products)} product(s) merged whole, "
            f"{len(self.built_products)} built from sound parts, "
            f"{len(self.completed_parts)} part(s) completed into existing products, "
            f"{len(self.kept_products)} already present"
        ]
        lines.append(
            f"conflicts {len(self.conflicts)}; source review-skipped "
            f"{len(self.source_needs_review)}; target review-skipped "
            f"{len(self.target_needs_review)}; superseded not merged "
            f"{len(self.source_superseded)}; identity mismatches "
            f"{len(self.identity_mismatches)}"
        )
        lines.extend(
            f"  conflict {conflict.product}/{conflict.part}: source "
            f"{conflict.source_sha} vs target {conflict.target_sha} "
            "(target untouched)"
            for conflict in self.conflicts
        )
        return "\n".join(lines)


def _copy_part_file(source_dir: Path, target_dir: Path, filename: str) -> None:
    """Copy one file into place atomically (.part then replace)."""
    src = source_dir / filename
    if not src.exists():
        return
    dst = target_dir / filename
    tmp = dst.with_suffix(dst.suffix + ".part")
    shutil.copyfile(src, tmp)
    os.replace(tmp, dst)


def _merge_product(
    source_root: Path,
    target_root: Path,
    staging: Path,
    *,
    s_scan: ProductScan,
    t_scan: ProductScan | None,
    report: MergeReport,
    log: Callable[[str], None],
) -> None:
    design = s_scan.design
    key = design.key
    rel = design.relative_dir
    s_manifest = read_manifest(s_scan.directory / "MANIFEST.json")

    ok_parts = [p for p in design.parts if s_scan.parts[p.name].kind == "ok"]
    if s_scan.blocked_reason or (not ok_parts and s_scan.nonconforming_parts):
        report.source_needs_review.append(key)
        log(f"skip {rel}: source needs review ({s_scan.detail()})")
        return
    if not ok_parts:
        report.source_needs_review.append(key)
        log(f"skip {rel}: no sound part to merge")
        return

    if t_scan is not None and t_scan.needs_review:
        report.target_needs_review.append(key)
        log(f"skip {rel}: target needs review, left untouched")
        return

    # conflicts: an overlapping part archived on both sides with
    # different shas voids the whole product for this merge
    conflicts = _product_conflicts(s_manifest, t_scan, ok_parts, key) if t_scan is not None else []
    if conflicts:
        report.conflicts.extend(conflicts)
        log(f"skip {rel}: sha conflict (recorded; target untouched)")
        return

    target_dir = target_root / rel
    t_dir_exists = t_scan is not None and t_scan.directory is not None

    if not t_dir_exists:
        disowned = [p.name for p in design.parts if s_scan.parts[p.name].kind == "nonconforming"]
        if not disowned:
            _merge_whole_directory(
                s_scan, staging, target_dir, design=design, report=report, log=log
            )
        else:
            # a mixed product merges its sound parts only; the disowned
            # data never propagates (the parts it leaves behind count as
            # missing and may be fetched fresh later)
            _build_from_sound_parts(
                s_scan,
                s_manifest,
                target_dir,
                ok_parts=ok_parts,
                key=key,
                rel=rel,
                report=report,
                log=log,
            )
        return

    # the target directory exists: part-level completion of its misses
    _complete_missing_parts(
        s_scan,
        s_manifest,
        t_scan,
        target_dir,
        ok_parts=ok_parts,
        report=report,
        log=log,
    )


def _product_conflicts(
    s_manifest: dict, t_scan: ProductScan, ok_parts: list, key: str
) -> list[MergeConflict]:
    """Conflicting parts: present on both sides with different shas."""
    t_manifest = (
        read_manifest(t_scan.directory / "MANIFEST.json") if t_scan.directory is not None else {}
    )
    conflicts = []
    for part in ok_parts:
        t_verdict = t_scan.parts.get(part.name)
        if t_verdict is None or t_verdict.kind == "missing":
            continue
        s_sha = _part_sha(s_manifest, part.name)
        t_sha = _part_sha(t_manifest, part.name)
        if s_sha and t_sha and s_sha != t_sha:
            conflicts.append(MergeConflict(key, part.name, s_sha, t_sha))
    return conflicts


def _merge_whole_directory(
    s_scan: ProductScan,
    staging: Path,
    target_dir: Path,
    *,
    design: ProductDesign,
    report: MergeReport,
    log: Callable[[str], None],
) -> None:
    """Staged whole-directory copy of an all-sound product."""
    key, rel = design.key, design.relative_dir
    stage = staging / uuid.uuid4().hex
    stage.parent.mkdir(parents=True, exist_ok=True)
    shutil.copytree(s_scan.directory, stage)
    staged_manifest = read_manifest(stage / "MANIFEST.json")
    identity = (
        staged_manifest.get("family"),
        staged_manifest.get("release"),
        staged_manifest.get("label"),
    )
    if identity != (design.family, design.release, design.label):
        report.identity_mismatches.append(key)
        log(f"skip {rel}: staged manifest identity {identity} does not match the design")
        return
    for part in design.parts:
        recorded = _part_sha(staged_manifest, part.name)
        part_path = stage / part.filename
        if recorded:
            part_progress = Progress(
                log, f"verified {rel}/{part.name}", total_bytes=part_path.stat().st_size
            )
            if sha256_file(part_path, on_bytes=part_progress.advance) != recorded:
                raise ValueError(
                    f"staged copy of {rel}/{part.name} fails its recorded "
                    "sha256; merge aborted for this product"
                )
    target_dir.parent.mkdir(parents=True, exist_ok=True)
    os.replace(stage, target_dir)
    report.merged_products.append(key)
    log(f"merged {rel} (whole directory)")


def _copy_verified_part(
    s_scan: ProductScan,
    s_manifest: dict,
    target_dir: Path,
    part: PartDesign,
    rel: str,
) -> None:
    """Copy one part (and its record) into place, verifying its sha256."""
    _copy_part_file(s_scan.directory, target_dir, part.filename)
    record = (s_manifest.get("parts") or {}).get(part.name, {}).get("record")
    if record:
        _copy_part_file(s_scan.directory, target_dir, record)
    recorded = _part_sha(s_manifest, part.name)
    if recorded and sha256_file(target_dir / part.filename) != recorded:
        raise ValueError(
            f"copied part {rel}/{part.name} fails its recorded sha256; "
            "merge aborted for this product"
        )


def _build_from_sound_parts(
    s_scan: ProductScan,
    s_manifest: dict,
    target_dir: Path,
    *,
    ok_parts: list,
    key: str,
    rel: str,
    report: MergeReport,
    log: Callable[[str], None],
) -> None:
    """Build a fresh target from the sound parts of a mixed product."""
    target_dir.mkdir(parents=True, exist_ok=True)
    for part in ok_parts:
        _copy_verified_part(s_scan, s_manifest, target_dir, part, rel)
        report.completed_parts.append((key, part.name))
    ok_names = {p.name for p in ok_parts}
    payload = dict(s_manifest)
    payload["parts"] = {
        name: entry for name, entry in (s_manifest.get("parts") or {}).items() if name in ok_names
    }
    write_manifest(target_dir / "MANIFEST.json", payload)
    report.built_products.append(key)
    log(f"built {rel} from sound parts (disowned parts not propagated)")


def _complete_missing_parts(
    s_scan: ProductScan,
    s_manifest: dict,
    t_scan: ProductScan,
    target_dir: Path,
    *,
    ok_parts: list,
    report: MergeReport,
    log: Callable[[str], None],
) -> None:
    """Fill the target's missing parts from the source, then rewrite its manifest."""
    key = s_scan.design.key
    rel = s_scan.design.relative_dir
    t_manifest = read_manifest(target_dir / "MANIFEST.json")
    added = []
    for part in ok_parts:
        verdict = t_scan.parts.get(part.name)
        if verdict is None or verdict.kind != "missing":
            continue
        _copy_verified_part(s_scan, s_manifest, target_dir, part, rel)
        added.append(part.name)
        report.completed_parts.append((key, part.name))
    if added:
        parts = dict(t_manifest.get("parts") or {})
        for name in added:
            parts[name] = (s_manifest.get("parts") or {}).get(name)
        payload = dict(t_manifest)
        payload["parts"] = parts
        if "family_section" not in payload and s_manifest.get("family_section"):
            payload["family_section"] = s_manifest["family_section"]
        write_manifest(target_dir / "MANIFEST.json", payload)
        log(f"completed {rel}: {', '.join(added)}")
    else:
        report.kept_products.append(key)


def merge_database(
    source: str | Path,
    target: str | Path,
    criteria: SelectionCriteria | None = None,
    *,
    log: Callable[[str], None] | None = say_err,
) -> MergeReport:
    """Import one local database (or partial copy) into another.

    Never overwrites, never deletes: whole sound products land as
    staged atomic directory copies, sound parts of mixed products
    complete matching products part by part, everything already
    present stays. Conflicts and review cases are recorded, not
    resolved. Derived root artifacts are regenerated afterwards.

    Parameters
    ----------
    source : str or pathlib.Path
        The local database, or partial copy, whose products are imported.
    target : str or pathlib.Path
        The database the products land in; created when absent.
    criteria : SelectionCriteria or None, optional
        The selection of source products imported; every located product
        when omitted.
    log : callable or None, optional
        Called with one line per report; ``None`` turns the reporting
        off.
    """
    log = reporter(log)
    source = Path(source)
    target = Path(target)
    if not source.is_dir():
        raise NotADirectoryError(f"{source} is not a database directory")
    if source.resolve() == target.resolve():
        raise ValueError("source and target are the same database")
    target.mkdir(parents=True, exist_ok=True)

    staging = target / ".staging"
    if staging.exists():
        shutil.rmtree(staging)  # sweep leftovers of an interrupted run
    staging.mkdir(parents=True, exist_ok=True)

    # transfer scans serve the recorded signature-cache answers but never
    # write into either database
    source_report = scan_database(source, cache=SignatureCache(source, writable=False), log=log)
    target_report = scan_database(target, cache=SignatureCache(target, writable=False), log=log)
    report = MergeReport(source=source, target=target)
    report.source_superseded = source_report.all_superseded()
    t_index = {
        (family.family, key): scan
        for family in target_report.families.values()
        for key, scan in family.products.items()
    }

    selected = list(_selected(source_report, criteria))
    if selected:
        log(f"merging {len(selected)} product(s) from {source} into {target}")
    progress = Progress(log, "merged", "products", total=len(selected))
    relative_dirs = {s_scan.design.key: s_scan.design.relative_dir for _, _, s_scan in selected}
    try:
        for family, key, s_scan in selected:
            _merge_product(
                source,
                target,
                staging,
                s_scan=s_scan,
                t_scan=t_index.get((family.family, key)),
                report=report,
                log=log,
            )
            progress.step()
    finally:
        shutil.rmtree(staging, ignore_errors=True)
        _forget_landed_answers(target, report, relative_dirs)
    if selected:
        log(f"finished merging {len(selected)} product(s) in {progress.seconds} s")

    refresh_database(target, log=log)
    return report


def _forget_landed_answers(
    target: Path, report: MergeReport, relative_dirs: dict[str, str]
) -> None:
    """Drop the target's cached answers under every product directory the
    merge landed files in — also when a later product aborts the merge.

    A landed directory is a copy that keeps the source's modification
    times, so its files reproduce the quick-signature keys of whatever
    the target cached under those paths before; without this step the
    next scan would serve those old answers without reading the files.
    The prefixes are directories relative to the root, the form cache
    keys are written in — not the collection/label keys the report names.
    """
    landed = {
        *report.merged_products,
        *report.built_products,
        *(product for product, _ in report.completed_parts),
    }
    prefixes = {relative_dirs[key] for key in landed}
    if not prefixes:
        return
    target_cache = SignatureCache(target)
    target_cache.forget_prefixes(prefixes)
    target_cache.save_if_dirty()


# -- export ----------------------------------------------------------------------


@dataclass
class ExportResult:
    """One written export plan."""

    database: Path
    outdir: Path
    plan: dict

    @property
    def products(self) -> int:
        """The number of products the plan selects."""
        return len(self.plan["products"])


def _recorded_shas(scan: ProductScan) -> dict[str, str]:
    try:
        manifest = read_manifest(scan.directory / "MANIFEST.json")
    except ManifestError:
        return {}
    out = {}
    for entry in (manifest.get("parts") or {}).values():
        if isinstance(entry, dict) and entry.get("file") and entry.get("sha256"):
            out[entry["file"]] = entry["sha256"]
    return out


def _gather_export_files(
    root: Path, report: DatabaseReport, criteria: SelectionCriteria, *, checksums: str
) -> tuple[list[tuple[ProductScan, list[tuple[Path, str, int, str | None]]]], int, int]:
    """Walk selected products once to collect files and count unrecorded hashes."""
    raw_products: list[tuple[ProductScan, list[tuple[Path, str, int, str | None]]]] = []
    unrecorded_count = 0
    unrecorded_bytes = 0
    for _family, _key, scan in _selected(report, criteria):
        recorded = _recorded_shas(scan)
        items = []
        for path in sorted(scan.directory.rglob("*")):
            if not path.is_file():
                continue
            rel = path.relative_to(root).as_posix()
            size = path.stat().st_size
            recorded_sha = recorded.get(path.name)
            if recorded_sha is None and checksums == "all":
                unrecorded_count += 1
                unrecorded_bytes += size
            items.append((path, rel, size, recorded_sha))
        raw_products.append((scan, items))
    return raw_products, unrecorded_count, unrecorded_bytes


def _collect_export_entries(
    root: Path,
    report: DatabaseReport,
    criteria: SelectionCriteria,
    *,
    checksums: str,
    log: Callable[[str], None],
) -> tuple[list[dict], int, int]:
    """Collect per-product file records for an export plan.

    Parameters
    ----------
    root : pathlib.Path
        The database root the file paths are relative to.
    report : DatabaseReport
        The scan report the selected products are taken from.
    criteria : SelectionCriteria
        The selection of products exported.
    checksums : str
        With ``"all"`` the files no MANIFEST records a sha for are hashed
        too, with progress reporting; otherwise their sha256 stays
        ``None``.
    log : callable
        Called with one line per report.
    """
    raw_products, unrecorded_count, unrecorded_bytes = _gather_export_files(
        root, report, criteria, checksums=checksums
    )

    hash_progress: Progress | None = None
    if checksums == "all" and unrecorded_count > 0:
        log(f"hashing {unrecorded_count} unrecorded file(s) ({unrecorded_bytes:,} bytes)")
        hash_progress = Progress(
            log, "hashed", "files", total=unrecorded_count, total_bytes=unrecorded_bytes
        )

    entries = []
    total_bytes = 0
    total_files = 0
    for scan, items in raw_products:
        files = []
        for path, rel, size, recorded_sha in items:
            digest = recorded_sha
            if digest is None and checksums == "all":
                before = hash_progress.size if hash_progress is not None else 0
                on_bytes = hash_progress.advance if hash_progress is not None else None
                digest = sha256_file(path, on_bytes=on_bytes)
                if hash_progress is not None:
                    hash_progress.finish_item(size, before)
            files.append({"path": rel, "size_bytes": size, "sha256": digest})
            total_bytes += size
            total_files += 1
        section = adapter_for(scan.design.family).family_section(scan.design) or {}
        entries.append(
            {
                "family": scan.design.family,
                "collection": scan.design.collection,
                "release": scan.design.release,
                "label": scan.design.label,
                "kind": scan.design.kind,
                "state": scan.state,
                **({"axes": section["axes"]} if section.get("axes") else {}),
                "files": files,
            }
        )
    if hash_progress is not None:
        log(f"hashed {unrecorded_count} unrecorded file(s) in {hash_progress.seconds} s")
    return entries, total_files, total_bytes


def export_database(
    database: str | Path,
    criteria: SelectionCriteria | None = None,
    name: str = "selection",
    *,
    checksums: str = "recorded",
    log: Callable[[str], None] | None = say_err,
) -> ExportResult:
    """Write a selection of one database to ``<db>/export/<name>/``.

    The export travels with the database (rsync from the database root
    carries it along). Every file of every selected product is listed —
    archives, computed tables, records, and extracted content alike:
    extraction is local materialization state and never a selection or
    completeness condition. Shas come from the MANIFESTs as recorded.

    Parameters
    ----------
    database : str or pathlib.Path
        The database exported.
    criteria : SelectionCriteria or None, optional
        The selection of products exported; every located product when
        omitted.
    name : str, optional
        The export's name — the directory under ``<db>/export/``, which
        must not exist yet.
    checksums : str, optional
        ``"recorded"`` (the default) takes the shas from the MANIFESTs;
        ``"all"`` hashes the unrecorded files too (the extracted
        content), making the plan end-to-end verifiable at the cost of
        reading every selected byte.
    log : callable or None, optional
        Called with one line per report; ``None`` turns the reporting
        off.
    """
    log = reporter(log)
    root = Path(database)
    if not root.is_dir():
        raise NotADirectoryError(f"{root} is not a database directory")
    criteria = criteria or SelectionCriteria()
    report = scan_database(root, cache=SignatureCache(root, writable=False), log=log)
    outdir = root / "export" / name
    if outdir.exists():
        raise FileExistsError(f"{outdir} already exists; choose another --name or remove it")

    entries, total_files, total_bytes = _collect_export_entries(
        root, report, criteria, checksums=checksums, log=log
    )

    plan = {
        "stellariso_version": __version__,
        "generated_at": utc_now_iso(),
        "selection": criteria.describe(),
        "products": entries,
        "totals": {
            "products": len(entries),
            "files": total_files,
            "bytes": total_bytes,
            "files_without_sha": sum(1 for e in entries for f in e["files"] if f["sha256"] is None),
        },
    }

    outdir.mkdir(parents=True)
    plan_rel_dir = f"export/{name}"
    with open(outdir / "transfer.json", "w", encoding="utf-8", newline="\n") as _f:
        _f.write(json.dumps(plan, indent=2, ensure_ascii=True) + "\n")
    rsync_lines = [e["family"] + "/" + e["collection"] + "/" + e["label"] for e in entries]
    rsync_lines.append(f"{plan_rel_dir}/transfer.json")
    with open(outdir / "files.rsync", "w", encoding="utf-8", newline="\n") as _f:
        _f.write("\n".join(rsync_lines) + "\n")
    txt_lines = [f["path"] for e in entries for f in e["files"]]
    txt_lines.append(f"{plan_rel_dir}/transfer.json")
    with open(outdir / "files.txt", "w", encoding="utf-8", newline="\n") as _f:
        _f.write("\n".join(txt_lines) + "\n")
    with open(outdir / "README.md", "w", encoding="utf-8", newline="\n") as _f:
        _f.write(_export_readme(root, name, plan))
    log(
        f"exported {len(entries)} product(s), {total_files} file(s), "
        f"{total_bytes:,} bytes to {outdir}"
    )
    return ExportResult(database=root, outdir=outdir, plan=plan)


def _export_readme(root: Path, name: str, plan: dict) -> str:
    return (
        f"# stellariso database transfer: {name}\n"
        "\n"
        f"Selection: {plan['selection']}. "
        f"{plan['totals']['products']} product(s), "
        f"{plan['totals']['files']} file(s), {plan['totals']['bytes']:,} bytes.\n"
        "\n"
        "## Sending\n"
        "\n"
        "```bash\n"
        f"rsync -ar --progress --files-from={root / 'export' / name / 'files.rsync'} "
        f"{root}/ user@host:/path/to/target-db/\n"
        "```\n"
        "\n"
        "`-r` is explicit: under `--files-from` (which lists the product\n"
        "directories) `-a` alone would copy the directories but recurse into\n"
        "none of them.\n"
        "\n"
        "Without rsync (Windows): copy every path listed in files.txt from a "
        "matching tree, or use the merge channel "
        "(stellariso.merge_database(source, target)).\n"
        "\n"
        "## Receiving\n"
        "\n"
        "1. the data lands under the target database root (any subset of "
        "product directories is itself a legal database);\n"
        "2. verify: `python tools/database/db_transfer.py verify <target-db> "
        f"--plan <target-db>/export/{name}/transfer.json`;\n"
        "3. refresh: `python tools/database/db_transfer.py refresh <target-db>` "
        "(regenerates database.json, README.md, unified-parameters.md, "
        "db_status.*).\n"
    )


# -- verify ---------------------------------------------------------------------


@dataclass
class VerifyReport:
    """The outcome of checking a database against an export plan."""

    database: Path
    plan_path: Path
    checked_files: int = 0
    missing: list[str] = field(default_factory=list)
    size_mismatches: list[str] = field(default_factory=list)
    sha_mismatches: list[str] = field(default_factory=list)

    @property
    def ok(self) -> bool:
        """Whether every recorded check passed."""
        return not (self.missing or self.size_mismatches or self.sha_mismatches)

    def summary(self) -> str:
        """A short human summary of the verification outcome."""
        status = "OK" if self.ok else "FAILED"
        return (
            f"verify {self.database} against {self.plan_path}: {status} — "
            f"{self.checked_files} file(s) checked, {len(self.missing)} missing, "
            f"{len(self.size_mismatches)} size mismatches, "
            f"{len(self.sha_mismatches)} sha mismatches"
        )


def verify_transfer(
    database: str | Path,
    plan_path: str | Path,
    *,
    log: Callable[[str], None] | None = say_err,
) -> VerifyReport:
    """Check every recorded file of an export plan against a database.

    Files the plan carries a sha for are hashed; the rest (extracted
    content exported without ``checksums="all"``) are checked for
    presence and size.

    Parameters
    ----------
    database : str or pathlib.Path
        The database the plan's files are checked in.
    plan_path : str or pathlib.Path
        The export plan (``transfer.json``) checked against.
    log : callable or None, optional
        Receives the progress reports; ``None`` turns the reporting off.
        The report carries every finding either way.
    """
    log = reporter(log)
    root = Path(database)
    plan = json.loads(Path(plan_path).read_text(encoding="utf-8"))
    report = VerifyReport(database=root, plan_path=Path(plan_path))
    file_entries = [file_entry for entry in plan["products"] for file_entry in entry["files"]]
    total_bytes = sum(entry["size_bytes"] for entry in file_entries)
    log(f"verifying {len(file_entries)} file(s) ({total_bytes:,} bytes) against {plan_path}")
    progress = Progress(log, "verified", "files", total=len(file_entries), total_bytes=total_bytes)
    for file_entry in file_entries:
        rel = file_entry["path"]
        path = root / rel
        report.checked_files += 1
        before = progress.size
        if not path.is_file():
            report.missing.append(rel)
            progress.finish_item(file_entry["size_bytes"], before)
            continue
        if file_entry["size_bytes"] != path.stat().st_size:
            report.size_mismatches.append(rel)
        if (
            file_entry["sha256"]
            and sha256_file(path, on_bytes=progress.advance) != file_entry["sha256"]
        ):
            report.sha_mismatches.append(rel)
        progress.finish_item(file_entry["size_bytes"], before)
    log(f"verified {len(file_entries)} file(s) in {progress.seconds} s")
    return report


# -- rsync -----------------------------------------------------------------------


def rsync_command(database: str | Path, export_dir: str | Path, destination: str) -> str:
    """The transport command for one export (assembled, not run).

    ``-r`` is spelled out: ``files.rsync`` lists product directories, and
    under ``--files-from`` ``-a`` recurses into none of them on its own.
    """
    database = Path(database)
    export_dir = Path(export_dir)
    return (
        f"rsync -ar --progress --files-from={export_dir / 'files.rsync'} {database}/ {destination}"
    )


def run_rsync(
    database: str | Path,
    export_dir: str | Path,
    destination: str,
    *,
    log: Callable[[str], None] | None = say_err,
) -> None:
    """Execute the rsync transport (the command above, run as-is).

    Parameters
    ----------
    database : str or pathlib.Path
        The database root the export is sent from.
    export_dir : str or pathlib.Path
        The export plan's directory, holding ``files.rsync``.
    destination : str
        Where rsync sends the selection (any path rsync reaches).
    log : callable or None, optional
        Called with one line per report; ``None`` turns the reporting
        off, the progress rsync prints included.
    """
    if shutil.which("rsync") is None:
        raise FileNotFoundError(
            "rsync is not on PATH; on Windows provide it through WSL or "
            "cwRsync, or use the copy channel (merge_database) instead"
        )
    database = Path(database)
    export_dir = Path(export_dir)
    command = [
        "rsync",
        "-ar",
        "--progress",
        f"--files-from={export_dir / 'files.rsync'}",
        f"{database}/",
        destination,
    ]
    log = reporter(log)
    # rsync's own --progress output is reporting too
    log(" ".join(command))
    started = time.monotonic()
    subprocess.run(command, check=True, stdout=child_stdout(log))
    log(f"rsync finished in {int(time.monotonic() - started)} s")
