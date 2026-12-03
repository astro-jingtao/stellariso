# Surveyed sources not included

This document records model sources that were surveyed for inclusion and are not part of stellariso. It exists so that a later reader knows the survey happened, what was found, and why the source stayed out, without repeating the work. Nothing here is a plan: no entry is scheduled for inclusion, and none becomes a TODO by being listed.

Reachability statements carry the date they were observed, because mirror and host availability changes; a statement without a date is not evidence. The sources stellariso does include are in [data-sources.md](data-sources.md).

## Padova 2008 generation (Bertelli et al. 2008 / 2009, Marigo et al. 2008)

The Padova isochrone generation between padova/2000 and PARSEC.

### What it is

- Three papers: Bertelli et al. 2008, A&A 484, 815 (arXiv:0803.1460; 0.15–2.5 Msun tracks and the static isochrones); Bertelli et al. 2009, A&A 508, 355 (arXiv:0911.2419; the 2.5–20 Msun tracks); Marigo et al. 2008, A&A 482, 883 (arXiv:0711.4922; the TP-AGB phase). PARSEC begins with Girardi et al. 2010 and Bressan et al. 2012 and is a new code.
- Compositions: 39 (Z, Y) pairs with Z = 0.0001, 0.0004, 0.001, 0.002, 0.004, 0.008, 0.017, 0.040, 0.070, several Y per Z at the higher metallicities (Z = 0.070 with Y = 0.30, 0.34, 0.40, 0.46). This is a two-dimensional composition axis, which no included family has. Solar point Z = 0.017. Reimers η defaults to 0.35 (paper I, Sect. 2.7).
- Static isochrone files: log(age/yr) 9.00–10.15 only, step 0.05 (paper I, Sect. 5.4: "Every file contains isochrones with ~10.15 <= Log Age <= ~9.0"). The younger isochrones were produced only through the YZVAR web form. 16 columns: logAge, logL, logTeff, logg, Mi, Mcur, FLUM, UBVRIJHK, C.P. The C.P. column is a 1/2 flag marking the start and end of the TP-AGB — the only stage marker in the files, weaker than padova/2000's isochsum characteristic points; there is no per-row phase column.
- Tracks: 1276 files under `ms/`, `hb/`, `agb/` (VizieR table listing).

### Where it lives (observed 2026-12-03 from this network)

- VizieR `J/A+A/484/815` and `J/A+A/508/355` exist. The CfA mirror (`vizier.cfa.harvard.edu`) serves the catalog pages and `asu-tsv` table dumps (table1: 9 Z rows mapping to `iso/zZZZZyYY.dat`; tracks: 1276 rows) with HTTP 200, and returns 404 on every `/ftp/cats/` native-tree path, so no ReadMe and no `.dat` file can be fetched from it.
- The ADAC mirror (`vizier.nao.ac.jp`) — the verified channel for padova/1994 and padova/2000 — timed out on every path (root included); the canonical CDS host (`cdsarc.cds.unistra.fr`) timed out as well. No native-tree VizieR mirror answered. The same held on 2026-12-02.
- INAF Padova server (`stev.oapd.inaf.it`; TLS chain needs the ZeroSSL root certificate the package ships): the YZVAR form and database return 404 (2026-12-02 and 2026-12-03); `dustyAGB07/` (last modified 2008-04-04) still describes static isochrone tables "to be prepared" with an empty link; the CMD form (3.9 and 3.1 both 200) states that the older track sets (Girardi et al. 2010, Marigo et al. 2008, Girardi et al. 2000, Bertelli et al. 1994) are not in CMD v3.2+ and are retrievable with CMD v3.1 as `gi10a`, `gi10b`, `ma08`, `gi2000`. The Bertelli 2008/2009 isochrones were never a CMD option.
- Papers: all three arXiv abstracts return 200 (2026-12-03).

### Why it is not included

- Its only coverage beyond the included families is Z = 0.06–0.07 at log age >= 9. PARSEC v1.2S reaches Z = 0.06 ([M/H] +0.5); PARSEC v1.0 reached 0.07 and is marked unavailable on the CMD form.
- The young metal-rich isochrones — the main use of a Z = 0.07 grid — were never published as static files; the form that produced them is gone.
- The phase field would have to be derived from scratch on an archive whose only stage marker is a TP-AGB flag, with no source-labelled anchors to calibrate against (padova/2000's isochsum has none here).
- No native-tree mirror is reachable to verify the file layout from a ReadMe; one ReadMe would settle it.

### Scientific references

- Bertelli, G., Girardi, L., Marigo, P., Nasi, E. 2008, A&A, 484, 815
- Bertelli, G., Nasi, E., Girardi, L., Marigo, P. 2009, A&A, 508, 355
- Marigo, P., Girardi, L., Bressan, A., et al. 2008, A&A, 482, 883
