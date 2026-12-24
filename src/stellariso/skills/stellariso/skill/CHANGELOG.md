# Changelog — stellariso

Notable changes, newest first.

## 2026-12-25

### Added
- Products of a database are addressed by their collection directory as well as by their release: `Database.product(model, label=None)` selects one product for a `family/release` or `family/<collection>` model, and `Database.grid`, `Database.provenance`, `Database.products_for` and `construct(..., database=)` accept both forms — `parsec/v1.2S_COLIBRI_web` beside `parsec/v1.2S +  COLIBRI S_37 + S_35 + PR16`. `open_grid` and `construct(..., paths=)` take the collection form too (a family's backend may map it to the release its files state: `Backend.resolve_release`). `ProductRecord.collection` is the collection directory. A collection or release with several products and no `label=` refuses naming the first labels and the count (the list was unbounded).
- Reading a PARSEC v1.0 or v1.1 table warns with `PhaseMappingWarning` and the set's provenance carries the statement: the phase labels of these two sets do not follow the CMD scheme (main-sequence rows labelled 0; from log age about 7.4 to 9.2 no isochrone carries any other label), on every archived table. The labels are kept verbatim and the unified `phase` repeats them. `references/parsec-cmd-form.md` and `docs/data-sources.md` state what each set's tables contain (columns, phase content, gzip storage).

### Changed
- The PARSEC v1.0 and v1.1 sets carry their version as the release identity (`v1.0`, `v1.1`): their tables state it as "PARSEC isochrones, release v1.0 (Bressan et al. 2012)", a sentence the reader now parses; the blueprint, the form catalog and the manifests say `v1.0`/`v1.1` where they said `unknown`, and a fetched table of these sets is refused unless its header carries that sentence. A manifest written before this change is reported by the scan under its product and rewritten by the next build pass, which fetches nothing for it; `construct(database=)` refuses the disagreement until then, and a merge skips such a source product.
- `build_database` rewrites the MANIFEST of a complete product that records another release than the current design, and its dry run lists such products.

### Fixed
- `construct(..., paths=)` and `IsochroneGrid.from_paths` take directories as their docstrings always stated: a directory stands for the files the family reads under it (a directory raised `IsADirectoryError`). Several product directories of one PARSEC set now give one grid over their compositions.
- The scoped cache invalidation of a merge removed nothing: it named the landed products by their collection/label key while cache keys are paths relative to the database root (family first), so a landed product whose path held stale answers in the target's `signature_cache.json` was served them by the next scan. `merge_database` now forgets the landed directories' answers, and does so also when a later product aborts the merge.
- The documented meaning of the PARSEC `Mloss` column: it is the instantaneous mass-loss rate in Msun/yr, negative while the star loses mass — not the integrated mass lost, which the tables give as `Mini - Mass`. Verified on the mirrored COLIBRI tables; stated in `docs/parsec/cmd-form.md`, `docs/data-sources.md`, and the unified-parameter registry.

## 2026-12-13

### Changed
- Replaced `db_status.py --output PATH` with `--md-output PATH` and `--json-output PATH` (combinable in one scan, nothing written into the database), and extended `--stdout` to take an optional format `md` or `json` (defaulting to `md`); `--stdout` excludes both path flags.
- Changed the default `log` callable of all library database operations from `stellariso.progress.say` (stdout) to `stellariso.progress.say_err` (stderr), unifying the library default with the command-line tools (child rsync progress follows to stderr via `child_stdout`). Callers that want library reporting on stdout pass `log=stellariso.progress.say`.
- Reworded Hard Rules R1, R2, R4, and R5, the Role and Out of Scope sections, and the matching sentences in `references/point-queries.md`, `references/two-layers.md`, and `references/parsec-cmd-form.md` so package limits are stated explicitly as what stellariso does or does not provide (`stellariso does not provide interpolation across isochrones`, `stellariso does not provide extrapolation within an isochrone`) rather than as prohibitions or directives on external callers.

## 2026-12-11

### Added
- `RsyncError` (`stellariso.exceptions`): the backup functions raise it when an rsync run they started fails — the exit status and rsync's message in one line — where they raised `RuntimeError`; it derives from `StellarIsoError`, like every error of the library.
- `db_status.py --output PATH`: the full markdown report is written to a path of your choosing instead of the database root; nothing is written into the database, an existing file at the path is replaced, and `stdout` says `wrote PATH`. `--stdout` and `--output` exclude each other.
- `--quiet` on every command-line tool (`build_database.py`, `fetch_parsec_isochrones.py`, `db_status.py`, and every subcommand of `db_transfer.py` and `db_backup.py`): the progress reporting is off, `stderr` carries errors alone, and the command still states its outcome on `stdout`. `build_database.py --dry-run --quiet` is refused: a dry run is all reporting.

### Changed
- The skill states what the library does and leaves how calling code handles the data to that code. Hard Rule R1 is "No interpolation across isochrones" — age and composition are selected, never blended, because stellariso holds no coordinate verified to align a row of one isochrone with a row of the next — in place of "Never interpolate across isochrones … do not work around this"; R2, R5 and the two references drop the sentences that told calling code what to do with an error, a warning or an implicit parameter.
- Every command-line tool reports its progress and narration on `stderr`, on a terminal too, and keeps `stdout` for the command's result; the progress rsync itself prints for a push, a restore and the export transport follows the reporting. Before, only `db_status.py --stdout` kept its progress off `stdout`.

### Fixed
- The MIST, PARSEC and Padova readers close every plain file they open. A plain file was marked as not opened by the reader and left to the garbage collector, which raised a `ResourceWarning` for each one under a warnings filter that shows them (for example `python -W default`).
- `fetch_parsec_isochrones.py` starts. Every invocation ended in `KeyError: 'output_gzip'` while the tool built its flags; `--output_gzip` has its help line.

## 2026-12-10

### Changed
- `db_status.py --stdout` writes the scan's progress to `stderr` in every case, on a terminal too, as command-line tools report their progress where stdout carries data; stdout carries the markdown report alone.

### Fixed
- `db_backup.py` reports the reason a failing rsync printed. The manifest sync of a push and the manifest fetch of a restore showed only `rsync exited with status N` (their output was captured and dropped), and every other rsync failure ended in a traceback; each now prints `error: rsync failed (N): <rsync's message>` and exits with status 2.

## 2026-12-09

### Changed
- `db_status.py --stdout` writes the scan's progress to `stderr` only while stdout is redirected (to a file, into a pipe); on a terminal the progress shares stdout with the report, and nothing goes to `stderr`.

### Added
- `log=None` turns the reporting off on every function that takes a `log`: the backup's `create_backup`, `push_backup`, `verify_backup`, `restore_backup`, `list_backups`, `remote_versions` and `remote_manifests`; `scan_database`, `build_database`, `refresh_database`, `upgrade_manifests`; and `merge_database`, `export_database`, `verify_transfer` and `run_rsync`. The progress rsync itself prints for a push, for a restore's pull and for the export transport is switched off with it; return values, exceptions and warnings are unchanged. Before, only `download_file` and the archive extraction accepted `None`; elsewhere a `None` log raised `TypeError` at its first line.

### Fixed
- `db_backup.py verify` (and `verify_backup`) reported a file rewritten to another size since its version was recorded as a size mismatch of the repository. Both verifications — by size and by `--checksum` — now list it as changed locally (not judgeable); an object the repository holds at another size than the version recorded is still reported as a size mismatch.

## 2026-12-08

### Added
- Progress reporting across all long-running database operations through shared `stellariso.progress` helpers (flushed immediately, phase start/end with elapsed seconds, and 30-second mid-loop and mid-file byte progress): `create_backup` hashing, `push_backup` staging and pre-send sha256 checks, `verify_backup --checksum` (streaming `-ii` object counts with an elapsed-time heartbeat fallback), `restore_backup` mid-file hashing, `scan_database` (`db_status.py --stdout` routes progress to `stderr`), `build_database` (including archive downloads via `download_file` and extraction via `_safe_extract`), `export_database(..., checksums="all")`, `verify_transfer`, `merge_database`, `refresh_database`, and `run_rsync`.

### Fixed
- Backup version recording excludes `signature_cache.json` only at the database root; a file of the same name inside a product directory or subdirectory is backed up as documented.

## 2026-12-07

### Added
- A restore reports its progress: the object pull runs with rsync's `--progress`; the pull, the verification of every object against its sha256 and the placement of the files each log a line when they start and when they end (with the seconds taken), and the two loops log every 30 seconds how many objects or files are done. The backup module's default log writes each line at once, so its lines keep their order beside rsync's output when stdout is redirected to a file.

### Changed
- A backup version's manifest no longer carries a `hashing` field. It holds each file's path, size and sha256; which way the recording produced the digests — the database's quick-signature cache, or `--no-cache` (`cache=False`) reading every file — is stated in the recording's log line and is no property of a version.

## 2026-12-05

### Added
- `db_backup.py verify --checksum` (and `verify_backup(..., checksum=True)`): the verification compares whole-file checksums instead of sizes, so an object the repository holds with other bytes than its recorded sha256 is reported; it reads every object of the version on both sides, and an object whose local file changed since the version was recorded is listed as not judgeable rather than charged to the repository. The default verification is unchanged (presence and size).

### Fixed
- The rsync commands of the backup (`push`, the object rsync of `verify`) and of the export transport (`rsync_command`, `run_rsync`, the command in the plan's README) showed their progress with `--info=progress2`, which openrsync — the rsync bundled with macOS — does not have, so every push, verification and restore stopped at once with `unrecognized option`. They show it with `--progress`, which openrsync and rsync 3.x both carry.
- Against a remote repository the backup dry runs read no itemized line: a remote receiver reports `<f...` where a local directory reports `>f...`, so a push checked nothing before sending and `verify` reported OK whatever the repository held. Both forms are read; a remote-protocol test now carries the negative cases (an object deleted and one truncated on the far side are reported, a later push repairs them).
- `db_backup.py create --destination` pushed the version; it now records only, as documented (`--destination` is consulted for the version number alone).
- A version manifest recorded before the `hashing` field existed made `list` fail; such a manifest lists again.
- A push published the manifest of every kept version, including one whose objects it had never sent (a version recorded but not pushed while the database changed): the repository then listed a version it could not restore. A push now sends the objects of every kept version the database still holds the bytes of and syncs only the manifests of the versions the repository then holds completely; the others are reported with a NOTICE and their manifests withheld (exit status 1). A version the repository does not hold is named by `restore` instead of failing inside rsync, and the restored tree keeps the version's manifest under `backup/versions/` so that the restored database verifies and continues the sequence. `push_backup` returns a `BackupPushReport` (`version`, `objects_sent`, `unrestorable`).

### Changed
- The padova/1994 derived `phase` starts the AGB at a rise above the post-ignition trough that depends on the isochrone's (Z, log age) cell instead of one 0.5 dex: 0.305, 0.505 and 0.380 dex at Z >= 0.004 for log age below 8.5, from 8.5 to below 9.15, and at least 9.15, and 0.215, 0.480 and 0.310 dex below Z = 0.004 (the three age bands are quiet helium ignition, the secondary clump, and the horizontal branch). Against the padova/2000 source-labelled EHeb anchors the onset now lands within one row on 218 of the 266 anchored isochrones (was 78; on the anchor row itself 127, was 7; every one within one row at log age >= 9.15), no isochrone further from its anchor than before by more than a row, and the AGB volume-proxy error's 10th-90th percentile band narrows from -3.9 % .. +0.0 % to -0.4 % .. +0.2 %. On the published padova/1994 archive 168 isochrones' AGB onset moves earlier (median 2 rows, at most 7), 27 young isochrones (log age 7.10-7.60) gain an onset they had none of; 11 young low-metallicity isochrones stay 4-7 rows late where the EHeb point falls inside a blue loop.
- Recording a backup version (`create`/`backup`, `create_backup`) hashes every file through the database's quick-signature cache, the same entry a scan uses: an unchanged file's sha256 is served with one stat and a changed file is read and recorded for the next scan. The manifest's `hashing` field states the mode (`quick-signature cache` or `full read`); `--no-cache` / `cache=False` reads every file, and a dry run never writes the cache file.
- A backup version leaves out the logs a run writes directly under the database root (`*.log`, `*.err`, `*.out`) beside the tools' own state; every other file of the root — a build script, a CA bundle — is still part of the version, and nothing inside the product directories is ever left out.

## 2026-12-03

### Added
- Versioned cold backups over rsync alone (`tools/database/db_backup.py`, `stellariso.database.backup`): every backup is one version — a complete manifest (path, size, sha256 of every file under the database root, the tools' own state excluded) — whose data lives in a repository as content-addressed objects (`objects/<sha256>`), so a push sends only what the repository lacks and any version restores from the objects its manifest names. The repository needs nothing but rsync. `verify` checks presence and size; `restore` hashes every object before anything lands and renames the finished tree into place; a push refuses a file rewritten since its version was recorded.

### Fixed
- The assembled rsync transport of an export plan (`db_transfer.py rsync`, `rsync_command`, `run_rsync`, and the command printed in the plan's README) now passes `-r`: `files.rsync` lists the product directories, and under `--files-from` `-a` recurses into none of them, so the documented command created an empty directory skeleton (the plan file alone arrived) instead of the selection's files. A local-rsync test now carries an export to a receiving directory and verifies it against the plan.

### Changed
- The padova/1994 derived `phase` now places the RGB tip at the end of the first ascent: the first local luminosity maximum of the giant rows that is the brightest and the reddest point so far on the red-giant branch (log Teff <= 3.74) and is followed within 12 rows by a departure of at least 0.03 dex toward bluer temperature — whatever the depth of the drop at the tip, so the 0.1 dex descent floor is gone. Against the padova/2000 source-labelled `RGBt` points the rule reproduces every one of the 266 fully anchored isochrones within 2 rows (the former depth rule: all but the 18 lowest-metallicity young ones, on 9 of which it placed the tip 46-57 rows late on AGB thermal pulses). On the published padova/1994 archive 25 isochrones become resolved (22 in the no-luminosity-signature regime at Z <= 0.001, 3 near-transition-mass tips of 19.8-24.3 Msun with 0.05-0.10 dex drops) and one becomes `'unknown'` (the 35.8 Msun star's plateau end at Z = 0.02, log age 6.7); the remaining `'unknown'` isochrones are the youngest of every table (Z <= 0.001 at log age 6.6-7.1, Z >= 0.004 at 6.6-6.9). A second luminosity-breaking mass discontinuity is now always the post-AGB jump, which moves the tip of the Z = 0.0004, log age 10.30 isochrone off the AGB tip.
- The padova/1994 derived `phase` now requires the largest drop's trough to be not redder than its peak: the helium-ignition descent moves toward equal-or-bluer temperature, whereas the Hertzsprung-gap crossing of massive stars and the exit from a blue loop (which a depth-only largest-drop rule took for the tip on 23 young isochrones, labelling the first ascent core-helium-burning on the 21 gap-crossing ones and the blue loop red-giant-branch on the other 2) move toward redder temperature. When the best qualifying descent is below 0.1 dex the tip is reported as not identifiable — the giant rows carry `'unknown'` with a `PhaseMappingWarning` (49 of the 297 published isochrones: Z = 0.0004 up to log age 8.4, Z = 0.001 except log age 7.2-7.3, and the youngest ages of Z >= 0.004 — up to 7.0 at Z = 0.004, up to 6.9 at Z >= 0.008); identical to the former rule on every isochrone at log age >= 8.5.
- The recorded `initial_feh` of padova/1994 now follows the paper's own definition (eq. 9 of Bertelli et al. 1994, on the hydrogen fraction X = 1 − Y − Z of each table; `depends_on` is `initial_z` and `initial_helium`), which differs from the former `log10(Z/0.02)` by −0.041 dex at Z = 0.0004 and +0.068 at Z = 0.05 and is unchanged at the solar table. padova/2000's `initial_feh` keeps `log10(Z/0.019)` but is now sourced `derived_by_stellariso` — neither its paper nor its ReadMe states an [Fe/H] relation. Selection is by the native `initial_z` in both releases and is unaffected.

## 2026-12-02

### Changed
- The padova/1994 derived `phase` now places the RGB tip at the luminosity maximum preceding the largest peak-to-trough drop of the living post-main-sequence rows (the helium-ignition drop) and starts the AGB at the first row of the final run rising 0.5 dex above the post-ignition trough — a threshold calibrated on padova/2000's source-labelled EHeb anchors, an extrapolation below log age 7.8. The former first-completed-dip tip and re-exceed-the-tip onset mislabelled the AGB class in three age regimes at Z >= 0.004; the two-layer reference now carries the per-release phase semantics.

## 2026-11-17

### Changed
- Padova composition selection corrected to the native coordinate: `initial_z` (plus `overshoot` for padova/2000), not `[Fe/H]`. Each family's selection axes are its own native publication coordinates (MIST publishes [Fe/H]; PARSEC and Padova publish Z); Padova's [Fe/H] = log10(Z/Z_ref) is a recorded derived parameter, never a selection axis.
- The padova/1994 phase rules are now described as stellariso-derived shape rules (empirically locked on the full archive; the source documents no stage classification), replacing "documented shape rules".
- Role statement names all three families (MIST, PARSEC, legacy Padova).

## 2026-11-12

### Added
- Legacy Padova family coverage — padova/1994 (Bertelli+ 1994 VizieR tables) and padova/2000 (Girardi+ 2000): construct/open_grid usage, [Fe/H] as the composition coordinate (declared Z-to-[Fe/H] conversion per release), the padova/2000 `overshoot` axis, derived-field semantics (FLUM-inverted initial mass, Mwind branch, Mbol zero point, gravity closure), and the per-release phase-classification rules (isochsum characteristic points for 2000, documented shape rules for 1994).

## 2026-10-18

### Added
- Initial release of the stellariso usage skill, shipped as package data inside the stellariso package (never deployed by the installation itself).
- Point-query workflow — construct, get/get_detailed, convenience getters, selection and interpolation semantics, phase queries, the audit record.
- Two-layer reference — open_grid, grid selection, native and unified layers, parameter roles, provenance, custom-coordinate interpolation.
- Local-database reference — build, open, query, merge, refresh, archives-only mode, portability.
- PARSEC CMD web-form reference — CmdFormClient, CmdFieldSet, acquisition records, politeness, hand-obtained tables.
- Deployment guide (`skills/SKILL-DEPLOY.md`) and the `stellariso.skill_directory()` package API for locating the skill on any installation.
