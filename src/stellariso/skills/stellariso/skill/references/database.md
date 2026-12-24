# The local database

Read this file before building, completing, moving, or merging a local
database, or when choosing how much disk the build uses.

## Concept

There is no implicit cache location. A database is a directory you name
explicitly, built once from what the sources publish — MIST as complete
official packages (about 16.5 GB for the isochrone products), the
legacy Padova releases as static VizieR archive files (a few MB),
PARSEC as form-computed tables through the official CMD web form — and queried
fully offline afterwards (`database=` everywhere). Re-running the build
completes whatever is missing; already verified products are never
re-fetched or overwritten.

```python
import stellariso

stellariso.build_database("path/to/db", dry_run=True)  # the plan, with sizes
db = stellariso.build_database("path/to/db")  # build or complete
db = stellariso.open_database("path/to/db")  # read-only open
```

`build_database` keyword arguments:

- `models=` limits the build to given families (`"mist"`,
  `"padova"`, `"parsec"`); default is all families.
- `dry_run=True` reports missing parts per product and touches nothing.
- `extract=False` keeps only the official archives (the complete,
  self-contained backup): a product is extracted on first open, after
  the archive's sha256 is verified against the recorded value — the
  right mode when the disk cannot hold every package extracted at once.
- `cache=False` bypasses the database's quick-signature cache, so every
  integrity and conformance check reads the file (the
  force-full-check mode). Verification itself is never skippable: the
  default run checks every recorded sha256 and every content-based
  conformance check, serving unchanged files' answers from
  `signature_cache.json` at the database root (one `stat` per
  unchanged file; an accelerator, never an authority — deleting the
  file is always safe and forces one full re-verify). The cache keys a
  file by its path, size and mtime, never by its bytes: after moving a
  database with a copy that keeps the mtimes (`cp -a`, `tar`, `mv`
  onto another filesystem), delete `signature_cache.json` once on the
  new machine — a cache copied along would vouch for files nobody has
  read there. A rename within one filesystem and an rsync transfer
  need no such step.
- `form_pause=` seconds waited after every CMD form submission
  (default 5; the service is a small public host).

## Querying a database

```python
db.products_for("mist", "1.2")  # ProductRecord tuple
grid = db.grid("mist/1.2", label="vvcrit0.4_full_isos")  # IsochroneGrid
mist = stellariso.construct("mist/1.2", database=db, label="vvcrit0.4_full_isos")
db.describe()  # human summary
db.provenance("mist/1.2")  # full provenance object
padova = stellariso.construct("padova/1994", database=db, label="vizier_tables")
db.product("parsec/v1.2S_COLIBRI_web", label="mh_p0.0")  # one ProductRecord
parsec = stellariso.construct("parsec/v1.2S_COLIBRI_web", database=db, label="mh_p0.0")
```

`model` is `family/release` (`"mist/1.2"`, `"parsec/v2.0"`) or
`family/<collection>` — the collection directory, which for PARSEC is
the set key (`"parsec/v1.2S_COLIBRI_web"`). Both name the same
products; the collection form spares you the long chain a PARSEC
release string is (`"parsec/v1.2S +  COLIBRI S_37 + S_35 + PR16"`).
When a release or collection holds several products, `label=` picks
one (the refusal names the first labels and the count). A PARSEC set
holds one product per composition and physics variant: a grid over
several of them is built from their directories —
`construct("parsec/v1.2S_COLIBRI_web", paths=[db.root /
"parsec/v1.2S_COLIBRI_web" / "mh_p0.0", ...])` (a directory stands for
the tables under it; the compositions become the `initial_z` axis).

A product's MANIFEST records the release its files state. One that
records another release than the current design (written before a
set's release identity changed) is reported by the scan under the
product and is rewritten by the next build pass, which fetches nothing
for it; `construct` refuses the disagreement until then.

## What a database contains

- Per product: the downloaded archive, the extracted files, and a
  `MANIFEST.json` recording the exact URL, sha256, size, retrieval
  time, file-format notes, and the literature to cite.
- At the root: an inventory (`database.json`), a human `README.md`
  with format notes and citations, a snapshot of the unified-parameters
  documentation, and the two-state status report
  (`db_status.md` / `db_status.json` — each product complete or
  incomplete, part by part, measured against the declared design).
- The whole database, or any subset of its product directories, is
  portable: copy it to another machine and `open_database` works there.

## Moving and merging

```python
stellariso.merge_database("subset-db", "target-db")  # pure-copy merge channel
stellariso.refresh_database("target-db")  # regenerate root artifacts
```

`merge_database` copies selected products in through a verified
pure-copy channel (checksums compared; conflicts reported, never
overwritten silently) and forgets the target's cached answers under
every product directory it lands files in (landed copies keep the
source's mtimes), so their next scan reads them. `refresh_database`
regenerates the root inventory, README, and status report from the
products present.

A copy of the whole database carries `signature_cache.json` along:
after a copy that keeps the mtimes, delete that file on the new
machine, so its first scan reads every file (see `cache=False` under
the build keywords).

## Backup

A cold backup keeps every version of the whole database root; a
transfer moves a selection to make a database. Versioned, incremental,
over rsync alone — the repository (any rsync destination whose
directory exists: a local path, `user@host:/path/`, an rsync module)
needs nothing but rsync, and the database keeps only the version
manifests under `<db>/backup/`.

```bash
python tools/database/db_backup.py backup <db> --destination user@host:/path/backups/stellariso/
python tools/database/db_backup.py list <db> --destination ...
python tools/database/db_backup.py verify <db> --destination ... [--checksum]
python tools/database/db_backup.py restore --destination ... --target <empty-dir> [--version N]
```

```python
from stellariso.database.backup import (
    create_backup,
    push_backup,
    restore_backup,
    verify_backup,
    list_backups,
)

version = create_backup(db)  # hashed via the quick-signature cache; cache=False reads every file
push_backup(db, "user@host:/path/backups/stellariso/")  # sends only what the repository lacks
restore_backup("user@host:/path/backups/stellariso/", "restored-db", version=2)
```

- The repository holds `objects/<sha256[:2]>/<sha256>` (each file's
  bytes once, content-addressed) and `versions/vNNNNNNN/manifest.json`
  (path, size, sha256 of every backed-up file); any version restores
  from the objects its manifest names.
- A version holds every file under the root except the tools' state
  (`backup/`, `export/`, `.staging/`, `.restore-cache/`,
  `signature_cache.json`) and the logs directly under the root (`*.log`,
  `*.err`, `*.out` — a redirected output stream helps no reproduction),
  named in each manifest's `excluded`; nothing inside the product
  directories is left out, whatever its name.
- `verify` checks presence and size (a dry run of the object rsync);
  `--checksum` compares content too (rsync reads every object of the
  version on both sides). A file changed since the version was recorded —
  to another size, which both modes see, or to other bytes of the same
  size, which only `--checksum` sees — is listed as not judgeable, not as
  a repository fault; an object the repository holds at another size than
  the version recorded is a size mismatch in both modes. A restore hashes
  every object it pulls before anything lands, builds
  the tree beside the target, and renames it into place — the target
  appears complete or not at all, and must be empty or absent.
- Long-running database phases — backup `create` hashing, `push` pre-send sha256 checks and transfers, `verify --checksum` (streaming itemized progress plus 30-second heartbeats), `restore` pull/verification/placement, `scan_database`, `export --checksums all`, `verify_transfer`, `merge_database`, archive downloads, and extraction — log phase start/end lines with elapsed seconds and 30-second progress lines (including mid-file progress on multi-gigabyte files), flushed immediately. Both the library's default `log` (`stellariso.progress.say_err`) and the command-line tools report all of it on `stderr` — the progress rsync itself prints included (`stellariso.progress.child_stdout`). The tools keep `stdout` for each command's result (the digest of `db_status.py`, the markdown or JSON report under `--stdout [md|json]`, or `wrote …` under `--md-output PATH` / `--json-output PATH`; a version summary, the listing of `list`, the findings of `verify`, the assembled rsync command, the `wrote …` lines). Every tool takes `--quiet`: nothing reaches `stderr` but errors, and the command still states its outcome on `stdout`. From Python, pass `log=stellariso.progress.say` to send reporting to `stdout`, or `log=None` to turn reporting off, the progress rsync itself prints included; return values, exceptions and warnings are unchanged.
- Recording a version hashes through the database's quick-signature
  cache, the same entry a scan uses: an unchanged file costs one `stat`,
  a changed one is read and recorded for the next scan. `--no-cache` /
  `cache=False` reads every file instead; the manifest carries each
  file's sha256 alone, whichever way produced it.
- A push hashes every object it is about to send: a file rewritten
  since its version was recorded stops the push (push that version from
  the database state that recorded it).
- The repository never lists a version it cannot restore: a push syncs
  the manifests of the kept versions whose objects the repository then
  holds completely, and reports (NOTICE, exit status 1) a kept version
  whose files changed or were removed before it was ever pushed.
- A restore reads the manifest from the repository and needs nothing of
  the database: after the loss of the whole database every listed
  version restores (`--version`; the newest without it). The restored
  tree keeps that version's manifest under `<target>/backup/versions/`.
- `push_backup` returns a `BackupPushReport` (`version`, `objects_sent`,
  `unrestorable`).

The export/rsync/verify machinery (`tools/database/db_transfer.py` — export
plans with per-file checksums, an assembled rsync command, receiving-
side verification, manifest-schema upgrades), the status CLI
(`tools/database/db_status.py`), and the backup CLI
(`tools/database/db_backup.py`) ship with the repository checkout, not
with the installed package; in an installed-package context use the
Python API above (the backup functions live in
`stellariso.database.backup`).
