# Data sources

This document records the verified upstream sources behind a stellariso
database. Each source entry states its class following the priority
order: model-team origin first, official archives second, scientific
archives third, third-party packages last.

All URL verifications below were performed live on 2026-10-11 (every catalog URL is re-checked by `pytest -m network`); entries added later carry their own verification status inline. Sources that were surveyed and left out are recorded in [surveyed-sources.md](surveyed-sources.md).

## Acquisition policy

- Data is acquired as the source publishes it. Where a source offers
  complete official packages, those packages — the whole published matrix
  — are downloaded, never hand-picked subsets of them.
- Where a source's only isochrone channel is an official computation
  service (the PARSEC CMD web form), that service is driven
  programmatically and every table is archived with its complete
  acquisition record: the exact ordered request payload, the server's own
  header echo, checksums, and timestamps.
- Upstreams publish no checksums for any of the packages below; sha256 is
  computed at download time and recorded in each MANIFEST, so database
  contents are verifiable forever after.

## MIST

- Model family: MIST (MESA Isochrones and Stellar Tracks), based on MESA.
- Official site: https://mist.science/ — the canonical data host. The
  historical host `waps.cfa.harvard.edu/MIST/data/` still resolves but is
  a 302 alias of `https://mist.science/data/` (verified 2026-10-11); the
  catalog uses the canonical URLs.
- Isochrone products entry page: `https://mist.science/model_grids.html#isochrones` — the packaged model grids page whose isochrone sections link the tarball directories under `/data/` (page verified 200 live 2026-11-10).
- `/data/` holds exactly two version directories: `tarballs_v1.2/` and
  `tarballs_v2.5/` (no v1.0/v1.1/v2.0 tarballs exist; the older links on
  the resources page are dead upstream).

### Published packages (all HEAD-verified 200; exact sizes in the catalog)

| Release | Product | Contents | Size |
|---|---|---|---|
| v1.2 | `vvcrit{0.0,0.4}_full_isos` | full isochrones (79-col theory), 15 [Fe/H] × 107 ages each | 692,503,712 / 628,221,896 B |
| v1.2 | `vvcrit{0.0,0.4}_basic_isos` | basic isochrones (25-col), 15 [Fe/H] × 107 ages each | 221,507,784 / 217,044,928 B |
| v2.5 | `vvcrit{0.0,0.4}_full_isos` | full isochrones, 84 compositions × 51 ages each | 7,579,630,000 / 7,195,356,136 B |

Rotation is published only as vvcrit 0.0 and 0.4 in every directory. The
per-photometric-system isochrone repackages (24 systems for v1.2, 27 for
v2.5) and the EEPS evolutionary-track tarballs are excluded from the
catalog: synthetic photometry is out of scope and stellariso consumes
isochrone products only. Raw MESA work directories live separately on
Zenodo and are not track tables.

### File formats

- Isochrone tarballs (`.txz`): one `.iso` file per composition; v1.2
  tarballs sit directly under `tarballs_v1.2/`, v2.5 one level deeper
  under `tarballs_v2.5/isos/`. `.iso` files: `#`-commented header; one
  `number of EEPs, cols` line per isochrone age block (usable as block
  boundaries); column names on the `# EEP` line; whitespace-separated
  rows; each block's age is carried by `log10_isochrone_age_yr`.
- The EEPS track tarballs (`.txz`, one `NNNNNM.track.eep` file per
  initial mass) are out of scope: stellariso catalogs isochrone products
  only; no track reader exists.
- Bolometric-correction tables are published separately under
  `data/BC_tables/v1/*` and `v2/*` (out of scope).

### Not used: interpolation web form

`https://mist.science/iso_form.php` accepts a plain POST and returns a
zip with one `.iso` covering requested (version, rotation, [Fe/H],
[a/Fe], age list). It works (verified end-to-end 2026-10-11) and is not
needed: MIST publishes complete isochrone packages, which carry the same
model data from the model team's own pipeline. A server-side subset
computed by the form's interpolation machinery adds nothing over the
published tarballs, so stellariso acquires the packages.

### Scientific references

- Choi, J., et al. 2016, ApJ, 823, 102 (MIST models and isochrones)
- Dotter, A. 2016, ApJS, 222, 8 (MIST isochrone/EEP methodology)
- Paxton, B., et al. 2011-2018 (MESA instrument papers)

## PARSEC / Padova

- Model family: PARSEC (PAdova and TRieste Stellar Evolution Code) with
  the COLIBRI extension for the TP-AGB.
- Official site: https://stev.oapd.inaf.it.
- PARSEC tracks database (data portal): `https://stev.oapd.inaf.it/PARSEC/tracks_database.html` — under the `/PARSEC/` directory the CMD form links as "Tables of evolutionary tracks". The track archives reached from it are out of scope; isochrones are acquired through the CMD web form below. URL recorded 2026-11-10 from the CMD form's own link; the page itself has not been read live.

### CMD web form (the isochrone channel)

PARSEC publishes no isochrone packages. Its isochrones are computed by
the official CMD web form (`https://stev.oapd.inaf.it/cgi-bin/cmd`,
multipart POST to the versioned endpoint `/cgi-bin/cmd_3.9`), which
stellariso drives programmatically through the request-layer client
`stellariso.models.parsec.cmd_form` (CLI:
`tools/database/fetch_parsec_isochrones.py`). The form's complete wire-level
documentation — every field, output layout, protocol pitfalls — is
[cmd-form.md](parsec/cmd-form.md); the declared acquisition design built on
it is [blueprint.md](parsec/blueprint.md).

The form is scriptable — verified live 2026-10-14 with an honest
non-browser User-Agent — under a strict wire protocol the client encodes:

- The payload must be the COMPLETE current field set: every field the
  live form's HTML declares, the isochrone-range fields under their
  `isoc_`-prefixed names, every checkbox name additionally declared in
  repeated `.cgifields` entries (the CGI.pm unchecked-vs-absent
  protocol), and `submit_form` last. Payloads with stale field names or
  missing fields are accepted and run without any error but return
  header-only tables — zero data rows (the silent failure mode the
  client guards against at payload validation, live-form drift check,
  and zero-row refusal).
- One submission can request a whole age × metallicity grid
  (`isoc_lagelow/lageupp/dlage`, `isoc_metlow/metupp/dmet` ranges); the
  job runs synchronously (seconds to minutes) and the result page links
  the table under `/tmp/` with about 2 h retention.
- The output table's `#` header echoes the release chain (e.g.
  "isochrones based on PARSEC release v1.2S +  COLIBRI S_37 + S_35 +
  PR16"), the CMD version, and the physics switches; the client archives
  that echo together with the exact ordered payload, timestamps, and the
  file's sha256 in a sidecar acquisition record.

The PARSEC track archives are out of scope: isochrones are acquired as
the model team's own form computes them, which is closer to the
published product than any local reconstruction from tracks.

### What each track set's tables state and contain

Verified 2026-12-25 on the mirrored tables of every fetch-stage product
(471 products, 942 tables; `output.dat` is the log-age table,
`output_linear.dat` the linear-age one).

**The release.** Every table's header states its release in one of two
sentences: `# isochrones based on PARSEC release <chain>` — the four
COLIBRI chains and v2.0, where the release is the whole chain as printed
(`v1.2S +  COLIBRI S_37 + S_35 + PR16`, `v1.2S + COLIBRI release PR16,
as in Marigo et al. 2017`, `v2.0`) — or `# PARSEC isochrones, release
v1.0 (Bressan et al. 2012)` — the v1.0 and v1.1 sets, where the version
alone is the release (`v1.0`, `v1.1`). The reader takes the release from
that sentence, every MANIFEST records it, and a fetched table is refused
unless its header carries its set's sentence. A product is addressed by
its release (`parsec/v2.0`) or by its set key — the collection
directory, `parsec/v1.2S_COLIBRI_web` — the form to use for the long
chain strings; every entry that takes a model accepts both (`db.grid`,
`db.product`, `construct`, `open_grid`). One set holds one product per
composition and per value of the other axes, so
`db.grid("parsec/<release or set key>", label="mh_p0.0")` opens one
product. A grid over several products of one set is built from their
directories: `construct("parsec/v1.2S_COLIBRI_web",
paths=[db.root / "parsec/v1.2S_COLIBRI_web" / label for label in
("mh_p0.0", "mh_p0.1")])` — a directory stands for the tables the
reader recognizes under it, and the compositions become the
`initial_z` axis.

**Columns.** 17 for the three reduced sets `v1.2S_no_colibri`, `v1.1`
and `v1.0` (`Zini` through `label`, then `mbolmag` and the LSST ugrizY
magnitudes: no TP-AGB or period columns); 34 for `S_35`, `S_07` and
`PR16` and 36 for the web chain (`McoreTP`, `C_O`, `period0`–`period4`,
`pmode`, `Mloss`, `tau1m`, surface and central abundances, then
`mbolmag` and one photometric system); 219 for v2.0 (the same physical
columns plus the rotation quantities `Teff0`, `omega`, `angvel`,
`vtaneq`, `angmom`, `Rpol`, `Req`, and the UBVRIJHK photometry in
magnitude and intensity forms).

**Phase content.** The sets without COLIBRI — `v2.0`,
`v1.2S_no_colibri`, `v1.1`, `v1.0` — carry labels 0–7 only: no table of
these sets holds a TP-AGB (8) or a post-AGB (9) row, and their
isochrones end on the early AGB. v2.0 publishes the period, `pmode`,
`Mloss` and `tau1m` columns but no TP-AGB rows for them to describe:
COLIBRI is a v1.2S-only option of the form, so v2.0 goes with
`track_colibri=no`. TP-AGB and post-AGB rows exist in the four COLIBRI
chains only (labels 0–9).

**The phase labels of v1.0 and v1.1.** The `label` column of these two
sets does not follow the CMD scheme (the stage table in
[parsec/cmd-form.md](parsec/cmd-form.md)), on every archived table: at
every age the main-sequence rows of low and intermediate mass carry 0
(pre-main-sequence) instead of 1; from log(age/yr) ≈ 7.4 to ≈ 9.2 (the
edges vary with the set and the composition: 7.40–7.48 to 9.06–9.22)
every isochrone consists of label-0 rows only — 81 to 92 of the 177
isochrones of a table — although its rows run from the lowest mass
through the giants (up to 9.5 Msun at the youngest of these ages); at
older ages only label 4 (core helium burning) appears beside 0. The
isochrones' structure (masses, luminosities, gravities) is that of a
complete isochrone up to the early AGB. stellariso keeps the labels
verbatim and the unified `phase` repeats them; reading a v1.0 or v1.1
table warns (`PhaseMappingWarning`) and the set's provenance carries
the statement. The same two sets are marked unavailable on the form
(stated 2026-12-03); the archived tables were computed on 2026-10-17.

**Young ages.** In the linear-age tables of every set (10⁵ to
4.0×10⁶ yr) the youngest isochrones, those below about 6 Myr, carry
label 0 on every row, the most massive stars included (343 Msun on the
3 Myr isochrone of the web set): the source's labels, kept as printed.

**Age values.** The log-age tables' `logAge` column carries the server's
own numbers: exact to the fifth decimal from 6.60 to 8.30, then drifting
by up to 5×10⁻⁵ (8.32001, 9.00002, 10.12005), so an exact selection at
log age 9.0 finds no isochrone — `selection="nearest"` returns 9.00002
with its warning. The linear-age tables' values are log10 of the
10⁵-yr steps (5.00000, 5.30103, … 6.60206).

**Gzip.** The server gzips every output above 50 MB whatever
`output_gzip` says, under the plain `output.dat` name: all 297 archived
v2.0 log-age tables are gzip files (4.97 GB as stored) and every other
table is plain. A table is stored exactly as served, its MANIFEST
records the sha256 of the stored bytes, and the reader detects gzip by
content.

### TLS note

`stev.oapd.inaf.it` serves HTTPS with a ZeroSSL certificate whose
intermediate CA (`ZeroSSL RSA DV SSL CA 2`, issued by Sectigo's R46 root,
valid to 2035) is missing from the handshake. The genuine intermediate is
bundled with the package (`models/parsec/ZeroSSLRSADVSSLCA2.crt`) and
appended to the standard trust store at build time — certificate
verification stays on; it is never disabled.

### Third-party redistributions (fallback references)

- FSPS (github.com/cconroy20/fsps) ships PARSEC isochrones in its own
  reduced column format under `ISOCHRONES/PARSEC/`. This is a processed
  derivative, not the native product; recorded as a potential third-party
  fallback, not as a primary source.
- No CDS/VizieR or Zenodo deposit of PARSEC isochrone tables exists
  (checked 2026-10-11; the only Zenodo hits are third-party interpolated
  subsets). `pleiadi.oapd.inaf.it` hosts historical (pre-2006/07) tracks
  only.

### Composition conventions (from the CMD form and FAQ)

- PARSEC v1.2S: scaled-solar composition following
  `Y = 0.2485 + 1.78 Z`; present-day solar metal content `Z_sun = 0.0152`.
- `[M/H] = 0` on the CMD form returns `Z = 0.014711`, not the
  present-solar `Z = 0.01524`; the offset is intrinsic to the PARSEC
  metallicity zero-point (documented in the CMD FAQ).
- Track sets on the form (stated 2026-12-03): v1.2S 0.0001≤Z≤0.06
  (−2.2≤[M/H]≤+0.5); v1.1 and v1.0 are listed but marked unavailable
  (v1.0 was the only set reaching Z = 0.07); v2.0 0.0001≤Z≤0.03 with
  rotation, and the form states "Reimers is not applied for PARSEC v2.0
  tracks" — the `eta_reimers` field has no effect there. The full field
  and per-set table is in [parsec/cmd-form.md](parsec/cmd-form.md).

### Scientific references

- Bressan, A., et al. 2012, MNRAS, 427, 127 (PARSEC)
- Chen, Y., et al. 2014, MNRAS, 444, 2525 (low masses down to 0.1 Msun)
- Tang, J., et al. 2014 (massive stars up to ~350 Msun)
- Chen, Y., et al. 2015, MNRAS, 452, 1068; Fu, X., et al. 2018, MNRAS,
  476, 496 (v1.2S revisions)
- Marigo, P., et al. 2013, MNRAS, 434, 488 (COLIBRI)
- Marigo, P., et al. 2017, ApJ, 835, 77 (PARSEC 1.2S + COLIBRI PR16 isochrones)
- Pastorelli, G., et al. 2019, 2020 (revised TP-AGB isochrones)
- Nguyen, C. T., et al. 2022, A&A, 665, A126; 2025, A&A, 701, A258
  (PARSEC v2.0, rotating)

## Legacy Padova (padova/1994, padova/2000)

The two pre-PARSEC Padova isochrone generations, published as static CDS/VizieR catalog directories — not on any live model-team site.

- padova/1994 — Bertelli, G., et al. 1994, A&AS, 106, 275; VizieR catalog `J/A+AS/106/275`. Six fixed-width tables (`table1`..`table6`), one per published (Z, Y): Z = 0.0004/0.001/0.004/0.008/0.02/0.05 with Y = 0.23/0.23/0.24/0.25/0.28/0.352; log(age/yr) 6.60–10.30; 0.6–120 Msun; isochrones extend past the AGB tip to the white-dwarf stage after the planetary-nebula phase. The rows state neither composition nor release — the catalog ReadMe's file list is the composition authority, so the canonical file names are required.
- padova/2000 — Girardi, L., et al. 2000, A&AS, 141, 371; VizieR catalog `J/A+AS/141/371`. One fixed-width table `isochron.dat` (every isochrone of the grid: Overshoot {0,1} × Z {0.0004, 0.001, 0.004, 0.008, 0.019 solar, 0.03} × log(age) 7.80–10.25 step 0.05; 0.15–7 Msun; ZAMS to TP-AGB or carbon ignition, no post-AGB rows) plus `isochsum.dat`, the characteristic-point summary whose G1 stage labels anchor the derived phase field. The Overshoot=0 set exists at solar composition only (classical Schwarzschild criterion). `isochsum.dat` additionally carries 17 rows of two isochrones that `isochron.dat` does not hold (Overshoot 0, Z 0.03, log(age) 8.05 and 8.10): they match no block.
- Original site `pleiadi.pd.astro.it` (credited in both ReadMes) is effectively dead; the VizieR archives are the data of record.
- Channel: each file is tried on the native VizieR trees in a fixed order — the ADAC mirror over plain HTTP (`http://vizier.nao.ac.jp/ftp/cats/J/A+AS/{106/275,141/371}/`, the default), the canonical cdsarc host (`https://cdsarc.cds.unistra.fr/ftp/cats`), China-VO (`http://vizier.china-vo.org/ftp/cats`), IUCAA, INASAN — and the URL that served it is recorded in its MANIFEST (the hosts are peers: the order is which is asked first, and no host's copy is preferred). The CfA and IDIA mirrors serve no native `/ftp/cats/` tree of these catalogs, so they are not in the order. The ADAC mirror's tree and the China-VO tree have served all ten in-scope files byte-identical to the catalog's sha256 values (ADAC 2026-11-10 and 2026-11-12; China-VO 2026-12-03). The live network test builds both products end to end through this order.
- Upstream publishes no checksums; sha256 was computed at download, recorded per part in the release catalog and each MANIFEST.
- Out of scope, recorded in the catalog's exclusions: the 2000 track tables (`mstracks`, `hbtracks`), surface compositions, SSP colors, and the 1994 postscript renderings (`z*.pst`) of tables already acquired.
- Composition convention: both releases publish Z, and the composition selection coordinate is that native Z. [Fe/H] is a recorded derived parameter, never a selection axis, and the two releases convert differently: padova/1994 uses the paper's own definition (Bertelli et al. 1994, Sect. 6.2, eq. 9: `log Z = log(X/X_sun) + log Z_sun + [Fe/H]` with X_sun = 0.70, Z_sun = 0.020 and X = 1 − Y − Z of each table's published composition; the paper's linear fit eq. 11 `[Fe/H] = 1.024 log Z + 1.739` reproduces it to 0.016 dex over Z ≤ 0.008 and the paper notes the relation flattens beyond Z = 0.05); padova/2000 states no [Fe/H] relation, so its value is stellariso's own `log10(Z/0.019)` at the ReadMe's solar composition "[Z=0.019, Y=0.273]". The two part by up to 0.04 dex at the lowest Z; consumers querying in [Fe/H] convert with the recorded relation and parameters themselves.
- Reader-level conventions are declared in the unified-parameter registry: padova/1994's initial_mass inverts the tabulated FLUM Salpeter integral (A=1, α=2.35), current mass branches M/Mwind per the ReadMe note, logL uses the declared Mbol_sun = 4.77 zero point (derived exactly from the same group's 2000 paired columns), logg is the stated closure, and phase follows stellariso-derived shape rules (RGB tip at the end of the first ascent — the first local luminosity maximum that is the brightest and the reddest point so far on the red-giant branch and is followed within 12 rows by a departure of at least 0.03 dex toward bluer temperature, whatever the depth of the drop at the tip; checked against the padova/2000 source-labelled RGBt points on all 266 fully anchored isochrones, every one within 2 rows; AGB onset at the first row of the final run rising a calibrated amount above the post-ignition trough — six rises, one per metallicity and age cell, calibrated on padova/2000's source-labelled EHeb anchors (218 of the 266 anchored isochrones within one row), a documented extrapolation below log age 7.8; where no such point exists — the most massive stars of the youngest isochrones, which cross to the yellow side without a red-giant branch — the giant rows are 'unknown' with a warning; not documented by the source — see the registry's transformation text); padova/2000's phase follows the isochsum characteristic points. `tools/database/check_padova_physics.py` validates the closure relations, mass monotonicity, and inversion residuals on any file.

### Scientific references

- Bertelli, G., Bressan, A., Chiosi, C., Fagotto, F., Nasi, E. 1994, A&AS, 106, 275
- Girardi, L., Bressan, A., Bertelli, G., Chiosi, C. 2000, A&AS, 141, 371
- Iglesias, C. A., Rogers, F. J., Wilson, B. G. 1992, ApJ, 397, 717 (opacities; the 1994 table2 set uses Huebner et al. 1977 instead)

## Format notes relevant to readers

- MIST `.iso` files: `#`-commented header; one `number of EEPs, cols`
  line per isochrone age block; column-name line starts with `# EEP`;
  rows are whitespace-separated floats; the age of each row is carried by
  the `log10_isochrone_age_yr` column.
- CMD 3.9 isochrone tables (the layout real outputs use): `#`-commented
  header whose first line states the CMD version; per-row columns `Zini`
  `MH` `logAge` `Mini` `int_IMF` `Mass` `logL` `logTe` `logg` `label`
  (stage: 0=PMS, 1=MS, 2=SGB, 3=RGB, 4/5/6=CHEB stages, 7=EAGB, 8=TP-AGB,
  9=post-AGB) `McoreTP` `C_O` ... plus the photometric magnitudes; every
  isochrone block is introduced by a repeated column-name comment line and
  the file ends with `#isochrone terminated`.
- The CMD 3.9 `Mloss` column is the instantaneous mass-loss rate in
  Msun/yr, negative while the star loses mass — not a cumulative mass,
  which the tables give as `Mini - Mass`. Verified on the 129 mirrored
  COLIBRI tables (2026-12-25; 2.1 million TP-AGB rows): every value is
  negative; along one TP-AGB the magnitude sawtooths with the
  thermal-pulse cycles in step with the luminosity (about 1e-8 to 1e-6
  Msun/yr at log age 9.8, solar Z) while `Mini - Mass` rises from 0.14
  to 0.55 Msun; the per-phase medians are 3e-13 (main sequence), 3e-10
  (RGB, the header's Reimers law), 2e-8 (early AGB) and 1e-6 to 2e-6
  (TP-AGB); `-1.0e-30` marks the post-AGB placeholder rows; in the S_07,
  S_35 and web sets the TP-AGB rate reaches 1e-3 to 5 Msun/yr near the
  tip of the most luminous tracks (9 rows above 1 Msun/yr, all in S_07)
  — upstream values, preserved verbatim. Marigo et al. (2017) list the
  mass-loss rate among the tabulated TP-AGB properties, and the help
  page's predecessor column `logMdot` is "the log10 of the mass loss
  rate in Msun/year"; no page of the service defines `Mloss` itself.
- Older CMD isochrone tables (the documented Girardi-readme layout, no
  version echo): `log(age/yr)`, `M_ini`, `M_act`, `logL/Lo`, `logTe`,
  `logG`, magnitudes, `int_IMF`, `C/O`, `M_hec`, `logMdot`, with
  per-isochrone `Z=/Y=/X=` block headers. Reading is version-anchored:
  the file's own version echo selects the parser; both layouts are
  accepted, and no layout is guessed for an unanchored file.
- Legacy Padova tables (both fixed-width, no comment headers): the 2000
  `isochron.dat`/`isochsum.dat` pair (Lrecl 142/94, ReadMe byte
  definitions; the Overshoot/Z/age columns carry the grid axes) and the
  1994 `table1`..`table6` (Lrecl 106; composition only from the
  catalog's documented file list). Blocks are consecutive rows of one
  (Overshoot, Z, age) — 2000 — or one log(Age) — 1994; ages run
  oldest-first in the 1994 files.
