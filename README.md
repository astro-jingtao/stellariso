# stellariso

Faithful and unified access to single-star theoretical isochrones.

`stellariso` is a provenance-first, model-agnostic Python interface for
reading, preserving, standardizing, and querying tabulated theoretical
isochrones from single-star evolution models.

## Design principles

- Preserve native model data without loss.
- Provide a traceable unified interface.
- Record all physical parameters, including fixed and derived values.
- Acquire data as the source publishes it: complete official packages where
  they exist, and — where a source's only isochrone channel is an official
  computation service (the PARSEC CMD web form) — that service, driven
  programmatically with a complete acquisition record of every request.
- Record complete source chains and transformation histories.
- Avoid unsafe interpolation and silent physical assumptions.

## Scope

`stellariso` focuses on single-star theoretical isochrones.

It does not provide evolutionary-track analysis tools,
binary evolution, synthetic photometry, spectra, population synthesis,
CMD simulation, or stellar-parameter inference.

## Installation

```bash
pip install .
```

Requires Python >= 3.9, numpy, astropy, scipy, requests, and
file_quick_signature (pulled from its GitHub repository by `pip`).

## Claude Agent Skill

The package ships a Claude Agent Skill that teaches coding agents how
to use stellariso — entry points, selection and interpolation
semantics, the database workflow, the PARSEC form client. It is
installed with the package as ordinary package data and deployed
nowhere on its own; deploying it is an explicit choice:

```python
import stellariso

stellariso.skill_directory()  # the shipped skill's directory
```

Link or copy that directory into a skills directory (for example
`~/.claude/skills/stellariso`) to make it available to Claude Code;
the deployment guide shipped beside it (`stellariso/skills/SKILL-DEPLOY.md`
inside the installation) describes the procedure and its upgrade
semantics.

## Quick start

```python
import stellariso

# --- opening files you already hold (a file or a directory) ---
grid = stellariso.open_grid("path/to/MIST_v1.2_feh_p0.00_...iso", model="mist/1.2")
# grid: IsochroneGrid — every isochrone in the product, queryable by grid point.
# model= is optional: backends sniff the sources and autodetect; when given,
# it is version-qualified ("mist/1.2") and validated against the files.

# the two layers of ONE isochrone
iso = grid.get_isochrone(
    log_age=9.5, initial_feh=0.0
)  # Isochrone: one age+composition slice of the grid
iso.native["log_g"]  # the file's own column
iso.unified["log_surface_gravity"]  # the canonical name
iso.field_info("log_surface_gravity")  # how it maps to native

# what the model actually assumed
iso.identity.label  # 'mist/1.2/vvcrit0.4'
iso.parameter("initial_rotation")  # axis pinned at 0.4
iso.parameter("mixing_length")  # implicit, not reported

# --- point queries through the facade ---
# The "facade" is the single front-end object per model product
# (UnifiedIso; MistIso/ParsecIso are its per-family implementations):
# it wraps one whole grid and answers single-star queries directly,
# combining grid-point selection with within-isochrone interpolation
# so you never touch the two-layer machinery for a quick number.
mist_iso = stellariso.construct("mist/1.2", paths=["path/to/file.iso"])
# mist_iso: MistIso — a point-query facade over the WHOLE grid (an
# IsochroneGrid subclass), not a single isochrone; `iso` above is one slice.
mist_iso.get_logg(mass=1.0, log_age=9.5, initial_feh=0.0)  # 4.460...
mist_iso.get("log_effective_temperature", mass=1.0, log_age=9.5, initial_feh=0.0)
mist_iso.get_phase(mass=1.0, log_age=9.5, initial_feh=0.0)  # 'main_sequence'
mist_iso.last_record  # bracketing nodes, phases
```

The legacy Padova archives read the same way — static VizieR catalog
files, the source's own Z as the composition coordinate ([Fe/H] is
recorded as a derived parameter, never a selection axis), and phase
derived per release (the 2000 tables anchored on the source's own
characteristic points; the 1994 tables through stellariso-derived shape
rules whose AGB onset is calibrated on the 2000 release's own anchors):

```python
p94 = stellariso.construct("padova/1994", paths=["table1", "table2", "..."])
p94.get_logg(mass=1.0, log_age=9.5, initial_z=0.02)
p94.get_phase(mass=0.8, log_age=10.0, initial_z=0.02)  # 'main_sequence'
p2000 = stellariso.construct("padova/2000", paths=["isochron.dat"])  # isochsum.dat beside it
p2000.get_isochrone(method="exact", log_age=9.0, initial_z=0.019, overshoot=1.0)
```

PARSEC publishes no isochrone packages; its isochrones are computed by the
official CMD web form, which stellariso drives programmatically
(`stellariso.models.parsec.cmd_form` — every submission archives the exact
ordered payload, the server's own header echo, and the file checksum):

```python
from stellariso.models.parsec.cmd_form import CmdFieldSet, CmdFormClient

client = CmdFormClient()  # CMD 3.9 endpoint
job = client.submit(
    CmdFieldSet.from_overrides(
        isoc_isagelog=1, isoc_lagelow="9.0", isoc_lageupp="10.0", isoc_dlage="0.5"
    )
)
out = client.fetch_output(job)  # refuses header-only tables
out.record()  # full acquisition record

# the downloaded table reads like any other isochrone product:
parsec_iso = stellariso.construct(
    "parsec/v1.2S +  COLIBRI S_37 + S_35 + PR16", paths=["path/to/output1.dat"]
)
parsec_iso.get_logg(mass=0.8, log_age=9.0)

# from a database: a PARSEC set is many products (one per composition
# and physics variant). The model spec names the set by its release or by
# its collection directory — the form to use for the long chain strings
# — and label= picks the product.
db = stellariso.open_database("path/to/database")
parsec = stellariso.construct("parsec/v1.2S_COLIBRI_web", database=db, label="mh_p0.0")
# several products of one set as one grid (their compositions become the
# initial_z axis): pass their directories — a directory stands for the
# tables the reader recognizes under it
from pathlib import Path

root = Path("path/to/database/parsec/v1.2S_COLIBRI_web")
grid = stellariso.construct("parsec/v1.2S_COLIBRI_web", paths=[root / "mh_p0.0", root / "mh_p0.1"])
```

What the sets contain differs: TP-AGB and post-AGB rows exist in the
four COLIBRI chains only — `v2.0`, `v1.2S_no_colibri`, `v1.1` and `v1.0`
end on the early AGB — and the phase labels of the v1.0 and v1.1 tables
are unreliable (reading them warns). [docs/data-sources.md](docs/data-sources.md)
states it per set.

The CLI form of fetching, for use outside Python:

```bash
python tools/database/fetch_parsec_isochrones.py \
    --isoc_isagelog 1 --isoc_lagelow 9.0 --isoc_lageupp 10.0 --isoc_dlage 0.5 \
    [--out my_isos.dat]
```

## Building a local database

There is no implicit cache location: you build a database once —
downloading the complete published matrix where the source publishes
packages (MIST), and computing the declared products through the
source's official form where that is the only channel (PARSEC) — and
query it fully offline afterwards, passing `database=` explicitly
everywhere. Re-running the build completes whatever is missing; already
verified products are never re-fetched (or re-computed).

```python
# see everything that would be downloaded, with exact sizes
stellariso.build_database("path/to/database", dry_run=True)

# build it (about 16.5 GB for the MIST isochrone products)
db = stellariso.build_database("path/to/database")

# query it offline, by version-qualified model
db = stellariso.open_database("path/to/database")
mist_iso = stellariso.construct("mist/1.2", database=db, label="vvcrit0.4_full_isos")
```

Every product directory keeps the downloaded archive, the extracted
files, and a `MANIFEST.json` recording the exact URL, sha256, size,
retrieval time, file-format notes, and the literature to cite; the
database root carries an inventory (`database.json`), a human `README.md`
with format notes and citations, a snapshot of the
[unified-parameters](docs/unified-parameters.md) documentation, and the
two-state status report (`db_status.md`/`.json`). The database is
therefore self-contained — with both model websites gone, the data and
its meaning remain interpretable — and portable: the whole database, or
any subset of its product directories, can be copied to another machine
and opened there. Verified products are never re-downloaded; re-running
the build completes whatever is missing, and never overwrites what is
already archived.

Moving a database (or a selection of it) between machines is a
first-class operation — `tools/database/db_transfer.py` writes an export plan
(every file of the selected products, checksums included), assembles
the rsync transport, verifies the receiving copy, and merges one local
database into another through a pure-copy channel; historical
MANIFEST shapes stay readable, and one command upgrades a whole
database to the current schema. The same root takes versioned cold
backups (`tools/database/db_backup.py`): content-addressed objects and
one complete manifest per version, pushed over rsync alone to a
repository that needs nothing but rsync — any version restores from it,
into an empty directory, after every object is hashed. The full
machinery — concepts, the two-state model, invariants, operations — is
expanded in [docs/database.md](docs/database.md):

```bash
python tools/database/db_status.py <db>                        # two-state status, all families
python tools/database/db_transfer.py export <db> --name pick --families parsec --mh "-1.0:0.0"
python tools/database/db_transfer.py rsync <db> --name pick --destination user@host:/path/db/
python tools/database/db_transfer.py merge <source-db> <target-db>
python tools/database/db_transfer.py verify <db> --plan <db>/export/pick/transfer.json
python tools/database/db_transfer.py refresh <db>
python tools/database/db_transfer.py migrate-manifests <db> --apply
python tools/database/db_backup.py backup <db> --destination user@host:/path/backups/stellariso/
python tools/database/db_backup.py verify <db> --destination user@host:/path/backups/stellariso/
python tools/database/db_backup.py restore --destination user@host:/path/backups/stellariso/ --target <empty-dir>
```

```python
stellariso.merge_database("subset-db", "target-db")  # the copy channel, from Python
stellariso.refresh_database("target-db")  # regenerate the root artifacts
```

What the sources publish (verified live 2026-10-11/10-15, padova 2026-11-10/11-12; all sizes exact):

- MIST: v1.2 (full + basic isochrones, vvcrit 0.0/0.4) and v2.5 (full
  isochrones, vvcrit 0.0/0.4) — the isochrone theory products; the
  per-photometric-system repackages and the EEPS track tarballs are out
  of scope. Upstream publishes no checksums; sha256 is computed at
  download and recorded.
- Legacy Padova: two static CDS/VizieR catalog directories — `padova/1994`
  (Bertelli et al. 1994, `J/A+AS/106/275`: six per-(Z,Y) tables,
  post-AGB/WD sequences included) and `padova/2000` (Girardi et al. 2000,
  `J/A+AS/141/371`: one grid table plus its characteristic-point summary
  that anchors the phase classification). The original host is dead; the
  build tries the native trees of the VizieR hosts in a fixed order
  (the ADAC mirror, the canonical CDS host, China-VO, IUCAA, INASAN) and
  records the URL that served each file — no two hosts are assumed to
  serve identical bytes. Both in-scope directories total ~3.8 MB; sha256
  computed at download and recorded per file.
- PARSEC: no isochrone packages exist. The official CMD web form computes
  isochrone tables server-side on request and is scriptable when given
  the complete current field set (verified 2026-10-14); the declared
  acquisition design is the [blueprint](docs/parsec/blueprint.md) — one
  cell per combination of every form field that changes the isochrone
  (track set, [M/H], rotation, Reimers eta, TP-cycle resolution,
  circumstellar dust, LPV prescription) wherever that field is
  effective: 162,468 designed cells,
  each carrying a fine log-age grid and a linear young-age grid in one
  directory. The current fetch stage commits to a subset (eta 0.0/0.2/
  0.4, canonical dust and LPV; primary sets at full [M/H] extent,
  secondary sets sparsely first): 471 cells, 942 submissions. Every
  archived table keeps its exact complete payload and the server's own
  header echo, so the identical request can be replayed;
  `tools/database/db_status.py` measures any database against the blueprint and
  reports each product as complete or incomplete, part by part.

See [docs/data-sources.md](docs/data-sources.md) for the full source
registry, verification dates, and known caveats.

## Interpolation policy

- Within one isochrone: `linear` or `pchip` along `initial_mass` (or any
  monotonic coordinate), with an audit record of the bracketing nodes and
  their phases. Extrapolation is not provided and raises.
- Across isochrones (age, composition): **not provided**.
  Exact and nearest selection only; nearest warns and records what was
  substituted.

## Documentation

- [Architecture](docs/architecture.md) — the two-layer model, the
  registry, the database, parameters, provenance, backends.
- [Database management](docs/database.md) — the local database's whole
  machinery: designs and family adapters, the two-state model, the v2
  MANIFEST and its upgrade, build/status/refresh, merge, export,
  verify, the rsync transport, and versioned cold backup.
- [Data sources](docs/data-sources.md) — verified upstream sources and
  their caveats.
- [Surveyed sources not included](docs/surveyed-sources.md) — model
  sources that were surveyed and left out (the Padova 2008 generation),
  with the dated observations behind the decision.
- [The CMD 3.9 web form](docs/parsec/cmd-form.md) — the complete wire-level
  documentation of the PARSEC isochrone form: every field, the output
  formats, and the protocol pitfalls.
- [The PARSEC acquisition blueprint](docs/parsec/blueprint.md) — the
  declared full design of the form-computed database: cells, grids,
  fixed parameters, fetch tiers, and the two-state status report.
- [Unified parameters](docs/unified-parameters.md) — the unified
  vocabulary and every source's mapping into it, generated from the
  registry data file.
- Physics spot-checks: `python tools/database/check_mist_physics.py FILE...`
  (closure relations, mass monotonicity, implied RGB Reimers efficiency)
  and `python tools/database/check_padova_physics.py FILE...` (gravity closure,
  FLUM-inversion monotonicity and residuals, current-vs-initial mass).

## Tests

```bash
pytest                # offline suite (network tests deselected)
pytest -m network     # live catalog-URL checks (6 MIST), both Padova products built end to end, one live CMD form job
```

Fixtures under `tests/data/` derive from real upstream data where
possible: MIST isochrone excerpts and CMD form captures (result page,
real table excerpt, empty-table failure shape). See the fixture READMEs.
