# Unified parameters and field mappings

This document records the unified vocabulary every data source maps into, each source's own fields and physical parameters, and the mapping between the two layers. It is generated from the registry data files: `src/stellariso/registry/unified_parameters.json` holds stellariso's own definitions (unified fields, coarse stages, physical parameters), and each family's characteristics and mappings live in `src/stellariso/models/<family>/unified_parameters.json` next to its `catalog.json`. The library code loads and validates them as one registry — the backends read their field specs, phase mappings, and static parameter knowledge from it.

Regenerate the repository copy after editing the registry:

```bash
python tools/generator/generate_parameter_docs.py
```

## Unified evolutionary stages

The coarse stage vocabulary shared by all sources. Native phase codes map into these; unmapped codes resolve to `unknown` with a warning, never to a guess.

- `pre_main_sequence`
- `main_sequence`
- `subgiant`
- `red_giant_branch`
- `core_helium_burning`
- `early_asymptotic_giant_branch`
- `thermally_pulsing_asymptotic_giant_branch`
- `post_agb`
- `white_dwarf`
- `wolf_rayet`
- `unknown`

## Unified field vocabulary

| Unified field | Unit | Representation | Description |
|---|---|---|---|
| `initial_mass` | solMass | linear | initial (age-zero) mass of the star whose evolution the row samples |
| `current_mass` | solMass | linear | actual stellar mass at this point, including the mass-loss history |
| `log_luminosity` | dex(solLum) | log | log10 luminosity in solar units |
| `log_effective_temperature` | dex(K) | log | log10 effective temperature |
| `log_surface_gravity` | dex(cm / s2) | log | log10 surface gravity |
| `log_radius` | dex(solRad) | log | log10 radius in solar units |
| `phase` | — | linear | unified coarse evolutionary stage (see the stage vocabulary below); derived from the native phase code through a versioned mapping |
| `native_phase` | — | linear | the product's own evolutionary-stage code, preserved verbatim |
| `eep` | — | linear | equivalent evolutionary phase number (MIST EEP sampling) |
| `effective_temperature` | K | linear | effective temperature (10 ** log_effective_temperature) |
| `radius` | solRad | linear | stellar radius (10 ** log_radius) |
| `mass_loss_rate` | Msun/yr | linear | stellar mass-loss rate as a signed quantity; mapped only where the native convention is signed (MIST: negative while the star loses mass) |
| `log_mass_loss_rate` | — | log | log10 of the (positive) mass-loss rate in Msun/yr; kept in native representation where the source prints a positive log quantity (PARSEC logMdot) |
| `he_core_mass` | solMass | linear | helium-core mass |
| `he_core_mass_tp` | solMass | linear | H-exhausted core mass on the TP-AGB (0 before the TP-AGB) |
| `imf_integral` | — | linear | integral of the selected IMF (number of stars, normalised to 1 Msun of initially formed stars) from 0 up to the current initial mass |
| `c_over_o` | — | linear | photospheric C/O ratio |
| `co_core_mass` | solMass | linear | carbon-oxygen (He-exhausted) core mass |

## Physical parameter vocabulary

Physical parameters a model product can carry. The role a parameter plays in a specific source (axis, fixed, derived, implicit, not applicable) is listed per source below; the value notions — available grid values, fixed values, selection pins — stay separate in the API.

| Parameter | Unit | Convention | Description |
|---|---|---|---|
| `log_age` | dex(log10(age/yr)) | — | log10 of the isochrone age in years |
| `initial_mass` | solMass | — | initial (age-zero) stellar mass; the axis an isochrone product varies within one composition |
| `initial_feh` | dex | [Fe/H] of the initial composition | initial metallicity as [Fe/H] |
| `initial_z` | — | mass fraction | initial metal mass fraction Z |
| `initial_helium` | — | mass fraction | initial helium mass fraction Y |
| `alpha_fe` | dex | [a/Fe] | alpha enhancement of the initial composition |
| `initial_rotation` | — | v_initial / v_critical (surface equatorial) | initial rotation ratio |
| `eta_reimers` | — | Reimers efficiency | RGB Reimers mass-loss efficiency |
| `mixing_length` | — | alpha_ML | mixing-length parameter |
| `overshoot` | — | — | convective overshoot setting |
| `atomic_diffusion` | — | — | atomic-diffusion setting |

## MIST (`mist`)

Field mapping version: `1`.

- Column meanings follow the official MIST table README (README_tables.pdf): the phase column is the FSPS phase type, and the same document defines the primary EEPs used as anchors.
- MIST's RGB code (2) covers the subgiant branch and the RGB together; it maps to red_giant_branch rather than splitting it.
- Phase 6 (postAGB) spans post-AGB through the white-dwarf cooling sequence; it maps to post_agb and must not be read as an enumerated WD population.
- Mass-loss sign convention: star_mdot is negative while the star is losing mass. The unified mass_loss_rate is mapped only for MIST because of this signed convention.
- current_mass context: MIST v1.2 uses Reimers-type RGB winds with efficiency anchored near eta ~ 0.1 and Blocker-type AGB winds.

### Isochrone tables (`isochrones`)

#### Field mappings

| Unified field | Native source | Origin | Transformation | Notes |
|---|---|---|---|---|
| `eep` | `EEP` | native | — | — |
| `initial_mass` | `initial_mass` | native | — | mass at age zero of the model whose isochrone point this row interpolates |
| `current_mass` | `star_mass` | native | — | actual (wind-reduced) mass at this point; MIST v1.2 uses Reimers-type RGB winds with efficiency anchored near eta ~ 0.1 and Blocker-type AGB winds |
| `log_effective_temperature` | `log_Teff` | native | — | — |
| `effective_temperature` | `log_Teff` | transformed_native | 10 ** x | — |
| `log_luminosity` | `log_L` | native | — | — |
| `log_surface_gravity` | `log_g` | native | — | — |
| `log_radius` | `log_R` | native | — | — |
| `radius` | `log_R` | transformed_native | 10 ** x | — |
| `native_phase` | `phase` | native | — | FSPS phase code as printed by MIST |
| `phase` | `phase` | derived | MIST FSPS phase code mapped to unified coarse stages; codes 1, 7, 8 are not used by MIST | — |
| `mass_loss_rate` | `star_mdot` | native | — | stellar mass-loss rate; negative means the star is losing mass (MIST sign convention) |
| `he_core_mass` | `he_core_mass` | native | — | — |

#### Phase mapping

| Native code | Meaning | Unified stage |
|---|---|---|
| -1 | pre-main sequence (FSPS phase type) | `pre_main_sequence` |
| 0 | main sequence | `main_sequence` |
| 2 | subgiant + red giant branch | `red_giant_branch` |
| 3 | core helium burning | `core_helium_burning` |
| 4 | early AGB | `early_asymptotic_giant_branch` |
| 5 | thermally pulsing AGB | `thermally_pulsing_asymptotic_giant_branch` |
| 6 | post-AGB through WD cooling | `post_agb` |
| 9 | Wolf-Rayet (documented MS/WR overlap caution for very massive stars) | `wolf_rayet` |

#### Primary EEP anchors

| Anchor | EEP number |
|---|---|
| PMS | 1 |
| ZAMS | 202 |
| IAMS | 353 |
| TAMS | 454 |
| RGB_TIP | 605 |
| ZACHeB | 631 |
| TACHeB | 707 |
| TPAGB_START | 808 |
| POST_AGB | 1409 |
| WDCS | 1710 |

#### Physical parameters

| Parameter | Role | Value / source | Notes |
|---|---|---|---|
| `log_age` | axis (varies across the published grid) | file values `log_age` | — |
| `initial_feh` | axis (varies across the published grid) | file values `initial_feh` | initial metallicity as [Fe/H]; the published v1.2 tarball suite uses a fixed set, form-generated files can be effectively continuous |
| `alpha_fe` | axis (varies across the published grid) | file values `alpha_fe` | — |
| `initial_rotation` | axis (varies across the published grid) | `0.0, 0.4` | rotation values published for the MIST v1.2 isochrone suite (separate tarballs per v/vcrit); the header of each file states which one it holds |
| `initial_helium` | fixed (known value for the whole product) | file value `initial_helium` | initial helium mass fraction (MIST Y-Z grid point) |
| `initial_z` | fixed (known value for the whole product) | file value `initial_z` | initial metal mass fraction (MIST Y-Z grid point) |
| `mixing_length` | implicit (used by the model, not recoverable) | — | MESA calibrates alpha_ML on the Sun; value not in data |
| `overshoot` | implicit (used by the model, not recoverable) | — | not_reported |
| `atomic_diffusion` | implicit (used by the model, not recoverable) | — | not_reported |

### Scientific references

- Choi, J., Dotter, A., Conroy, C., et al. 2016, ApJ, 823, 102 (bibcode `2016ApJ...823..102C`)
- Dotter, A. 2016, ApJS, 222, 8 (bibcode `2016ApJS..222....8D`)
- Paxton, B., et al. 2011, ApJS, 192, 3 (MESA I) (bibcode `2011ApJS..192....3P`)

## padova (`padova`)

Field mapping version: `1`.

- Sources are the two static CDS/VizieR catalogs, not the model team's site: padova/2000 = J/A+AS/141/371 (Girardi et al. 2000), padova/1994 = J/A+AS/106/275 (Bertelli et al. 1994); the original host pleiadi.pd.astro.it is effectively dead. Both catalogs publish no checksums; sha256 is computed at download and recorded.
- Neither archive carries per-row evolutionary-stage columns. padova/2000 phases are anchored on the source's own isochsum.dat characteristic points (its G1 stage labels: TO, RGBb, RGBt, BHeb, EHeb, 1TP, AGBt, Cb); padova/1994 phases are derived by stellariso's own shape rules over the isochrone's own columns — declared here, empirically locked on the full archive, with the AGB onset calibrated on padova/2000's source-labelled characteristic points (the source documents no stage vocabulary at all). Both mappings are declared derived and versioned by mapping_version.
- The files state neither composition nor release in their content: padova/1994 tables carry no header and no Z column, so each table's (Z, Y) comes from the catalog ReadMe's documented file list and the canonical file names table1..table6 are required; padova/2000 carries its Z and Overshoot as columns but its Y-per-Z pairing and the solar identification (Z=0.019) come from the ReadMe text.
- [Fe/H] is a recorded conversion, never a selection coordinate. padova/1994 uses the paper's own definition (eq. 9 of Bertelli et al. 1994: log Z = log(X/X_sun) + log Z_sun + [Fe/H], X_sun = 0.70, Z_sun = 0.020) evaluated on each table's published (Z, Y); padova/2000 states no [Fe/H] relation, so its value is stellariso's own log10(Z/0.019) at the ReadMe's solar composition. The two conversions differ (by up to 0.04 dex at the lowest Z) and are never shared across releases.
- padova/2000 isochrones start at the ZAMS and end at the thermally pulsing AGB or carbon ignition (no post-AGB/WD rows); padova/1994 isochrones extend beyond the AGB tip to the white-dwarf stage after the planetary-nebula phase (paper abstract).
- padova/2000 Mact can exceed Mini by up to ~5e-5 Msun on 1,177 of 64,381 rows — a print-precision artifact of Mact's F6.4 format against Mini's F10.8, not a physics violation; assertions must use the file's precision.
- padova/1994 current mass M is non-monotonic within an isochrone by construction (ReadMe Note 1: it drops at the RGB-to-ZAHB and AGB-to-post-AGB transitions under the mass-loss prescription); initial_mass is recovered by inverting the tabulated FLUM and is non-decreasing in every published block.
- padova/1994 star mass is M where Mwind = 0 and Mwind where Mwind > 0 (ReadMe Note 2: for massive stars the actual mass is the wind-reduced value; Mwind is printed only in the youngest isochrones).
- The Reimers eta of both releases' RGB mass loss is stated in the papers, not in the catalog ReadMes, and is recorded from the paper texts: padova/2000 fixes eta = 0.4 (Girardi et al. 2000, Sect. 4); padova/1994 states 0.35 for low-mass stars rising gradually to 1 for intermediate-mass stars without a functional form (Bertelli et al. 1994, Sect. 3), so that entry stays implicit with the paper statement in its description rather than a single assumed value.

### isochrones_2000 (`isochrones_2000`)

#### Field mappings

| Unified field | Native source | Origin | Transformation | Notes |
|---|---|---|---|---|
| `initial_mass` | `Mini` | native | — | initial mass of the star whose evolution the row samples (Mini column) |
| `current_mass` | `Mact` | native | — | actual mass including the mass-loss history (Mact column); can exceed Mini by up to ~5e-5 Msun through F6.4 print rounding |
| `log_luminosity` | `logL` | native | — | — |
| `log_effective_temperature` | `logTeff` | native | — | — |
| `effective_temperature` | `logTeff` | transformed_native | 10 ** x | — |
| `log_surface_gravity` | `logg` | native | — | — |
| `phase` | `isochsum.dat Stage anchors` | derived | stage boundaries at the isochsum.dat characteristic-point initial masses of this isochrone (G1 labels): rows below M_TO are main_sequence; subgiant starts at M_TO; red_giant_branch at M_RGBb (or Brg); core_helium_burning at M_RGBt (or Tip, or BHeb); early_asymptotic_giant_branch at M_EHeb; thermally_pulsing_asymptotic_giant_branch at M_1TP. Interior markers (Te-m, Te-M, L-M, L-m) are not boundaries; a missing anchor extends the previous stage; rows beyond the last anchor keep it (massive isochrones end at C-ignition, Cb, and stay in the last AGB stage — the unified vocabulary has no carbon-ignition stage). Requires the isochsum.dat companion next to isochron.dat | derived, not a source column: no per-row phase exists; the source's own isochsum.dat characteristic points anchor the stage boundaries |
| `native_phase` | — | missing | — | no per-row phase column exists; the source's own stage labels appear only at isochsum.dat characteristic points and anchor the derived phase |
| `log_radius` | — | missing | — | no radius column is published; log_surface_gravity carries the size information the unified vocabulary needs |
| `eep` | — | missing | — | isochrones are tabulated in initial mass, not EEPs |

#### Phase mapping

| Native code | Meaning | Unified stage |
|---|---|---|

#### Physical parameters

| Parameter | Role | Value / source | Notes |
|---|---|---|---|
| `log_age` | axis (varies across the published grid) | file values `log_age` | log10(age/yr) as printed per row (F5.2); 7.80 to 10.25, step 0.05, in every (Overshoot, Z) column of the grid |
| `initial_z` | axis (varies across the published grid) | file values `initial_z` | exact metallicity value of the isochrone (Z column); six published values 0.0004 to 0.03 |
| `initial_helium` | axis (varies across the published grid) | file values `initial_helium` | one Y per published Z, from the ReadMe description ([0.0004,0.23], [0.001,0.23], [0.004,0.24], [0.008,0.25], [0.019,0.273] solar, [0.03,0.30]); not tabulated in the data file |
| `overshoot` | axis (varies across the published grid) | file values `overshoot` | the Overshoot column: 1 = models with a moderate amount of convective overshoot (the whole grid), 0 = solar-comparison set computed with the classical Schwarzschild criterion (solar Z only) |
| `initial_feh` | derived (stated relation) | file values `initial_feh`; relation `log10(initial_z / Z_ref)` (Z_ref=0.019) | stellariso's own scaled-solar conversion at fixed solar composition, anchored on the ReadMe's declared solar point [Z=0.019, Y=0.273]: neither the paper nor the ReadMe states an [Fe/H] relation for this release. Differs from the hydrogen-fraction definition the 1994 paper uses (eq. 9 there) by -0.036 dex at Z = 0.0004 and +0.024 at Z = 0.03 because X = 1 - Y - Z is not held at the solar value; 0 at the solar composition. Differs from padova/1994's conversion — each release declares its own; a recorded parameter, the selection coordinate is the native initial_z |
| `alpha_fe` | fixed (known value for the whole product) | `0.0` | the published composition sets are scaled-solar [Z, Y] pairs; the alpha-enhanced grids of the same generation are a separate publication (Salasnich et al. 2000) |
| `initial_rotation` | not applicable under this physics | — | the models are non-rotating; no rotation axis exists in this release |
| `eta_reimers` | fixed (known value for the whole product) | `0.4` | Reimers (1975) efficiency eta = 0.4 for RGB mass loss, applied only at isochrone construction: the tracks are computed at constant mass, the rate is integrated along the first-ascent RGB of each track, and the post-tip model mass is scaled down to the ZAHB value (Mact carries the result). The TP-AGB wind is not Reimers but Vassiliadis & Wood (1993). Stated in the paper text (Girardi et al. 2000, A&AS 141, 371, Sect. 4), not in the catalog ReadMe. |
| `mixing_length` | implicit (used by the model, not recoverable) | — | not_reported |

### isochrones_1994 (`isochrones_1994`)

#### Field mappings

| Unified field | Native source | Origin | Transformation | Notes |
|---|---|---|---|---|
| `initial_mass` | `FLUM` | derived | inversion of the tabulated Salpeter luminosity-function integral: FLUM = Mini^(1-alpha)/(1-alpha) with alpha = 2.35 and A = 1 (ReadMe note), so Mini = ((alpha-1) * \|FLUM\|)^(1/(1-alpha)); verified non-decreasing in every published block (the current-mass column is NOT, by construction) | — |
| `current_mass` | `M, Mwind` | derived | M where Mwind = 0, Mwind where Mwind > 0 (ReadMe Note 2: for massive stars the actual mass is the wind-reduced value; Mwind is tabulated only in the youngest isochrones) | — |
| `log_luminosity` | `Mbol` | derived | logL = (Mbol_sun - Mbol) / 2.5 with Mbol_sun = 4.77, the zero point of the same group's immediately following release: derivable exactly from Girardi et al. 2000's own paired logL and Mbol columns (all 64381 published rows give Mbol + 2.5 logL = 4.7700 +- 0.0003, the spread being the F6.3 print rounding of Mbol). The 1994 paper defines the MBOL column only as 'the bolometric magnitude' (Sect. 5, p. 280) and states no solar zero point anywhere in its text, so 4.77 is the constant that puts the 1994 Mbol on the same scale as the 2000 release's paired columns, with L in solar luminosities | — |
| `log_effective_temperature` | `log(Teff)` | native | — | — |
| `effective_temperature` | `log(Teff)` | transformed_native | 10 ** x | — |
| `log_surface_gravity` | `M (or Mwind), Mbol, log(Teff)` | derived | surface-gravity closure from the tabulated quantities: logg = log10(M/Msun) + 4 log10(Teff/Teff_sun) - log10(L/Lsun) + log10(g_sun) with g_sun = 10^4.438 cm/s2, Teff_sun = 5777 K, and L through the declared Mbol_sun = 4.77 chain; the constants are declared by this mapping, not stated by the source | — |
| `phase` | `shape rules over log(Teff), Mbol, M, FLUM` | derived | stellariso-derived shape rules per isochrone, declared here (the archive publishes no stage vocabulary and documents no classification): main_sequence up to the turnoff, the first log(Teff) maximum followed by a >= 0.1 dex fall (the descent toward the giants; the global maximum would misfire on the youngest isochrones whose stripped Wolf-Rayet tail is hotter than any main-sequence star); red_giant_branch (subgiant not separated, the MIST phase-2 precedent) up to the RGB tip; core_helium_burning up to the AGB onset; early_asymptotic_giant_branch until the second current-mass drop (AGB-to-post-AGB: the first mass discontinuity that breaks the luminosity by more than 0.3 dex is the RGB-to-HB jump, and every later discontinuity is the post-AGB jump whatever its luminosity break — at the lowest metallicity the post-AGB star starts up to 0.31 dex below the AGB tip); post_agb up to the tail's maximum log(Teff); white_dwarf after it; and wolf_rayet for post-turnoff rows hotter than the turnoff with initial mass above 10 Msun (stripped massive cores — the unified vocabulary's stage for them; nothing else in these isochrones can be both). The RGB tip and the AGB onset are located on the living post-main-sequence rows the Wolf-Rayet rule does not claim. The tip is the end of the first ascent: the first local luminosity maximum among those rows that is the brightest point so far, lies within 0.02 dex of the reddest log(Teff) reached so far, is a red-giant point (log(Teff) <= 3.74), and is followed within 12 rows by a point at least 0.03 dex bluer — the departure for the horizontal branch or a blue loop; consecutive rows of equal luminosity and near-equal temperature count as one point (the tables print Mbol to 0.001 mag, so the top of an ascent can appear twice) and the first of them is the tip. The trough is the lowest luminosity after the tip before it first rises above the tip's again. The physics of the rule: at helium ignition the star leaves the tip toward equal-or-bluer temperature, and the luminosity drop at the tip shrinks to nothing as the tip mass rises (0.012 dex for a 6 Msun star at Z = 0.0004), so depth is no signature of the tip; what identifies the end of the ascent is that the star has stopped reddening and brightening and then departs toward blue. Each condition removes a measured competitor: a subgiant-branch wiggle is a local maximum that is the brightest and reddest point so far, but the star keeps reddening after it (its blueward motion within the window is at most 0.02 dex; a 0.02 dex departure would admit six of them in the validated domain, while every genuine departure is at least 0.037 dex); the Hertzsprung-gap crossing of a massive star has no local maximum until its end, which lies 0.13 dex bluer than the reddest point so far (every genuine tip lies within 0.003 dex); a very massive star's yellow-supergiant turn (log(Teff) 3.759-4.009 for the 17-52 Msun stars of the youngest isochrones) is the brightest and reddest point so far with a departure but is not a red-giant point (every genuine tip of both archives is at log(Teff) <= 3.718); and an AGB thermal pulse is never reached, because the first ascent ends before it. Benchmark against the source-labelled padova/2000 archive as if unlabelled (266 isochrones carrying every characteristic-point anchor, Overshoot=1, log age 7.8-10.25; truth = the source's own RGBt point, ReadMe note G1 'tip of RGB phase', anchored to the isochrone row nearest in logL and logTeff; hit = within 2 rows): 144 of 144 in the validated domain (Z >= 0.004, log age >= 8.5), 32 of 32 at Z >= 0.004 below log age 8.5, 72 of 72 at Z < 0.004 above log age 8.5, and 18 of 18 at Z < 0.004 below log age 8.5 (one isochrone one row off, the rest exact). The depth rule this replaces (the largest descent toward equal-or-bluer temperature with a 0.1 dex floor) scored 144, 32, 72 and 2: in the last domain (Z <= 0.001, log age 7.8-8.45, tip stars 2.9-4.6 Msun) it placed the tip 46-57 rows late on thermal-pulse wiggles of the AGB on 9 isochrones and gave up on 7. Two earlier readings of the same benchmark were anchor artifacts, not locator errors: an anchor on BHeb (ReadMe: 'begin of the core helium burning phase' — the zero-age horizontal branch 1 row past the tip in the validated domain but 5-12 rows past it at intermediate mass) with a row mapping by initial mass (the isochrone's mass grid is 0.0001 Msun per row at old ages, the printed Mini has four decimals) had read 81 of 144 and 0 of 50. On the published padova/1994 archive (297 isochrones) the rule resolves 272 against the depth rule's 248 and lands on the same row wherever both resolve: 25 isochrones become resolved — 22 in the no-luminosity-signature regime (Z = 0.0004 at log age 7.2-8.4 and Z = 0.001 at 7.4-8.2; tip stars 3.1-14.2 Msun, drops 0.012-0.092 dex) and 3 near-transition-mass tips at their table's red-giant temperature (Z = 0.004 at log age 7.0, 19.8 Msun, 0.052 dex; Z = 0.008 at 6.9, 24.3 Msun, 0.064 dex; Z = 0.02 at 6.9, 21.8 Msun, 0.096 dex) — and one becomes unresolved (Z = 0.02 at log age 6.7, where the depth rule took the 35.8 Msun star's plateau end for the tip). The corrected post-AGB boundary moves the tip of the Z = 0.0004, log age 10.30 isochrone from the AGB tip to the RGB tip (its post-AGB jump breaks the luminosity by 0.304 dex and had been left unassigned, letting the giant rows run into the white-dwarf tail). The 25 unresolved isochrones are the youngest of every table — Z <= 0.001 at log age 6.6-7.1 and Z >= 0.004 at 6.6-6.9, post-turnoff stars above about 17 Msun at Z = 0.001 and 25 Msun at Z >= 0.004 — where the stars cross to the yellow side and turn back without a red-giant branch; the giant rows are classified 'unknown' with a PhaseMappingWarning, the main sequence, the Wolf-Rayet rows and the post-AGB/white-dwarf tail keep their labels, and no physical stage is assigned in their place. The landscape of the tip constants over the benchmark: the reddest tolerance gives identical results from 0.005 to 0.02 dex (0.03 admits three more padova/1994 isochrones), the departure depth is complete in all four domains only at 0.03 dex within 12 rows (0.02 admits subgiant hooks in the validated domain, 0.04-0.05 lose two to four low-metallicity old isochrones or more; a 14-row window loses one, a 10-row window two), and the red-giant limit is the midpoint of a 0.04 dex gap. The AGB onset is the first row of the final run of rows after the tip lying at least a calibrated rise above that trough (the final run, not the first crossing — a blue loop lifts the core-burning luminosity over the level and back before the AGB rises; no such row, no AGB). Central helium exhaustion leaves no feature in the tabulated columns, so the rise is a calibrated statistic rather than a source value, and one that depends on the isochrone's metallicity and age: 0.305, 0.505 and 0.380 dex at Z >= 0.004 for log age below 8.5, from 8.5 to below 9.15, and at least 9.15; 0.215, 0.480 and 0.310 dex below Z = 0.004. The three age bands are three regimes of core helium burning — quiet ignition at a flat luminosity, the secondary clump where it rises, and the horizontal branch after the helium flash — and in each the rise is larger at larger metallicity. Each value is the best single rise of its cell against the padova/2000 source-labelled EHeb anchor (most isochrones within one row, then the smallest total offset) on the 266 anchored isochrones: with them the onset lands on the anchor row in 127 and within one row in 218 (the single 0.5 dex rise: 7 and 78; within two rows 239 against 164; the worst offset 7 rows late against 11). By domain: Z >= 0.004 and log age >= 8.5, 94 on the anchor and 134 of 144 within one row, offsets -2 to +3 rows (was: median 1.5 rows late, -2 to +7); Z >= 0.004 below log age 8.5, 7 and 21 of 32, -3 to +4 (was: median 3 rows late, +2 to +7, none within one row); Z < 0.004 at log age >= 8.5, 26 and 55 of 72, -1 to +7 (was: median 4 rows late, 8 within one row); Z < 0.004 below log age 8.5, 0 and 8 of 18, +1 to +7 (was: median 6 rows late, +5 to +11). No isochrone lies further from its anchor than under the 0.5 dex rise by more than a row; 147 lie closer by more than a row. The AGB control-volume proxy (Salpeter number per row from the source's own FLUM integral x L^0.75) counted from the onset reproduces the proxy counted from the EHeb anchor with median error 0.0 % (10th-90th percentile -0.4 % .. +0.2 %) over all 266 (was -0.6 %, -3.9 % .. +0.0 %) and -0.2 % .. +0.2 % over the 144 of Z >= 0.004 and log age >= 8.5. In the two bands at log age >= 9.15 (138 isochrones) every onset is within one row of the anchor; the residual offsets are late ones in the young low-metallicity cells, where the EHeb point falls inside the bright part of a blue loop and the final run starts only after the loop's dip: 11 isochrones remain 4-7 rows late (Z = 0.0004 at log age 8.05-8.20, 8.50-8.65 and 9.10; Z = 0.001 at 8.50; Z = 0.004 at 8.05). Margins: per cell, the rises that come within two isochrones of the best count span 0.285-0.340, 0.490-0.520, 0.335-0.440, 0.180-0.240, 0.385-0.500 and 0.275-0.325 dex; the band edges are flat (the lower edge at 8.45 or 8.5 and the upper at 9.15 or 9.20 leave no isochrone further from its anchor than before by more than a row, the upper edge at 9.10 leaves one, and the lower edge at 8.55 makes the worst offset 16 rows); rises fitted on the odd age steps and scored on the even ones put 105 of 131 within one row (worst offset 7 rows). Where the anchors tie — at Z < 0.004 the rises 0.210 and 0.215 score alike below log age 8.5, and 0.295 to 0.315 alike at log age >= 9.15 — the archive the rule is applied to decides: no source-labelled EHeb point is bluer than log(Teff) 3.80 (one of 266, reddening 0.13 dex over the next 12 rows), and at 0.210 the Z = 0.0004, log age 8.40 isochrone would start its AGB on the blue side of a loop (onset at log(Teff) 3.945, reddening 0.23 dex) and at 0.295 the Z = 0.0004, log age 10.30 isochrone on its blue horizontal branch (onset at log(Teff) 3.834); at the stated rises no published isochrone does. On the published padova/1994 archive (297 isochrones, 272 with a located tip) the rule moves the AGB onset of 168 isochrones earlier (median 2 rows, at most 7) and of 1 later, leaves 67 where they were, and gives an onset to 27 young isochrones (log age 7.10-7.60) that had none under 0.5 dex (9 keep none); the 25 without an RGB tip carry 'unknown'. The rule is an extrapolation below log age 7.8, where no labelled Padova archive exists, and is calibrated on the overshoot grid only (the release's Schwarzschild-criterion comparison set is 5 rows late at its labelled block). A block whose chain does not resolve consistently (no turnoff, or fewer than two classifiable giant rows) is classified 'unknown' with a warning, never guessed. The threshold constants (0.1 / 0.3 dex, 0.02 dex, 3.74, 0.03 dex within 12 rows, the six AGB-onset rises, 10 Msun) are empirical — the turnoff, mass-drop and Wolf-Rayet values calibrated once on the full published archive, the AGB-onset rises per (Z, log age) cell on padova/2000's EHeb anchors (two of them placed by the structure of the padova/1994 archive where the anchors tie), the tip constants in the measured gaps stated above — they are not source-stated values | stellariso-derived, not a source quantity: pure shape analysis of the isochrone's own columns (the archive documents no stage classification); thresholds empirically calibrated on the full archive, the AGB onset on padova/2000's source-labelled EHeb anchor |
| `native_phase` | — | missing | — | the archive publishes no stage vocabulary at all; the derived phase is pure shape analysis of the source's own columns |
| `log_radius` | — | missing | — | no radius column is published; log_surface_gravity carries the size information the unified vocabulary needs |
| `eep` | — | missing | — | isochrones are tabulated in luminosity-function order, not EEPs |

#### Phase mapping

| Native code | Meaning | Unified stage |
|---|---|---|

#### Physical parameters

| Parameter | Role | Value / source | Notes |
|---|---|---|---|
| `log_age` | axis (varies across the published grid) | file values `log_age` | log10(age/yr) as printed per row (F6.3); 6.60 to 10.30 across the six tables (one table carries 6.60 to 10.24) |
| `initial_z` | axis (varies across the published grid) | file values `initial_z` | per-table Z from the catalog ReadMe's file list (the data files state no composition): table1 0.0004, table2 0.001, table3 0.004, table4 0.008, table5 0.02, table6 0.05 — the canonical file names are therefore required |
| `initial_helium` | axis (varies across the published grid) | file values `initial_helium` | per-table Y from the same ReadMe list: 0.23, 0.23, 0.24, 0.25, 0.28, 0.352; the table2 set is computed with Huebner et al. (1977) opacities, the rest with Iglesias et al. (1992) |
| `initial_feh` | derived (stated relation) | file values `initial_feh`; relation `log10(initial_z) - log10(X / X_ref) - log10(Z_ref) with X = 1 - initial_helium - initial_z` (X_ref=0.7, Z_ref=0.02) | the paper's own definition (Bertelli et al. 1994, Sect. 6.2, eq. 9: log Z = log(X/X_sun) + log Z_sun + [Fe/H] with X_sun = 0.70, Z_sun = 0.020), evaluated on each table's published (Z, Y) through X = 1 - Y - Z; the paper's linear fit (eq. 11, [Fe/H] = 1.024 log Z + 1.739) reproduces it to 0.016 dex over Z <= 0.008 and the paper itself notes the relation flattens beyond Z = 0.05. Differs from log10(Z/0.02) by -0.041 dex at Z = 0.0004 and +0.068 at Z = 0.05 because the hydrogen fraction falls as Z rises; 0 at the solar table. Differs from padova/2000's conversion — each release declares its own; a recorded parameter, the selection coordinate is the native initial_z |
| `alpha_fe` | fixed (known value for the whole product) | `0.0` | the published composition sets are scaled-solar [Z, Y] pairs |
| `initial_rotation` | not applicable under this physics | — | the models are non-rotating; no rotation axis exists in this release |
| `overshoot` | implicit (used by the model, not recoverable) | — | the convective-overshoot setting of the 1994 isochrone models is described in the paper text, not in the catalog ReadMe |
| `eta_reimers` | implicit (used by the model, not recoverable) | — | Reimers (1975) RGB mass loss with eta = 0.35 for low-mass stars, 'gradually increased up to eta = 1 for intermediate-mass stars, as indicated by the mass-loss rates of de Jager et al. (1988)': the paper publishes no functional form for the increase, so the efficiency on any intermediate-mass isochrone is not recoverable from the source (hence implicit). Same construction as padova/2000 (Bertelli et al. 1994, A&AS 106, 275, Sect. 3): tracks at constant mass, the rate integrated along the RGB and the post-tip mass scaled down to the ZAHB value; the TP-AGB is followed with the analytical scheme of Renzini (1977), with the same mass-dependent Reimers rate (Girardi et al. 1996, A&AS 117, 113, Sect. 5, describing this generation's construction and repeating the 0.35-to-1 statement). None of this is stated in the catalog ReadMe. |
| `mixing_length` | implicit (used by the model, not recoverable) | — | not_reported |

### Scientific references

- Girardi, L., Bressan, A., Bertelli, G., Chiosi, C. 2000, A&AS, 141, 371 (bibcode `2000A&AS..141..371G`)
- Bertelli, G., Bressan, A., Chiosi, C., Fagotto, F., Nasi, E. 1994, A&AS, 106, 275 (bibcode `1994A%26AS..106..275B`)

## PARSEC / Padova (`parsec`)

Field mapping version: `1`.

- Column names follow the CMD isochrone-table format (see the reader module).
- Stage labels follow the official CMD FAQ, which itself cautions that labels are approximate and not carefully checked for all masses and metallicities.
- Mass-loss sign convention difference: MIST's star_mdot is negative while the star loses mass; CMD's logMdot is log10 of the (positive) rate. Both are preserved natively; the unified signed mass_loss_rate is mapped only for MIST, and PARSEC keeps logMdot under log_mass_loss_rate to avoid a silent sign/representation change.

### CMD isochrone tables (documented layout) (`cmd_table`)

#### Field mappings

| Unified field | Native source | Origin | Transformation | Notes |
|---|---|---|---|---|
| `initial_mass` | `M_ini` | native | — | initial (age-zero) mass of the isochrone point |
| `current_mass` | `M_act` | native | — | actual mass including the mass-loss history (Reimers RGB winds with the eta stated in the file header) |
| `log_luminosity` | `logL/Lo` | native | — | — |
| `log_effective_temperature` | `logTe` | native | — | — |
| `log_surface_gravity` | `logG` | native | — | — |
| `native_phase` | `label` | native | — | CMD evolutionary stage label (approximate per the official FAQ) |
| `phase` | `label` | derived | CMD stage label mapped to unified coarse stages | — |
| `imf_integral` | `int_IMF` | native | — | — |
| `c_over_o` | `C/O` | native | — | photospheric C/O ratio (ZAMS value printed before the TP-AGB) |
| `he_core_mass_tp` | `M_hec` | native | — | H-exhausted core mass on the TP-AGB (0 before it) |
| `log_mass_loss_rate` | `logMdot` | native | — | log10 of the mass-loss rate in Msun/yr (positive quantity; meaningful mainly on the TP-AGB) |

#### Phase mapping

| Native code | Meaning | Unified stage |
|---|---|---|
| 0 | pre-main sequence | `pre_main_sequence` |
| 1 | main sequence | `main_sequence` |
| 2 | subgiant branch | `subgiant` |
| 3 | red giant branch | `red_giant_branch` |
| 4 | core He burning, stage I | `core_helium_burning` |
| 5 | core He burning, stage II | `core_helium_burning` |
| 6 | core He burning, stage III | `core_helium_burning` |
| 7 | early AGB | `early_asymptotic_giant_branch` |
| 8 | thermally pulsing AGB | `thermally_pulsing_asymptotic_giant_branch` |
| 9 | post-AGB | `post_agb` |

#### Physical parameters

| Parameter | Role | Value / source | Notes |
|---|---|---|---|
| `log_age` | axis (varies across the published grid) | file values `log_age` | — |
| `initial_z` | — | file values `initial_z`; only when {'available': 'initial_z'} or — | — |
| `initial_helium` | derived (stated relation) | relation `Y_p + dYdZ * initial_z` (Y_p=0.2485, dYdZ=1.78) | scaled-solar helium enrichment law of the PARSEC v1.2S grid (stated on the CMD form) |
| `alpha_fe` | fixed (known value for the whole product) | `0.0` | scaled-solar (CAF09) composition; the CMD v1.2S products carry no alpha enhancement |
| `initial_rotation` | not applicable under this physics | — | PARSEC v1.2S tracks are non-rotating; rotation exists only in the PARSEC v2.0 products |
| `eta_reimers` | fixed (known value for the whole product) | file value `eta_reimers`; only when {'available': 'eta_reimers'} | RGB Reimers mass-loss efficiency (file header) |
| `mixing_length` | implicit (used by the model, not recoverable) | — | not_reported |

### CMD 3.9 web-form isochrone tables (`cmd_table_3_9`)

- Real CMD 3.9 output layout (verified against server-computed tables, 2026-10-14): per-row columns Zini MH logAge Mini int_IMF Mass logL logTe logg label McoreTP C_O period0..period4 pmode Mloss tau1m X Y Xc Xn Xo Cexcess Z plus the photometric-system magnitudes; every isochrone block is introduced by a REPEATED column-name comment line (no per-block Z=/Y=/X= headers exist) and the file ends with '#isochrone terminated'.
- X and Y are the CURRENT surface H and He mass fractions; Y drifts along the isochrone (dredge-up, AGB) and equals the initial helium at the ZAMS, confirming the enrichment law used for the derived initial_helium parameter.
- Zini and MH state the initial metallicity and [M/H] of the isochrone (constant within a block; MH = 0 returns Z = 0.014711, not the present-solar 0.01524).
- Mloss is the instantaneous mass-loss rate in Msun/yr, negative while the star loses mass - the mass-loss rate Marigo et al. (2017) list among the tabulated TP-AGB properties, tabulated in every phase (the file header: Reimers on the RGB). Verified on the tables (2026-12-25): along one TP-AGB it sawtooths with the thermal-pulse cycles in step with the luminosity (about 1e-8 to 1e-6 Msun/yr at log age 9.8, solar Z) while the cumulative mass lost, the pair Mini - Mass, rises monotonically; the per-phase medians run 3e-13 (main sequence), 3e-10 (RGB), 2e-8 (early AGB), 1e-6 to 2e-6 (TP-AGB); -1.0e-30 marks every post-AGB placeholder row. In the S_07, S_35 and web sets the TP-AGB rate reaches 1e-3 to 5 Msun/yr near the tip of the most luminous tracks (9 rows above 1 Msun/yr, all in S_07) - upstream values, preserved verbatim.
- No unified mapping exists for log_mass_loss_rate in this layout (the real 3.9 vocabulary has no logMdot column), and Mloss and tau1m stay under their native names as well.
- period0..period4, pmode, Xc, Xn, Xo, Cexcess, and the actual surface Z are preserved natively without unified mappings.

#### Field mappings

| Unified field | Native source | Origin | Transformation | Notes |
|---|---|---|---|---|
| `initial_mass` | `Mini` | native | — | initial (age-zero) mass of the isochrone point |
| `current_mass` | `Mass` | native | — | actual mass including the mass-loss history (Reimers RGB winds with the eta stated in the file header) |
| `log_luminosity` | `logL` | native | — | — |
| `log_effective_temperature` | `logTe` | native | — | — |
| `log_surface_gravity` | `logg` | native | — | — |
| `native_phase` | `label` | native | — | CMD evolutionary stage label (approximate per the official FAQ) |
| `phase` | `label` | derived | CMD stage label mapped to unified coarse stages | — |
| `imf_integral` | `int_IMF` | native | — | — |
| `c_over_o` | `C_O` | native | — | photospheric C/O ratio (ZAMS value printed before the TP-AGB) |
| `he_core_mass_tp` | `McoreTP` | native | — | H-exhausted core mass on the TP-AGB (0 before it) |

#### Phase mapping

| Native code | Meaning | Unified stage |
|---|---|---|
| 0 | pre-main sequence | `pre_main_sequence` |
| 1 | main sequence | `main_sequence` |
| 2 | subgiant branch | `subgiant` |
| 3 | red giant branch | `red_giant_branch` |
| 4 | core He burning, stage I | `core_helium_burning` |
| 5 | core He burning, stage II | `core_helium_burning` |
| 6 | core He burning, stage III | `core_helium_burning` |
| 7 | early AGB | `early_asymptotic_giant_branch` |
| 8 | thermally pulsing AGB | `thermally_pulsing_asymptotic_giant_branch` |
| 9 | post-AGB | `post_agb` |

#### Physical parameters

| Parameter | Role | Value / source | Notes |
|---|---|---|---|
| `log_age` | axis (varies across the published grid) | file values `log_age` | — |
| `initial_z` | axis (varies across the published grid) | file values `initial_z` | initial metal mass fraction, stated per row by the Zini column |
| `initial_helium` | derived (stated relation) | relation `Y_p + dYdZ * initial_z` (Y_p=0.2485, dYdZ=1.78) | scaled-solar helium enrichment law of the PARSEC v1.2S grid (stated on the CMD form); the table's own Y column equals it at the ZAMS |
| `alpha_fe` | fixed (known value for the whole product) | `0.0` | scaled-solar (CAF09) composition; the CMD v1.2S products carry no alpha enhancement |
| `initial_rotation` | not applicable under this physics | — | PARSEC v1.2S isochrones are non-rotating; rotation exists only in the PARSEC v2.0 products |
| `eta_reimers` | fixed (known value for the whole product) | file value `eta_reimers`; only when {'available': 'eta_reimers'} | RGB Reimers mass-loss efficiency (file header) |
| `mixing_length` | implicit (used by the model, not recoverable) | — | not_reported |

### Scientific references

- Bressan, A., Marigo, P., Girardi, L., et al. 2012, MNRAS, 427, 127 (bibcode `2012MNRAS.427..127B`)
- Marigo, P., Bressan, A., Nanni, A., Girardi, L., Pumo, M. L. 2013, MNRAS, 434, 488 (bibcode `2013MNRAS.434..488M`)
- Marigo, P., Girardi, L., Bressan, A., et al. 2017, ApJ, 835, 77 (bibcode `2017ApJ...835...77M`)
- Chen, Y., Girardi, L., Bressan, A., et al. 2014, MNRAS, 444, 2525 and 2015, MNRAS, 452, 1068
- Pastorelli, G., et al. 2019, MNRAS, 485, 5666 and 2020, MNRAS
