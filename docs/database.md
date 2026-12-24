# Database management

A stellariso database is one directory the user chooses and passes explicitly (`database=...`): no environment variable, no implicit location, no cache semantics. Built once by `build_database`, queried fully offline by `open_database`. Every product directory is self-contained (data files + acquisition records + a v2 MANIFEST, relative paths only), so the whole database — or any subset of its product directories — copies to another machine and opens there.

This page expands the whole management machinery: the concepts, the two-state model, the MANIFEST schema, and every operation (build, status, refresh, merge, export, verify, upgrade, backup). The PARSEC family's own design data is expanded in [parsec/blueprint.md](parsec/blueprint.md); the package families' release catalogs (MIST, Padova) live at `models/<family>/catalog.json`.

```mermaid
flowchart TB
    subgraph A["family specialization (models/&lt;family&gt;)"]
        MA["mist/design.py<br/>(catalog = the design)"]
        PA["parsec/design.py<br/>(+ blueprint.py design data)"]
        DO["padova/design.py<br/>(catalog = the design)"]
    end
    subgraph C["family-agnostic core (stellariso/database/)"]
        D["design.py — designs, parts, verdicts,<br/>FamilyAdapter, selection criteria"]
        S["scan.py — two-state scanner,<br/>db_status reports"]
        B["build.py — the acquisition loop"]
        T["transfer.py — merge / export / verify / rsync"]
        K["backup.py — versioned cold backups<br/>over rsync alone"]
        M["manifest.py — v2 read/write,<br/>legacy bridge, upgrade"]
        I["inventory.py — root artifacts,<br/>refresh_database"]
    end
    NET["upstream (published packages ·<br/>scientific archives · CMD form)"]
    MA --> D
    PA --> D
    DO --> D
    D --> S
    D --> B
    D --> T
    B -->|fetch_part| NET
    B --> M
    S --> M
    S --> R1["db_status.md / db_status.json"]
    T --> R2["export/&lt;name&gt;/ transfer.json<br/>files.rsync / files.txt / README.md"]
    K --> R3["backup repository (rsync destination):<br/>objects/&lt;sha256&gt; · versions/vNNNNNNN/manifest.json"]
    K --> R4["&lt;db&gt;/backup/versions/vNNNNNNN/<br/>manifest.json (the local copy)"]
    B --> I
    T --> I
```

## Concepts

Seven concepts; the first four are data, the last three are operations:

| Concept | Definition | Unit role |
|---|---|---|
| **Product** | one directory `<family>/<collection>/<label>/`, self-contained | storage, identity, merge, and export unit |
| **Part** | one acquisition unit inside a product (an archive, or one form table) with its optional record | fetch, verify, and verdict unit |
| **Design** | a source's declared complete target: every product that should exist × its designed parts | the authority the database is measured against |
| **Family adapter** | one source's implementation of the generic protocol (enumerate designs, map a directory, judge a part, fetch a part) | the only family-specific code |
| **Scanner** | classifies every product part by part against the design, two states out | read-only, pure local I/O |
| **Builder** | fetches each missing part of each clean committed product, through the adapter | the only write path into a database |
| **Transfer** | merge (database ← database), export (selection → plan), verify, transport | moves products between machines |

`<collection>` is the directory second level: the release for package families (MIST `1.2`), the set key for form families (PARSEC `v1.2S_COLIBRI_web`). The manifest identity triple is `(family, release, label)`; for PARSEC the release string is the model-spec release, distinct from the set key.

**Addressing a product.** `Database.product(model, label=)` selects one product and `Database.grid`, `Database.provenance` and `construct(..., database=)` go through it; `Database.products_for(family, release)` lists. The `model` is `family/release` (`"mist/1.2"`, `"parsec/v2.0"`) or `family/<collection>` (`"parsec/v1.2S_COLIBRI_web"`): both name the same products, and the collection form is the one to use where a family's release strings are long or were ever absent — PARSEC's are its file headers' echo, a whole COLIBRI chain for the web set. A release or collection that publishes several products (rotation sets, compositions) needs `label=` to pick one; without it the choice must be unique, and the refusal names the first labels and the count. A grid over several products of one release is built from their directories (`construct(model, paths=[...])`; `open_grid` and `IsochroneGrid.from_paths` expand a directory to the files the family reads under it), and `open_grid` takes the collection form of the model too. `ProductRecord.collection` is the collection directory of a product.

## The two-state model

A product is **complete** exactly when every designed part is `ok`; otherwise it is **incomplete**. The finer outcomes live in per-part verdicts, never in product-level status names:

| Part verdict | meaning |
|---|---|
| `ok` | present and conforming (may carry non-blocking warnings — an intact MIST archive whose size deviates from the catalog) |
| `missing` | nothing archived for the part |
| `nonconforming` | data present but off-design — sha mismatch against the recorded checksum, a payload that is not the designed submission, a wrong isochrone count, an unreadable acquisition record |

Remaining work is reported in two deliberately separate lists: **missing parts of clean products** are the builder's automatic plan; **products needing review** (any nonconforming part, or a directory at a designed path that maps elsewhere) are never auto-completed — whether such data is re-fetched is a human decision, so the report lists them with reasons instead of folding them into the automatic count.

## Invariants

1. Archived data is never overwritten and never deleted; the builder and the merger only add what is missing.
2. A product holding any nonconforming part is never auto-completed, on either side of a merge — a checksum proves integrity, not design membership.
3. A conflicting part (both sides archived, shas disagree) is never resolved automatically; both values are recorded and a human decides.
4. Root-level derived artifacts (`database.json`, `README.md`, the `unified-parameters.md` snapshot, `db_status.*`) are regenerated from the product directories, never copied between machines and never merged.
5. No cross-product mutable state: every operation proceeds product by product, order-independent.

## The MANIFEST

Every product directory carries one `MANIFEST.json` in schema `stellariso-manifest/2`:

```json
{
  "schema": "stellariso-manifest/2",
  "family": "parsec",
  "release": "v1.2S +  COLIBRI S_37 + S_35 + PR16",
  "label": "mh_p0.0",
  "kind": "cmd_form_isochrones",
  "source_class": "official_computed",
  "note": "...",
  "format": "cmd_table_3_9",
  "references": ["..."],
  "parts": {
    "log":    {"file": "output.dat", "sha256": "...", "size_bytes": 1,
               "n_data_rows": 177, "retrieved_at": "...",
               "record": "output.dat.record.json", "url": "..."},
    "linear": {"file": "output_linear.dat", "sha256": "...", "size_bytes": 1,
               "n_data_rows": 40, "retrieved_at": "...",
               "record": "output_linear.dat.record.json", "url": "..."}
  },
  "family_section": {"module": "...", "set": "...", "axes": {"...": "..."},
                     "age_grids": {"...": "..."}}
}
```

- `parts` maps each designed part to its archive facts. Package products have a single `archive` part; form products have `log` and `linear` parts. A manually registered product's parts are its files, checksummed at registration.
- `family_section` carries the family's own design pin (PARSEC: the blueprint cell identity — axes and age grids); it is absent when the family has none (MIST).
- Package products additionally carry `extracted` / `n_data_files` — **local materialization state, not parts**: the archive is the acquired unit, always kept beside any extraction (it is the true original data), and extraction on demand never affects completeness. Archives-only databases (`build_database(..., extract=False)`) are fully supported; `Database.grid` extracts on first open, verifying the archive's recorded sha256 first.

**Reading is version-tolerant, writing is not.** The read side (`stellariso.database.manifest`) accepts the historical shapes too — the run-4 package product (flat top-level `sha256` describing the archive), the run-4 form product (the same flat keys describing the log table), and the blueprint form product (a `blueprint` section whose `parts` map supersedes the flat keys) — and returns a v2-shaped view, so old database copies and backups open without any prior conversion. Every write path goes through one function that stamps the current schema; no code can persist a legacy shape.

**Upgrading a whole database.** `tools/database/db_transfer.py migrate-manifests <db>` (dry run by default, `--apply` to write) rewrites every product MANIFEST to clean v2 in one pass: one atomic rewrite per product, archived data files untouched. A manifest whose information cannot be carried over losslessly — an unknown schema from a newer stellariso, a missing identity, flat keys contradicting the blueprint parts — is reported with its reasons and left exactly as it was; the read bridge keeps it usable, and the disposition stays with the database owner.

## Operations

### Build

```python
db = stellariso.build_database("path/to/database")  # complete what is missing
stellariso.build_database("path/to/database", dry_run=True)  # the plan, nothing written
```

```bash
python tools/database/build_database.py <db> [--dry-run] [--families padova ...]
```

One loop serves every family. It scans first, then per product: needs-review products are skipped with a NOTICE; every missing part of a clean product is fetched through its family adapter (an archive download, or one form submission with a polite pause between submissions); the MANIFEST is rewritten as clean v2 (kept parts carry over untouched). Verified parts are never re-acquired — a form job is server-side compute, and a re-run only completes what is missing. A complete product whose MANIFEST records another release than the current design (the release identity of a set changed after the manifest was written) gets its MANIFEST rewritten from the design and fetches nothing; the scan reports such a manifest under the product (`db_status`), and the dry run lists it. `models=` limits the build to given families; `session=` supplies the HTTP session; `cache=False` bypasses the quick-signature cache so every check reads the file (the force-full-check mode); `extract=False` keeps only the official archives.

**Sources and fallback.** A family whose files exist on several hosts declares them in its release catalog as an ordered list — a default base and fallback bases — and its adapter tries each file on them in that order until one delivers it; a host that failed earlier in the process is tried last from then on. The hosts are peers: the order says which is asked first, never which is more authoritative, and a file served by a later host raises no warning. The build does not assume the hosts serve identical bytes (an upstream re-release can differ, or differ on one mirror only): the URL that served each file is what its MANIFEST records, the file's own sha256 is the integrity anchor, and the release catalog's verified sha256 acts as a tripwire that warns when a fetched file hashes differently. For the legacy Padova products the order is the ADAC mirror, the canonical cdsarc host, China-VO, IUCAA, INASAN (the host list is recorded in [data-sources.md](data-sources.md)).

*Upstream identity.* The database identifies a product by its release and does not version it by the host that served it: two databases holding byte-different copies of the "same" product are both complete. Which host served which bytes is in each MANIFEST — the per-file `url` beside the file's own sha256 — and the release catalog's verified sha256 is what surfaces a difference between hosts.

### Verification and the quick-signature cache

Every scan verifies every recorded quantity: each present part's sha256 against its MANIFEST record, and every content-based conformance check the family declares (for PARSEC, the isochrone block counts come from a full decompressed line scan of the table). Nothing about the verification can be switched off — there is no rebuild-trust knob.

What makes that affordable is the database's quick-signature cache (`signature_cache.json` at the root): each file's derived answers are keyed by its quick signature — `{path}_{size}_{mtime_ns}`, the path relative to the database root — so a file that has not changed since its last classification is classified with one `stat` instead of a full read. The cache is an accelerator, never an authority (the MANIFEST and the designs stay what verdicts are judged against); deleting it is always safe and forces one full re-verify, as does `cache=False` on `scan_database`/`build_database` (also `--no-cache` on the CLI tools — the same flag on the status scan, the build, and the recording of a backup version). A dry run and the transfer operations scan with a non-writing cache — they serve recorded answers but never create or update the file. Every caller obtains its cache the same way (`stellariso.database.signature_cache.active_cache`): the scan, the build, and the backup's recording of a version, which hashes every file of the root through the same entry.

**Moving a database.** A quick signature names a file by its path, its size and its modification time, never by its bytes. A copy that keeps the modification times (`cp -a`, `tar`, `mv` onto another filesystem) reproduces every key exactly; if it takes `signature_cache.json` along, every file on the new location is served from the cache without its bytes ever being read there, whatever the copy did to them. After such a move, delete the cache once: the next scan reads every file and rebuilds it. A rename within one filesystem copies nothing and needs no such step; an rsync transfer verifies each file's checksum as it goes; a tree restored from a backup has no cache to begin with (a version leaves `signature_cache.json` out). A merge does the step for what it lands: `merge_database` forgets the target's cached answers under every product directory it copies into (a landed directory keeps the source's modification times), also when a later product aborts the merge, so the next scan reads those files; a whole database copied by hand still needs the deletion once.

### Status

```bash
python tools/database/db_status.py C:/path/to/database
```

Writes `db_status.md` + `db_status.json` at the database root and prints the digest: per family the source's own declarations (axes, grids, windows), one line per product — `complete`, or `incomplete` with the per-part detail and reasons — plus the superseded directories (present but mapping nowhere in the design, with reasons), the automatic-fetch plan, and the manual-review list. While scanning, each family logs start/end timing and periodic 30-second progress on `stderr`; stdout carries the digest, or the full report alone under `--stdout [md|json]` (`md` when omitted, `json` for the JSON report). `--md-output PATH` and `--json-output PATH` write the markdown report, the JSON report, or both (in one scan) to paths of your choosing instead — nothing is written into the database, existing files at those paths are replaced, and `--stdout` excludes both. A database root that still carries `blueprint_status.*` reports from earlier tooling keeps them; `db_status.*` is the report that is regenerated, and an old report's per-cell statuses read against it as: complete → complete; log-only → incomplete (log ok, linear missing); re-fetch → incomplete with a nonconforming part, manual review; pending → incomplete, all parts missing. The library face is `stellariso.database.scan.scan_database`; its `DatabaseReport` carries per-product verdicts for programmatic use.

### Refresh

```python
stellariso.refresh_database("path/to/database")
```

Regenerates every derived root artifact from the product directories: `database.json` (the inventory), `README.md` (the human summary with format notes and citations), the `unified-parameters.md` snapshot, and `db_status.*`. The receiving end of any transfer runs this once after data lands; a database is openable without it (a partial copy is a legal database), the refresh only restores the derived view.

### Export

```python
from stellariso.database.design import SelectionCriteria
from stellariso.database.transfer import export_database

result = export_database(
    db, SelectionCriteria(families=("parsec",), axes={"mh": (-1.0, 0.0)}), name="metal-poor"
)
```

```bash
python tools/database/db_transfer.py export <db> --name metal-poor --families parsec --mh "-1.0:0.0"
```

Writes `<db>/export/<name>/` (the plan travels with the database, so rsync from the database root carries it along):

| file | content |
|---|---|
| `transfer.json` | the machine-readable plan: selection, per-product entries (identity, kind, axes, state, every file with path/size/sha256), totals |
| `files.rsync` | the `rsync -ar --files-from` path table: product directories plus the plan itself |
| `files.txt` | the same expanded to file level (for copy / robocopy / manual checks) |
| `README.md` | the receiving procedure |

Every file of every selected product is listed — archives, form tables, records, and **extracted content alike**: extraction is local materialization state and never a selection or completeness condition. Shas come from the MANIFESTs as recorded; `--checksums all` additionally hashes the unrecorded files (the extracted content), making the plan end-to-end verifiable at the cost of reading every selected byte.

Selection is declarative: `families`, `collections`, `labels`, `products` (explicit `family/collection/label` paths), `states` (default `complete`; `complete,incomplete` seeds a second build machine), `target_only` (restrict to the current fetch stage), and family axis filters (`mh` windows or lists, `omega`, `eta`, `n_inTPC`, `dust_m`, `dust_c`, `lpv`, `tier` for PARSEC) interpreted by the family adapter. No filter means the whole database.

### Transport

- **rsync**: `python tools/database/db_transfer.py rsync <db> --name N --destination user@host:/path/db/` assembles the command (`rsync -ar --progress --files-from=<plan>/files.rsync <db>/ dest`); `--exec` runs it. `-r` is explicit: `files.rsync` lists the product directories, and under `--files-from` `-a` recurses into none of them on its own. rsync is assembled, not reimplemented; without rsync on PATH the tool says so (on Windows: WSL or cwRsync).
- **copy channel**: `merge_database` below — pure shutil with checksum verification, cross-platform.

### Merge

```python
stellariso.merge_database("subset-or-full-source", "path/to/target")
```

```bash
python tools/database/db_transfer.py merge <source> <target>          # same selection flags
```

Imports one local database — or any partial copy of one; an rsync'd subset is itself a legal database — into another, keyed by directory relative path with the manifest identity triple cross-checked:

| source | target | action |
|---|---|---|
| product, all parts sound | directory absent | staged whole-directory copy, per-part sha verified, atomic placement |
| product, mixed (some nonconforming) | directory absent | built from its sound parts only; disowned data never propagates |
| sound part | same product, that part missing | part-level completion: file + record copied, sha verified, parts union written as v2 |
| overlapping part, shas equal | present | kept, nothing written |
| overlapping part, shas differ | — | conflict: both shas recorded, the target is not touched |
| product needing review | anything | not merged (source side) / left untouched (target side) |
| superseded source directory | — | not merged, listed |

Staging lives under `<target>/.staging/` (swept at start and at exit); after the merge the target's derived root artifacts are regenerated. The report (`MergeReport`) itemizes every outcome. A source product whose manifest records another release than the design — written before the set's release identity changed — is skipped and listed under `identity_mismatches`; a build pass on the source rewrites such manifests first.

### Verify

```bash
python tools/database/db_transfer.py verify <db> --plan <db>/export/<name>/transfer.json
```

Recomputes every recorded checksum and size against the receiving database and reports missing files, size mismatches, and sha mismatches. Files without a recorded sha (extracted content exported without `--checksums all`) are checked for presence and size.

### Backup

```python
from stellariso.database.backup import create_backup, push_backup, restore_backup, verify_backup

version = create_backup(db)  # <db>/backup/versions/vNNNNNNN/manifest.json
push_backup(db, "user@host:/path/backups/stellariso/")
verify_backup(db, "user@host:/path/backups/stellariso/")
restore_backup("user@host:/path/backups/stellariso/", "path/to/restored-db", version=3)
```

```bash
python tools/database/db_backup.py backup <db> --destination user@host:/path/backups/stellariso/
python tools/database/db_backup.py list <db> --destination user@host:/path/backups/stellariso/
python tools/database/db_backup.py verify <db> --destination user@host:/path/backups/stellariso/ [--checksum]
python tools/database/db_backup.py restore --destination user@host:/path/backups/stellariso/ --target <empty-dir> [--version N]
```

A cold backup is versioned and incremental, over rsync alone. The export above moves a *selection* to make a database; a backup keeps *every version of the whole database root* against loss. The repository is any rsync destination whose directory exists (a local path, `user@host:/path/`, an rsync module) and needs nothing on its side but rsync — openrsync (the rsync bundled with macOS) and rsync 3.x both carry every option these commands use; the sending side keeps nothing but the manifests. Two append-only parts:

| part | content |
|---|---|
| `objects/<sha256[:2]>/<sha256>` | the data, content-addressed: a file's bytes are stored once, shared by every version and with every file of the same bytes |
| `versions/vNNNNNNN/manifest.json` | one complete listing per backup — path, size and sha256 of every backed-up file, the source (path, host, stellariso version), the parent version and the change counts against it |

Any version the repository lists restores from the objects its manifest references, whatever later versions added or removed; a file that never changes is never sent twice. The manifests live on both sides: each version's is written under `<db>/backup/versions/` when it is recorded, and a push copies the manifests of the versions it publishes to the repository's `versions/` — a restore reads the manifest from the repository and needs none of the local ones. A version holds every file under the database root — the products with their MANIFESTs, archives and extracted content, the root artifacts, and any file of the user's beside them (a build script, a CA bundle). What it leaves out, every manifest names under `excluded` and lists by file under `skipped`: the tools' own state — `backup/`, `export/`, `.staging/`, `.restore-cache/`, `signature_cache.json` (a cache the next scan regenerates) — and the logs a run leaves directly under the root (`/*.log`, `/*.err`, `/*.out`: a redirected output stream helps no reproduction). The log patterns are anchored to the root on purpose — inside the product directories no file is ever left out, whatever its name. A symbolic link to a file is followed and comes back as a regular file; any other link is skipped and listed under `skipped`.

- **backup** records a version and pushes it; **create** records only (`--dry-run` reports the version and writes nothing). Recording hashes every file of the root through the database's quick-signature cache — the same entry a scan uses (see [Verification and the quick-signature cache](#verification-and-the-quick-signature-cache)): a file unchanged since it was last hashed, by a scan, a build or an earlier version, is taken from its recorded sha256 with one `stat`; a new or changed one is read, and what is read is recorded for the next scan. `--no-cache` (`cache=False`) reads every file instead; a dry run never writes the cache file. The manifest carries the sha256 values alone — which of the two ways produced them is logged by the recording and is no property of a version. The version number is one past the newest manifest held locally and in the repository; a manifest is never rewritten.
- **push** sends the objects the repository lacks — those of the version pushed, and those of every other kept version whose bytes the database still holds — and the manifests of exactly the kept versions the repository then holds completely. A dry run of the object rsync names what is missing, and exactly those objects are hashed against their names before anything is written: the staged objects are hard links to the database's files as they are *now*, and a file rewritten since its version was recorded would otherwise be stored under the hash of its former content — an object no restore could accept — so for the version pushed the push stops instead. A kept version whose objects are neither in the repository nor in the database any more (its files changed or were removed before it was ever pushed) is reported with a NOTICE and its manifest is withheld when the repository does not hold it yet: the repository never lists a version it cannot restore, and the exit status is then 1. The send itself runs with `--size-only`: an object present is skipped, a truncated one repaired (an object's name is its content's hash); the first push sends everything, a later one only the change.
- **verify** is the dry run alone: every object of a version present at the right size, and the manifest in the repository. It says the repository is complete, not that a disk has not flipped a bit of the same size. `--checksum` makes the dry run compare whole-file checksums instead — rsync reads every object of the version on both sides — and reports an object the repository holds with other bytes than its recorded sha256. The objects staged for the comparison are links to the database's files as they are now, so an object whose local file was rewritten since the version was recorded cannot be judged: a rewrite to another size is seen by both verifications, a rewrite to other bytes of the same size only by `--checksum`. Either way the file is listed as changed locally and fails the verification without being charged to the repository; an object the repository holds at another size than the version recorded is a size mismatch in both modes. A restore checks content in every case.
- **restore** fetches the manifest from the repository, pulls the objects it references through `--files-from`, hashes each against its name, and only then puts the tree in place — moving the objects out of the pull cache (one copy of the bytes), or copying them with `--keep-cache` (the cache stays under `<target>/.restore-cache/` for a further restore). The tree is built in a staging directory beside the target and renamed into place at the end, so the target appears complete or not at all; a non-empty target is refused. Nothing of the database or of stellariso's state is needed on the restoring side: after the loss of the whole database, every version the repository lists restores this way (`--version` picks one; without it the newest). The restored tree keeps that version's manifest under `<target>/backup/versions/`, so the restored database is that version for the tools — `verify` checks it against the repository, and the next `create` counts its changes against it.

Every long-running database phase — backup `create` hashing, `push` pre-send sha256 checks and transfers, `verify --checksum` (streaming itemized progress plus 30-second elapsed-time heartbeats during lookahead or under openrsync), `restore` pull/verify/placement, `scan_database`, `export --checksums all`, `verify_transfer`, `merge_database`, archive downloads, and archive extraction — logs start and end lines with elapsed seconds and emits 30-second progress lines (including mid-file progress on multi-gigabyte files). Every line is written out immediately, so redirected logs stay live and preserve order alongside child rsync output. Every entry point above takes `log=None` to turn its reporting off — the progress rsync itself prints for a push, for a restore's pull and for the export transport included; what a call returns, raises or warns is unchanged.

**Output streams.** Progress and narration go to stderr by default, in both the library and the command-line tools: the library functions default to `log=stellariso.progress.say_err`, the tools pass `say_err`, and the progress rsync prints for a push, a restore or the export transport follows it to stderr (`stellariso.progress.child_stdout`). The tools keep stdout for what a command states as its result and report everything else on stderr: progress lines, phase lines, NOTICEs, the plan of a dry run, the output of an rsync the tool runs, and errors. On stdout: the digest `db_status.py` prints (the full markdown or JSON report alone under `--stdout [md|json]`, `wrote …` under `--md-output PATH` / `--json-output PATH`), the version summary of `db_backup.py backup`/`create`, the listing of `db_backup.py list`, the findings of `verify`, the summaries `db_transfer.py merge`/`verify` print, the assembled rsync command of `db_transfer.py rsync`, and the `wrote …` lines naming what a command wrote. Every line is written out at once, so the two streams keep their order when they are redirected into one (`> log 2>&1`). The summary a backup function reports last — `pushed version …`, `verify version … : OK`, `restored version …` — is part of its reporting and stays on stderr. From Python, pass `log=stellariso.progress.say` to send a call's reporting (and any child rsync's progress) to stdout instead, or `log=None` to turn it off.

Every tool takes `--quiet`: the reporting is off — nothing reaches stderr but errors, not even the output of an rsync the tool runs — and each command still states its outcome on stdout. For `db_backup.py push`, `verify` and `restore` that outcome is the summary the reporting carries when it is on (`pushed version …`, `verify version … : OK`, `restored version …`). `build_database.py --dry-run --quiet` is refused: the plan of a dry run is reporting.

A first backup reads what no scan has hashed yet (a scan hashes the designed parts only — the extracted content and the root's own files are new to the cache) and a later one only what changed; it sends what changed, and locally it costs one manifest per version. A verification by size reads nothing; by checksum it reads the whole version on both sides. A restore reads the whole version once (pulled and hashed) and writes it once.

One repository per database is the intended use. Two databases may share one — a version recorded with `--destination` continues the repository's numbering, and a push refuses a number the repository already holds with another manifest — but `restore` without `--version` then takes the newest version of either.

## Adding a family

A family implements one `FamilyAdapter` (`stellariso.database.design`) and thereby gains the whole stack — scanning, building, dry-run planning, status reports, merge, export, verify, inventory:

| capability | the adapter provides | the core provides |
|---|---|---|
| product/part model | its parts (`archive`, or `log`/`linear`, or its own) | the design types and verdicts |
| design enumeration | `designs()` / `committed()` (a staged source narrows the second) | iteration, caching, ordering |
| directory → design mapping | `product_of_directory()` (payload authority, name fallback) | the walk, duplicate and superseded bookkeeping |
| part judgment | `classify_part()` | the two-state rollup, review separation |
| part acquisition | `fetch_part()` (+ a session/client hook) | the loop, pausing, MANIFEST v2 writes, extraction |
| manifest extras | `family_section()`, `manifest_fields()` | schema, parts merge, identity |
| reporting | `report_header()` (its own declarations) | rendering, markdown/json |

## Tools

| command | purpose |
|---|---|
| `python tools/database/build_database.py <db> [--dry-run] [--families F ...] [--no-cache]` | build or complete a database (all families; package downloads + form submissions) |
| `python tools/database/db_status.py <db> [--stdout [md\|json] \| [--md-output PATH] [--json-output PATH]] [--quiet] [--no-cache]` | two-state status report for every family (`db_status.md`/`.json` at the database root; markdown or JSON on stdout, or to chosen paths in one scan) |
| `python tools/database/db_transfer.py export <db> [selection]` | write an export plan under `<db>/export/<name>/` |
| `python tools/database/db_transfer.py rsync <db> --name N --destination D [--exec]` | assemble (or run) the rsync transport |
| `python tools/database/db_transfer.py merge <source> <target> [selection]` | import through the copy channel |
| `python tools/database/db_transfer.py verify <db> --plan P` | check a database against a plan |
| `python tools/database/db_transfer.py refresh <db>` | regenerate the derived root artifacts |
| `python tools/database/db_transfer.py migrate-manifests <db> [--apply]` | rewrite every MANIFEST to clean v2 |
| `python tools/database/db_backup.py backup <db> [--destination D] [--dry-run] [--no-cache]` | record a version (every file hashed) and push it to the repository |
| `python tools/database/db_backup.py create <db> [--dry-run] [--no-cache]` | record a version only |
| `python tools/database/db_backup.py push <db> --destination D [--version N]` | send a version's objects the repository lacks, and every manifest |
| `python tools/database/db_backup.py list [<db>] [--destination D]` | the versions kept locally and in the repository |
| `python tools/database/db_backup.py verify <db> --destination D [--version N]` | check a version against the repository (presence and size) |
| `python tools/database/db_backup.py restore --destination D --target <dir> [--version N] [--keep-cache]` | rebuild a version from the repository into an empty directory |
