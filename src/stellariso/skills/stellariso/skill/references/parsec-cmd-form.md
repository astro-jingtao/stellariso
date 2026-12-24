# Fetching PARSEC isochrones through the CMD web form

Read this file before driving the form, or when a hand-downloaded table
must enter a database.

## Why a form client

PARSEC publishes no isochrone packages. The official CMD web form
computes isochrone tables server-side on request and is the only
official isochrone channel; stellariso drives it programmatically
(`stellariso.models.parsec.cmd_form`) with a complete acquisition
record of every request. The request layer speaks the form's own field
names (the wire vocabulary); semantic choices live in your code.

## The client

```python
from stellariso.models.parsec.cmd_form import CmdFieldSet, CmdFormClient

client = CmdFormClient()  # cmd_version="3.9"; check_form=True by default
```

`check_form=True` GETs the live form before submitting and verifies
every payload field name against it — the upstream once renamed the
isochrone range fields, and a stale payload runs "fine" while returning
an empty table. Timeouts (`submit_timeout`, `download_timeout`) bound
the synchronous job and the output download.

## The field set

```python
fields = CmdFieldSet.from_overrides(
    isoc_isagelog=1, isoc_lagelow="9.0", isoc_lageupp="10.0", isoc_dlage="0.5"
)
```

`from_overrides` starts from the complete default field set and applies
your overrides: every name must be a field the current form defines,
every value must be inside the form's own vocabulary (closed sets,
numeric bounds, ordered ranges), and the result must remain complete —
the payload defects that make the CGI silently return header-only
tables. Age grids: `isoc_isagelog=1` selects the log10(age/yr) grid
(`isoc_lagelow`/`isoc_lageupp`/`isoc_dlage`); `isoc_isagelog=0` the
linear young-age grid (`isoc_agelow`/`isoc_ageupp`/`isoc_dage`).

## Submit, download, record

```python
from pathlib import Path

job = client.submit(fields)  # CmdJob — completed submission
out = client.fetch_output(job)  # CmdOutput — the downloaded table
Path("output1.dat").write_bytes(out.content)
```

- `fetch_output` refuses header-only tables (`CmdFormError`, zero data
  rows) — the guard for the form's silent failure mode.
- `out.text()` decodes the table (gunzipped when the payload is gzip);
  `out.sha256` pins the exact bytes.
- `out.record()` is the full acquisition record, JSON-ready: the exact
  ordered payload, the submission and retrieval times, the output URL,
  the checksum, the row count, and the server's own header echo.
  Saving it beside the table (for example as a `.json` sidecar) keeps
  the request replayable and the data citable.

## Reading a fetched table

```python
import stellariso

parsec = stellariso.construct("parsec/v1.2S +  COLIBRI S_37 + S_35 + PR16", paths=["output1.dat"])
```

The release string is whatever the files state about themselves;
discover it with `stellariso.open_grid(path).identity.release` and
construct with `"parsec/" + that release` — or name the set by its
collection directory (the set key), which every entry takes in place of
the release and spares the long chain. From a database:
`construct("parsec/v1.2S_COLIBRI_web", database=db, label="mh_p0.0")` —
a set holds one product per composition and physics variant, so
`label=` picks one. Several products of one set as one grid come from
their directories: `construct("parsec/v1.2S_COLIBRI_web",
paths=[db.root / "parsec/v1.2S_COLIBRI_web" / "mh_p0.0", ...])` (a
directory stands for the tables under it; the compositions become the
`initial_z` axis).

## What each set's tables contain

Verified on the archived tables (the full statement is in the
repository's `docs/data-sources.md`):

- The release is stated in one of two header sentences:
  `# isochrones based on PARSEC release <chain>` (the COLIBRI chains
  and v2.0) or `# PARSEC isochrones, release v1.0 (Bressan et al.
  2012)` (the v1.0 and v1.1 sets — their releases are `v1.0` and
  `v1.1`).
- TP-AGB and post-AGB rows (labels 8 and 9) exist in the four COLIBRI
  chains only. `v2.0`, `v1.2S_no_colibri`, `v1.1` and `v1.0` end on
  the early AGB: v2.0 publishes the period and `Mloss` columns but no
  TP-AGB rows for them to describe (COLIBRI is a v1.2S-only option).
- The phase labels of the v1.0 and v1.1 tables do not follow the CMD
  scheme: main-sequence rows carry 0 (pre-main-sequence), and from
  log age about 7.4 to 9.2 every isochrone is label-0 rows only.
  Reading such a table warns (`PhaseMappingWarning`); the unified
  `phase` repeats the source's labels. Do not use these two sets for
  phase-resolved work.
- v2.0 log-age tables above 50 MB are served gzipped under the plain
  `output.dat` name and stored as served; the reader detects gzip by
  content.
- The log-age values carry the server's numbers: from log age 8.32 on
  they drift by up to 5×10⁻⁵ (9.00002, not 9.0), so an exact selection at
  `log_age=9.0` finds no isochrone — use `selection="nearest"` (it warns
  and records the substitution) or a tabulated value.

## Politeness and scale

The endpoint is a small public host: wait between submissions
(`build_database` does this via `form_pause`, default 5 s) and submit
only cells you need. A database build driven over the blueprint's
committed cells is the supported way to fetch at scale.

## Related channels

- CLI fetch outside Python: `tools/database/fetch_parsec_isochrones.py`
  (`--isoc_isagelog 1 --isoc_lagelow 9.0 ...`) — ships with the
  repository checkout, not with the installed package.
- Tables downloaded by hand in a browser enter a database through
  `stellariso.database.core.register_local_product(database, family,
  release, label, files=..., note=...)` — checksummed at registration, with an
  explicit acquisition note stating exactly how the files were produced.
- Live form round-trips are covered by the package's network-marked
  tests; they are excluded from the default offline test run.
