"""Backup: versioned cold backups of a database over rsync alone.

A backup repository is a directory any rsync can reach — a local path,
``user@host:/path/``, an rsync module — holding two append-only parts:

- ``objects/``: the data, content-addressed. Every file's bytes are stored
  once under ``objects/<sha256[:2]>/<sha256>``; a file that never changes is
  never sent twice, and two files with the same bytes share one object.
- ``versions/vNNNNNNN/manifest.json``: one complete listing of the database
  per backup — the path, size and sha256 of every file — so any version
  restores from the objects alone, whatever later versions added.

Nothing on the receiving side but rsync is needed. A push is a dry run of
the object rsync (which names the objects the repository lacks), a hash of
exactly those staged objects against their names, the object rsync itself
(with ``--size-only``, so that an object already present is skipped and a
truncated one repaired), and the sync of every version manifest; a
verification is the dry run alone (by size; on request by checksum,
which reads every object on both sides), and a restore pulls the objects
one version references through ``--files-from``, checks each against its
own name, and puts the tree in place. The sending side keeps only the manifests
under ``<db>/backup/`` and stages one version's objects as hard links into
the database, so a backup costs no local space beyond the manifest. The
tool state inside the database (``backup/``, ``export/``, ``.staging``,
``.restore-cache``), the signature cache and the logs a run leaves directly
under the root (``.log``, ``.err``, ``.out``) are not backed up and are
named in every manifest; nothing inside the product directories is ever
left out.

Invariants:

1. Objects are immutable and true: a push never rewrites an object of the
   right size, never stores one whose staged bytes do not hash to its name
   (a file rewritten since its version was recorded stops the push), and
   never rewrites a version's manifest.
2. A restore verifies every object against its sha256 before any file is
   put in place, and never writes into a non-empty target.
3. Every byte of the backup is a verbatim copy of a database file; the
   manifest records nothing else about the database — a restored tree is
   the database as it was, root artifacts included, logs aside.
"""

from __future__ import annotations

from collections import Counter
from collections.abc import Callable
from dataclasses import dataclass, field
import json
import os
from pathlib import Path
import re
import shutil
import socket
import subprocess
import tempfile

from stellariso._version import __version__
from stellariso.database.manifest import utc_now_iso
from stellariso.database.signature_cache import SIGNATURE_CACHE_NAME, SignatureCache, active_cache
from stellariso.exceptions import DataIntegrityError
from stellariso.integrity import sha256_file

__all__ = [
    "BackupVerifyReport",
    "BackupVersion",
    "RestoreReport",
    "create_backup",
    "latest_version",
    "list_backups",
    "push_backup",
    "remote_versions",
    "restore_backup",
    "verify_backup",
]

FORMAT = "stellariso-backup/1"
_VERSION_DIR = re.compile(r"v(\d{7})$")
_SHA256 = re.compile(r"[0-9a-f]{64}")
#: the backup's own state, the transfer plans and the merge staging inside
#: the database root — tool state, never data
_EXCLUDED_TOP = ("backup", "export", ".staging", ".restore-cache")
#: a cache the first scan regenerates
_EXCLUDED_FILES = (SIGNATURE_CACHE_NAME,)
#: a redirected output stream of a run, directly under the root: it helps
#: no reproduction. Anchored to the root on purpose — a product file is
#: never left out whatever its name
_LOG_SUFFIXES = (".log", ".err", ".out")
_CHUNK = 1 << 22


# -- small pieces -----------------------------------------------------------------


def _rsync() -> str:
    if shutil.which("rsync") is None:
        raise FileNotFoundError("rsync is not on PATH; the backup channel needs it on both ends")
    return "rsync"


def _run(command: list[str], *, log: Callable[[str], None]) -> subprocess.CompletedProcess:
    log(" ".join(command))
    return subprocess.run(command, check=True, capture_output=True, text=True)


def _destination(destination: str) -> str:
    """A repository path with exactly one trailing slash."""
    return destination.rstrip("/") + "/"


def _state_root(database: str | Path) -> Path:
    return Path(database) / "backup"


def _versions_root(database: str | Path) -> Path:
    return _state_root(database) / "versions"


def _version_name(version: int) -> str:
    return f"v{version:07d}"


def _object_rel(sha256: str) -> str:
    """An object's path inside ``objects/`` (the rsync ``--files-from`` form)."""
    return f"{sha256[:2]}/{sha256}"


def _object_path(sha256: str) -> Path:
    return Path("objects") / _object_rel(sha256)


def _read_manifest(path: Path) -> dict:
    manifest = json.loads(path.read_text(encoding="utf-8"))
    if manifest.get("format") != FORMAT:
        raise DataIntegrityError(f"{path}: format {manifest.get('format')!r} is not {FORMAT!r}")
    return manifest


def _tree_paths(manifest: dict) -> list[tuple[str, str, int]]:
    """(sha256, path, size) of a manifest's files, every path confined to the
    tree the restore writes (a manifest is data read back from a repository)."""
    entries = []
    for entry in manifest["files"]:
        sha, rel = entry["sha256"], entry["path"]
        if (
            not _SHA256.fullmatch(sha)
            or rel.startswith("/")
            or ".." in rel.split("/")
            or "\\" in rel
        ):
            raise DataIntegrityError(
                f"version {manifest['version']}: malformed manifest entry {entry!r}"
            )
        entries.append((sha, rel, entry["size_bytes"]))
    return entries


def local_versions(database: str | Path) -> list[int]:
    """Version numbers whose manifest is kept under ``<db>/backup/``."""
    root = _versions_root(database)
    if not root.is_dir():
        return []
    found = []
    for child in root.iterdir():
        match = _VERSION_DIR.match(child.name)
        if match and (child / "manifest.json").is_file():
            found.append(int(match.group(1)))
    return sorted(found)


def latest_version(database: str | Path) -> int | None:
    """The newest version kept locally, or None."""
    versions = local_versions(database)
    return versions[-1] if versions else None


def read_local_manifest(database: str | Path, version: int) -> dict:
    return _read_manifest(_versions_root(database) / _version_name(version) / "manifest.json")


# -- the repository as seen from here ----------------------------------------------


def _repository_reachable(destination: str, *, log: Callable[[str], None]) -> bool:
    """True when rsync can list the repository root."""
    result = subprocess.run(
        [_rsync(), "--list-only", _destination(destination)],
        capture_output=True,
        text=True,
        check=False,
    )
    if result.returncode == 0:
        return True
    log(f"rsync could not list {destination}: {result.stderr.strip()}")
    return False


def remote_versions(destination: str, *, log: Callable[[str], None] = print) -> list[int]:
    """Version numbers whose manifest the repository holds."""
    dest = _destination(destination)
    if not _repository_reachable(dest, log=log):
        raise NotADirectoryError(
            f"{destination} is not reachable by rsync; a new repository directory has to be "
            "created first"
        )
    result = subprocess.run(
        [_rsync(), "-r", "--list-only", f"{dest}versions/"],
        capture_output=True,
        text=True,
        check=False,
    )
    if result.returncode != 0:
        if result.returncode == 23 and "No such file or directory" in result.stderr:
            return []  # a repository without a versions/ yet
        # anything else (a dropped connection, permissions) is not "no versions"
        raise RuntimeError(
            f"rsync could not list {dest}versions/ (exit {result.returncode}): "
            f"{result.stderr.strip()}"
        )
    found = []
    for line in result.stdout.splitlines():
        name = line.split()[-1] if line.split() else ""
        match = re.match(r"v(\d{7})/manifest\.json$", name)
        if match:
            found.append(int(match.group(1)))
    return sorted(set(found))


def remote_manifests(
    destination: str, versions: list[int], *, log: Callable[[str], None] = print
) -> dict[int, dict]:
    """The manifests of the given versions, fetched from the repository with
    one rsync (every manifest is small; one connection serves them all)."""
    if not versions:
        return {}
    dest = _destination(destination)
    with tempfile.TemporaryDirectory(prefix="stellariso-backup-") as tmp:
        target = Path(tmp) / "versions"
        _run([_rsync(), "-a", f"{dest}versions/", f"{target}/"], log=log)
        return {
            number: _read_manifest(target / _version_name(number) / "manifest.json")
            for number in versions
        }


# -- create -------------------------------------------------------------------------


@dataclass
class BackupVersion:
    """One version: its manifest and how it differs from its parent."""

    number: int
    manifest_path: Path | None
    manifest: dict

    @property
    def version(self) -> int:
        """The version number."""
        return self.number

    def summary(self) -> str:
        """A short human summary of the version and its change against its parent."""
        m = self.manifest
        line = (
            f"version {self.number} of {m['source']['database']}: "
            f"{m['totals']['files']} files, {m['totals']['bytes']:,} bytes, "
            f"{m['totals']['objects']} objects, hashed by {m['hashing']}"
        )
        changes = m.get("changes")
        if changes is None:
            return line + " (no parent)"
        return line + (
            f"; vs version {m['parent']}: {changes['added']} added, "
            f"{changes['removed']} removed, {changes['modified']} modified, "
            f"{changes['unchanged']} unchanged ({changes['bytes_changed']:,} bytes to send)"
        )


def _scan(
    root: Path, *, cache: SignatureCache | None, log: Callable[[str], None]
) -> tuple[list[dict], list[str], int]:
    """Every backed-up file with its sha256 — through ``cache`` when one
    is given, by a full read otherwise; the skipped entries; bytes seen."""
    files: list[dict] = []
    skipped: list[str] = []
    total = 0
    for path in sorted(root.rglob("*")):
        rel = path.relative_to(root)
        if rel.parts[0] in _EXCLUDED_TOP:
            continue
        if path.is_symlink() and not path.is_file():
            skipped.append(f"{rel.as_posix()} (symlink)")
            continue
        if not path.is_file():
            continue
        if rel.as_posix() in _EXCLUDED_FILES or path.name in _EXCLUDED_FILES:
            skipped.append(f"{rel.as_posix()} (cache)")
            continue
        if len(rel.parts) == 1 and path.suffix in _LOG_SUFFIXES:
            skipped.append(f"{rel.as_posix()} (log)")
            continue
        size = path.stat().st_size
        digest = cache.sha256(path) if cache is not None else sha256_file(path, chunk_size=_CHUNK)
        files.append({"path": rel.as_posix(), "size_bytes": size, "sha256": digest})
        total += size
    log(f"hashed {len(files)} files, {total:,} bytes, under {root}")
    return files, skipped, total


def _changes(files: list[dict], parent: dict | None) -> dict | None:
    if parent is None:
        return None
    before = {f["path"]: f for f in parent["files"]}
    after = {f["path"]: f for f in files}
    added = [p for p in after if p not in before]
    removed = [p for p in before if p not in after]
    modified = [p for p in after if p in before and before[p]["sha256"] != after[p]["sha256"]]
    return {
        "added": len(added),
        "removed": len(removed),
        "modified": len(modified),
        "unchanged": len(after) - len(added) - len(modified),
        "bytes_changed": sum(after[p]["size_bytes"] for p in added + modified),
        "paths_added": sorted(added),
        "paths_removed": sorted(removed),
        "paths_modified": sorted(modified),
    }


def create_backup(
    database: str | Path,
    *,
    destination: str | None = None,
    dry_run: bool = False,
    cache: bool | SignatureCache = True,
    log: Callable[[str], None] = print,
) -> BackupVersion:
    """Record one version: hash every file, write its manifest under
    ``<db>/backup/versions/``, and (unless ``dry_run``) nothing else.

    The hashing goes through the same entry every scan of the database
    uses: ``cache=True`` (the default) serves each file's sha256 from the
    database's quick-signature cache
    (:mod:`stellariso.database.signature_cache`) — one ``stat`` for a file
    unchanged since it was last hashed, a full read otherwise — and
    records what it computes for the next scan; the manifest states under
    ``hashing`` which mode produced its digests. ``cache=False`` reads
    every file. A dry run never writes the cache file.

    The version number is one past the newest manifest held locally and,
    when ``destination`` is given, in the repository (checked for
    reachability before anything is read). Nothing is sent here;
    ``push_backup`` does that.
    """
    root = Path(database)
    if not root.is_dir():
        raise NotADirectoryError(f"{root} is not a database directory")
    remote = remote_versions(destination, log=log) if destination is not None else []
    active, own = active_cache(root, cache, writable=not dry_run)
    files, skipped, total = _scan(root, cache=active, log=log)
    parent_number = latest_version(root)
    parent = read_local_manifest(root, parent_number) if parent_number is not None else None
    number = max((parent_number or 0) + 1, (max(remote, default=0)) + 1)
    shas = {f["sha256"] for f in files}
    manifest = {
        "format": FORMAT,
        "version": number,
        "created_at": utc_now_iso(),
        "source": {
            "database": str(root),
            "host": socket.gethostname(),
            "stellariso_version": __version__,
        },
        "parent": parent_number,
        "hashing": "quick-signature cache" if active is not None else "full read",
        "excluded": [f"{name}/" for name in _EXCLUDED_TOP]
        + list(_EXCLUDED_FILES)
        + [f"/*{suffix}" for suffix in _LOG_SUFFIXES],
        "skipped": skipped,
        "changes": _changes(files, parent),
        "totals": {
            "files": len(files),
            "bytes": total,
            "objects": len(shas),
        },
        "files": files,
    }
    path = None
    if not dry_run:
        path = _versions_root(root) / _version_name(number) / "manifest.json"
        if path.exists():
            raise FileExistsError(f"{path} already exists; a version is never rewritten")
        path.parent.mkdir(parents=True, exist_ok=True)
        with open(path, "w", encoding="utf-8", newline="\n") as fh:
            fh.write(json.dumps(manifest, indent=1, ensure_ascii=True) + "\n")
        log(f"wrote {path}")
    if own is not None:
        own.save_if_dirty()
    return BackupVersion(number=number, manifest_path=path, manifest=manifest)


# -- objects ------------------------------------------------------------------------


def _stage_objects(
    database: str | Path, manifest: dict, staging: Path, *, log: Callable[[str], None]
) -> None:
    """Hard-link every object the version references into ``staging/objects``
    (a copy where the filesystem refuses the link), so one rsync sends them."""
    root = Path(database)
    objects = staging / "objects"
    objects.mkdir(parents=True, exist_ok=True)
    linked = copied = 0
    seen: set[str] = set()
    for entry in manifest["files"]:
        sha = entry["sha256"]
        if sha in seen:
            continue
        seen.add(sha)
        target = staging / _object_path(sha)
        target.parent.mkdir(parents=True, exist_ok=True)
        try:
            os.link(root / entry["path"], target)
            linked += 1
        except OSError:
            shutil.copyfile(root / entry["path"], target)
            copied += 1
    log(f"staged {linked} object(s) by hard link, {copied} by copy, under {staging}")


def _clean_staging(database: str | Path) -> Path:
    staging = _state_root(database) / ".staging"
    if staging.exists():
        shutil.rmtree(staging)
    staging.mkdir(parents=True)
    return staging


def _object_rsync(
    staging: Path,
    destination: str,
    *,
    dry_run: bool,
    log: Callable[[str], None],
    checksum: bool = False,
) -> list[str]:
    """The object rsync: a real push (progress shown) or a dry run whose
    itemized output names every object missing or of a different size —
    or, with ``checksum``, of different content (rsync then compares
    whole-file checksums, which reads every object on both sides)."""
    command = [
        _rsync(),
        "-a",
        *(["-c"] if checksum else ["--size-only"]),
        *(["-n", "-i"] if dry_run else ["--info=progress2"]),
        f"{staging / 'objects'}/",
        f"{_destination(destination)}objects/",
    ]
    log(" ".join(command))
    if not dry_run:
        subprocess.run(command, check=True)
        return []
    result = subprocess.run(command, check=False, capture_output=True, text=True)
    if result.returncode != 0:
        raise RuntimeError(f"rsync failed ({result.returncode}): {result.stderr.strip()}")
    return [line for line in result.stdout.splitlines() if line.startswith(">f")]


# -- push ---------------------------------------------------------------------------


def _check_pending(
    manifest: dict,
    staging: Path,
    pending: list[str],
    *,
    number: int,
    database: Path,
    log: Callable[[str], None],
) -> None:
    """Hash every object the push is about to send and refuse one whose
    staged bytes are not what its name says: the objects are links to the
    database's files as they are now, and a file rewritten since the version
    was recorded would otherwise be stored under the hash of its former
    content — an object no restore could ever accept."""
    if not pending:
        return
    first_path: dict[str, str] = {}
    for entry in manifest["files"]:
        first_path.setdefault(entry["sha256"], entry["path"])
    stale = []
    for name in pending:
        sha = name.split("/")[-1]
        if sha256_file(staging / "objects" / name, chunk_size=_CHUNK) != sha:
            stale.append(first_path[sha])
    if stale:
        raise DataIntegrityError(
            f"version {number} cannot be pushed from {database}: "
            f"{len(stale)} file(s) it recorded changed since (first: "
            f"{', '.join(stale[:5])}), so their recorded bytes are no longer in "
            "this database; push a version from the database state that recorded it"
        )
    log(f"checked {len(pending)} object(s) to send against their sha256")


def push_backup(
    database: str | Path,
    destination: str,
    *,
    version: int | None = None,
    log: Callable[[str], None] = print,
) -> int:
    """Send one version's objects and every kept manifest to the repository.

    Objects already there of the right size are not sent again; one of a
    different size is re-sent (a truncated object is repaired, since an
    object's name is its content's hash). Every object that will be sent is
    hashed first: a file that changed since the version was recorded makes
    the push fail before anything is written. A version the repository
    already holds under that number with another manifest — another
    database's — is refused rather than overwritten. The version number is
    returned.
    """
    root = Path(database)
    number = version if version is not None else latest_version(root)
    if number is None:
        raise FileNotFoundError(f"{root} keeps no backup version; create one first")
    manifest = read_local_manifest(root, number)
    dest = _destination(destination)
    # never rewrite a manifest the repository already holds
    if (
        number in remote_versions(dest, log=log)
        and remote_manifests(dest, [number], log=lambda _: None)[number] != manifest
    ):
        raise FileExistsError(
            f"version {number} in {destination} is another database's (its manifest "
            "differs); record this version with --destination so its number continues "
            "the repository's sequence"
        )
    staging = _clean_staging(root)
    try:
        _stage_objects(root, manifest, staging, log=log)
        pending = [
            line.split()[-1] for line in _object_rsync(staging, destination, dry_run=True, log=log)
        ]
        _check_pending(manifest, staging, pending, number=number, database=root, log=log)
        _object_rsync(staging, destination, dry_run=False, log=log)
    finally:
        shutil.rmtree(staging, ignore_errors=True)
    _run(
        [
            _rsync(),
            "-a",
            f"{_versions_root(root)}/",
            f"{_destination(destination)}versions/",
        ],
        log=log,
    )
    log(f"pushed version {number} to {destination}")
    return number


# -- verify -------------------------------------------------------------------------


@dataclass
class BackupVerifyReport:
    """The outcome of checking a version against the repository; object
    paths are relative to the repository's ``objects/``, paths under
    ``changed_locally`` to the database root."""

    version: int
    destination: str
    objects: int = 0
    missing: list[str] = field(default_factory=list)
    size_mismatches: list[str] = field(default_factory=list)
    checksum_mismatches: list[str] = field(default_factory=list)
    changed_locally: list[str] = field(default_factory=list)
    by_checksum: bool = False
    manifest_present: bool = True

    @property
    def ok(self) -> bool:
        """Whether the repository holds the whole version, every object
        judged."""
        return self.manifest_present and not (
            self.missing or self.size_mismatches or self.checksum_mismatches or self.changed_locally
        )

    def summary(self) -> str:
        """A short human summary of the verification outcome."""
        status = "OK" if self.ok else "FAILED"
        text = (
            f"verify version {self.version} against {self.destination}: {status} — "
            f"{self.objects} object(s) checked{' by checksum' if self.by_checksum else ' by size'}, "
            f"{len(self.missing)} missing, "
            f"{len(self.size_mismatches)} size mismatches"
        )
        if self.by_checksum:
            text += (
                f", {len(self.checksum_mismatches)} checksum mismatches, "
                f"{len(self.changed_locally)} not judgeable (the database's copy "
                "changed since the version was recorded)"
            )
        if not self.manifest_present:
            text += "; the version's manifest is not in the repository"
        return text


def verify_backup(
    database: str | Path,
    destination: str,
    *,
    version: int | None = None,
    checksum: bool = False,
    log: Callable[[str], None] = print,
) -> BackupVerifyReport:
    """Check that the repository holds every object of one version, and
    the version's manifest.

    By default every object must be present at the right size (a dry run
    of the object rsync; a restore is what checks content). With
    ``checksum`` the dry run compares whole-file checksums instead — it
    reads every object of the version on both sides — and an object the
    repository holds with other bytes than the recorded sha256 is
    reported under ``checksum_mismatches``. The staged objects are links
    to the database's files as they are now, so an object whose local
    file was rewritten since the version was recorded can be judged
    against nothing: it is reported under ``changed_locally`` and fails
    the verification without being charged to the repository.
    """
    root = Path(database)
    number = version if version is not None else latest_version(root)
    if number is None:
        raise FileNotFoundError(f"{root} keeps no backup version; create one first")
    manifest = read_local_manifest(root, number)
    report = BackupVerifyReport(version=number, destination=destination, by_checksum=checksum)
    report.manifest_present = number in remote_versions(destination, log=log)
    staging = _clean_staging(root)
    try:
        _stage_objects(root, manifest, staging, log=log)
        report.objects = len({f["sha256"] for f in manifest["files"]})
        lines = _object_rsync(staging, destination, dry_run=True, log=log, checksum=checksum)
        for line in lines:
            flags, name = line.split(maxsplit=1)
            flags = flags[2:]  # past ">f": c checksum, s size, + absent
            if set(flags) == {"+"}:
                report.missing.append(name)
            elif "s" in flags:
                report.size_mismatches.append(name)
            elif sha256_file(staging / "objects" / name, chunk_size=_CHUNK) == name.split("/")[-1]:
                report.checksum_mismatches.append(name)
            else:
                sha = name.split("/")[-1]
                report.changed_locally.append(
                    next(f["path"] for f in manifest["files"] if f["sha256"] == sha)
                )
    finally:
        shutil.rmtree(staging, ignore_errors=True)
    log(report.summary())
    return report


# -- restore ------------------------------------------------------------------------


@dataclass
class RestoreReport:
    """What one restore put in place."""

    version: int
    target: Path
    files: int = 0
    bytes: int = 0
    moved: int = 0
    copied: int = 0

    def summary(self) -> str:
        """A short human summary of the restore."""
        return (
            f"restored version {self.version} to {self.target}: {self.files} files, "
            f"{self.bytes:,} bytes ({self.moved} objects moved into place, {self.copied} copied)"
        )


def restore_backup(
    destination: str,
    target: str | Path,
    *,
    version: int | None = None,
    keep_cache: bool = False,
    log: Callable[[str], None] = print,
) -> RestoreReport:
    """Rebuild one version's tree under ``target`` from the repository.

    The manifest is fetched, the objects it references are pulled with
    ``--files-from``, every object is hashed against its name, and only
    then are files put in place — moved out of the pull cache beside the
    tree (one copy of the bytes), or copied when ``keep_cache`` keeps the
    cache (then under ``<target>/.restore-cache``) for a later restore.
    The tree is built in a staging directory beside the target and renamed
    into place at the end, so a failed restore leaves no target behind.
    The target must be empty or absent.
    """
    dest = _destination(destination)
    number = version if version is not None else (max(remote_versions(dest, log=log), default=0))
    if number == 0:
        raise FileNotFoundError(f"{destination} holds no version")
    root = Path(target)
    if root.exists() and any(root.iterdir()):
        raise FileExistsError(f"{root} is not empty; a restore never overwrites")
    # the tree is built beside the target and renamed into place at the end,
    # so the target appears complete or not at all; a leftover of an
    # interrupted restore is swept here
    staging = root.parent / f".{root.name}.restoring"
    if staging.exists():
        shutil.rmtree(staging)
    staging.mkdir(parents=True)
    try:
        report = _restore_into(dest, number, staging, keep_cache=keep_cache, log=log)
        if root.exists():
            root.rmdir()  # empty: checked above
        os.replace(staging, root)
    except BaseException:
        shutil.rmtree(staging, ignore_errors=True)
        raise
    report.target = root
    log(report.summary())
    return report


def _restore_into(
    dest: str, number: int, root: Path, *, keep_cache: bool, log: Callable[[str], None]
) -> RestoreReport:
    """Pull one version's manifest and objects under ``root``, verify, and
    put the files in place; ``root/.restore-cache`` is the pull cache."""
    cache = root / ".restore-cache"
    cache.mkdir()
    _run(
        [
            _rsync(),
            "-a",
            f"{dest}versions/{_version_name(number)}/",
            f"{cache / _version_name(number)}/",
        ],
        log=log,
    )
    manifest = _read_manifest(cache / _version_name(number) / "manifest.json")
    files = _tree_paths(manifest)
    objects = sorted({sha for sha, _, _ in files})
    listing = cache / "objects.txt"
    listing.write_text("".join(f"{_object_rel(sha)}\n" for sha in objects), encoding="utf-8")
    _run(
        [_rsync(), "-a", f"--files-from={listing}", f"{dest}objects/", f"{cache / 'objects'}/"],
        log=log,
    )

    bad = []
    for sha in objects:
        pulled = cache / _object_path(sha)
        if not pulled.is_file() or sha256_file(pulled, chunk_size=_CHUNK) != sha:
            bad.append(sha)
    if bad:
        raise DataIntegrityError(
            f"{len(bad)} object(s) of version {number} are missing or fail their sha256 in "
            f"{dest} (first: {bad[0]}); nothing was restored"
        )

    report = RestoreReport(version=number, target=root)
    # an object shared by several files is copied for every use but its last,
    # which moves it out of the cache
    remaining = Counter(sha for sha, _, _ in files)
    for sha, rel, size in files:
        source = cache / _object_path(sha)
        final = root / rel
        final.parent.mkdir(parents=True, exist_ok=True)
        remaining[sha] -= 1
        if keep_cache or remaining[sha] > 0:
            shutil.copyfile(source, final)
            report.copied += 1
        else:
            os.replace(source, final)
            report.moved += 1
        report.files += 1
        report.bytes += size
    if not keep_cache:
        shutil.rmtree(cache)
    return report


# -- list ---------------------------------------------------------------------------


def list_backups(
    database: str | Path | None = None,
    destination: str | None = None,
    *,
    log: Callable[[str], None] = print,
) -> str:
    """A human listing of the versions kept locally and in the repository."""
    lines = []
    if database is not None:
        numbers = local_versions(database)
        lines.append(f"{database}: {len(numbers)} version(s) kept locally")
        lines.extend(
            "  " + BackupVersion(number, None, read_local_manifest(database, number)).summary()
            for number in numbers
        )
    if destination is not None:
        numbers = remote_versions(destination, log=log)
        lines.append(f"{destination}: {len(numbers)} version(s)")
        manifests = remote_manifests(destination, numbers, log=lambda _: None)
        lines.extend(
            "  " + BackupVersion(number, None, manifests[number]).summary() for number in numbers
        )
    return "\n".join(lines)
