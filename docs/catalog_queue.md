# Catalogue queue

Updated after the first verified normalized Hipparcos/Rust import. This combines the current acquisition plan with the older downloader menu; legacy entries have not been silently promoted into immediate requirements.

| Catalogue / product | Identifier | Role | Status / order |
| --- | --- | --- | --- |
| Bright Star Catalogue, fifth preliminary edition | `V/50/catalog` / HEASARC BSC5P | Bright-star identity and V/component/variability reference | Downloader and complete candidate verified; existing app remains on its current merged data plus pinned BSC reference |
| Hipparcos main catalogue, ESA 1997 | `I/239/hip_main` | First expanded astrometric/photometric dataset | Full download, normalized measurement tables and first Rust import verified; candidate only |
| Gaia DR4 source selections | `gaiadr4.gaia_source` | Main expansion of the nearby 3D population and deeper sky | Full G ≤12 (3,052,346 rows) and nearby SNR ≥10 (1,864,797 rows) verified as a separate raw candidate; quality review selects 190,782 nearby static 3D candidates; Gaia v2 normalization/Rust import verified; independent catalogue selection available |
| StarHorse 2023 / APOGEE DR17 corrected | `J/A+A/673/A155/apogee17` | Complementary spectro-photo-astrometric distances across the published survey footprint | [Bounded downloader and 9,979-record sample verified](starhorse_apogee.md); 185/192 cells and nine distance ranges; native fields/percentiles and complete-index evidence; separate candidate, pending normalizer and release-aware DR4 crossmatch |
| Tycho-2 | `I/259/tyc2` | Optional millions-of-directions sky expansion and crosschecks | Planned after Gaia pilot if it fills an identified coverage need; preserve BT/VT and multipart IDs |
| Hipparcos new reduction, 2007 | `I/311/hip2` | Optional revised astrometry for the Hipparcos population | Planned optional adapter; retain original photometry and distinguish the two astrometric releases |
| Tycho original catalogue | `I/239/tyc_main` | Historical crosschecks and identifiers | Legacy list; deferred, with Tycho-2 preferred for the initial expansion |
| Henry Draper catalogue | `III/135` | Spectral classifications and HD identities | Legacy enrichment list; deferred until a specific spectral-data requirement |
| APASS DR9 | `II/336` | Additional optical photometry | Legacy enrichment list; deferred until a defined band/coverage need |

The historical identifiers above come from `archive/python_scripts/DB-download-hippacarus.py`; its code is not reused as a trusted downloader. Exact files/tables and current service metadata must be checked when implementing each deferred adapter. Catalogue acquisition is separate from selecting a measurement, crossmatching components, deriving distances, or activating an app dataset.

Targeted **Hipparcos double/multiple and variability annexes/notes** are additional products to acquire when resolving component photometry or variable stars; the completed main-table download does not include them. Gaia spectra/epoch photometry and image products also remain separate, on-demand work. No full Gaia release mirror is planned.

The first Gaia acquisition retained two independent complete query selections: [G ≤12 solar-sky candidates](plans/gaia_dr4_sky_g12.adql) and [measured parallax ≥10 mas, SNR ≥10 nearby candidates](plans/gaia_dr4_nearby_100pc_snr10.adql). For future tiers, count and partition before fetching; keep release metadata, null/quality flags, exact IDs and G/BP/RP bands. Neither is a complete physical census or a direct Johnson V naked-eye selection. Their deduplicated union can later feed a separately reviewed normalized candidate.

See the [acquisition contract](catalog_acquisition_plan.md), [implemented Hipparcos downloader](hipparcos_downloads.md) and [normalized format/importer](normalized_catalogue.md).

The [Gaia guide and measured estimate](gaia_downloads.md) now document the raw nearby selection's unexpectedly large count and the separately selectable SNR ≥10 pilot. The defaults do not silently apply that filter or bypass the row/space budgets.


## Complementary archives for parallel acquisition

The Gaia coverage worker uses the ESA TAP endpoint. Bounded downloads from independent archive services can run alongside it, using a shared allocation and the same 100 GiB free-space floor. StarHorse/APOGEE DR17 now has an implemented bounded downloader; the first verified sample completed alongside Gaia. The other products remain researched candidates. The [shared 7+1 GiB allocation](starhorse_apogee.md#shared-disk-limits) preserves the original 8 GiB acquisition cap.

| Priority | Archive/product | Contribution | Selection and integration requirements |
| --- | --- | --- | --- |
| 1 for Galactic structure | [StarHorse with APOGEE/other spectroscopic surveys](https://data.aip.de/projects/aqueiroz2023.html), also [APOGEE DR19 StarHorse VAC](https://www.sdss.org/dr19/data_access/value-added-catalogs/?vac_id=10014) | Spectro-photo-astrometric distances, extinction and stellar parameters; valuable disc/bulge tracers | Start with one published survey table or a bounded sky/distance selection. Preserve model priors, posterior intervals, units and survey selection. Distances use Gaia plus spectroscopy/photometry; they are not independent geometric parallaxes. DR3/EDR3 IDs need a release-aware DR4 crossmatch; preserve alternate distance measurements on overlap. |
| 1 for overlays | [NASA Exoplanet Archive PS and PSCompPars](https://exoplanetarchive.ipac.caltech.edu/docs/TAP/usingTAP.html) | Planet-host overlays and provenance, matching the existing exoplanet objective | Fetch native VOTables plus schema/counts; keep per-parameter references and errors. PS includes multiple published solutions; composite rows can mix references. Deduplicate host systems and retain planet identities; unknown host distances remain sky-only. Count/budget before acquisition. |
| 2 for distant tracers | [OGLE Collection of Variable Stars](https://ogledb.astrouw.edu.pl/~ogle/OCVS/index.php) | Cepheid/RR Lyrae positions, periods, VI photometry and variability classes in surveyed disc/bulge fields | Catalogue tables first; leave light curves for on-demand use. Period/photometry alone are not verified 3D distances: use a published distance product or document/calibrate an extinction-aware distance model before External eligibility. |

Tycho-2 remains useful for catalogue history and optical sky completeness. It contributes directions and photometry rather than a new precise Galactic-distance census. Crossmatching, distance review and explicit layer labels precede any merged render dataset. All candidates retain Current as the application default.
