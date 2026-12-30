# Gaia galaxy feasibility audit

This audit pauses display-sampling feature work to ask whether the stored
scientific data can reveal the Milky Way's spiral structure. The main question
is the quality and selection of the evidence, rather than the number of GPU
points. Existing downloads, original catalogues and the Current startup default
are preserved.

The recorded run is in
[`full-archive-feasibility-20261225T1450Z`](../data/processed/galaxy_preview_verification/full-archive-feasibility-20261225T1450Z/).
Its input list pins the database snapshot published at 14:34 UTC on
25 December 2026: 1,800,566,759 bulk source rows and 898,044,670 AP rows.
The database union then held 1,802,169,012 Gaia IDs, including earlier indexed
selections. Later database refreshes and downloads have higher counts; they do
not alter this pinned diagnostic. AP rows overlap source rows and are never
added to the star count.

The completed [measured assessment](../data/processed/galaxy_preview_verification/full-archive-feasibility-20261225T1450Z/assessment.md)
and [four-panel overview](../data/processed/galaxy_preview_verification/full-archive-feasibility-20261225T1450Z/overview.png)
show the result: **863,710,415** qualifying native model-distance sources,
with **77.3% within 5 kpc of the Sun** and **82.8% within 1 kpc of the plane**.
The formal-precision subset has **99,493,893** records, **99.54% within 5 kpc**.
The stored reconstruction is flattened, but its face-on counts do not establish
a complete spiral pattern. This supports changing the scientific tracer and
distance-validation work ahead of further sampling refinements.

## Reproducible full-archive diagnostic

```sh
OPENBLAS_NUM_THREADS=1 OMP_NUM_THREADS=1 ./.venv/bin/python -u \
  scripts/audit_gaia_galaxy_feasibility.py \
  --output data/processed/galaxy_preview_verification/full-archive-feasibility-NEW

./.venv/bin/python -m unittest discover -s tests -p test_gaia_feasibility.py -v

# Rebuild the readable overview from saved integer maps without rescanning data:
./.venv/bin/python scripts/plot_gaia_feasibility.py \
  data/processed/galaxy_preview_verification/full-archive-feasibility-NEW
```

The output directory must be new. The script pins the explicit archive products
in one read-only database snapshot. It processes every pinned source row and
every pinned AP row, rechecks SHA-256, native units, row counts, strict int64
identity ordering and disjoint identity ranges, and joins the products by exact
Gaia source ID. It reads one native region at a time. No billion-row join or
new XYZ catalogue is written. A live 20 GiB working reserve protects the user's
10 GiB physical free-space floor.

Every qualifying record contributes once to the count maps. There is no viewer
LOD, random prefix, equal quota, expansion weighting, interpolation, smoothing,
new distance estimate, synthetic star or fitted spiral arm. The diagnostic uses
native ICRS coordinates and GSP-Phot distances; it independently checks the
coordinate conversion against Astropy. It adopts the viewer's reference guide:
Sun at (-8.2,0,0) kpc, centre guide at (0,0,0), and no solar-height correction.
That guide convention is not a new measurement of the Galactic centre.

The wide maps have 100 pc pixels. The local maps have 25 pc pixels. Frames have
explicit half-open bounds and separate in-frame counters. Stars outside those
frames still contribute to the full population statistics and distance shells.
Colour scales are logarithmic observed counts, individually scaled by panel.
They are not luminosity maps, corrected physical densities or empty-volume
measurements.

The current Galaxy viewer also uses equal-size star glyphs (with an illustrative
BP-RP palette). It is a catalogue point display, rather than a calculation of
how much light each star would contribute to an external observer. A convincing
external-galaxy photograph and an observed star-number map are different
validation targets; changing glyph brightness cannot establish missing arms.

The input scope is the full **indexed native bulk archive** at the pinned time.
The small earlier named selections can contain Gaia IDs not yet present in
that archive snapshot; they contribute to the database's union count but are
not appended to these maps. This scope is recorded rather than silently mixing
their distinct distance selections into the bulk reconstruction. New downloads
after the pinned snapshot are also outside this particular reproducible render.

Outputs:

- `inputs.json`: pinned native paths, URLs, checksums, receipts and DB metadata.
- `progress.json`: local progress during the scan.
- `report.json`: exact row accounting, selection definitions, shell/sky counts,
  whole-population geometry and coordinate-check error.
- `count-maps.npz`: actual integer count maps for all six selections.
- `full-archive-face-edge.png` and `local-hot-star-check.png`: unsmoothed plots.
- `overview.png`: readable four-panel summary from the same saved count maps.
- `pipeline-audit.json`: additional download/coverage/default-input checks.

## Interpret the selections carefully

The broad map requires native stellar probability >=0.9, a valid ICRS direction
and a finite positive native source GSP-Phot distance. Unknown distances remain
excluded. The matched subset additionally requires an identical AP distance
and a finite positive ordered lower/value/upper interval.

The formal-precision subset requires an interval half-width/value <=20% and
native parallax/error >=10. The stricter astrometry subset also requires finite
RUWE <=1.4 and a non-null false native `unreliable_astrometry` flag. These are
explicit diagnostic cuts, not a certificate of physical distance accuracy. They
preferentially retain nearby stars, so a more local filtered plot is expected.

The exploratory hot subset requires GSP-Phot Teff >=10000 K and logg >=3.5.
It is **not** a validated OB catalogue, does not assign individual ages, and
does not reproduce any published hot-star sample. It excludes hot evolved
low-gravity stars and can include bad temperature/stellar-model solutions.
Its role is to test how strongly a plausible tracer selection changes the
picture, before building a proper scientifically validated tracer product.

## Scientific constraints and the next milestone

Gaia's main DR4 source table has 2,000,033,276 rows. The larger all-source
astrometry product has 2,793,009,568 rows; its count is not the denominator
for the current main-source downloader. The official `ap_hot` product has
13,045,699 rows and a published native Parquet size of 1.1 GB (decimal).
Its ESP-HS parameters and quality flags make it a particularly relevant next
enrichment. A source ID counts a release-specific detected source, not a
guaranteed single physical Milky Way star. [Official DR4 table counts](https://gea.esac.esa.int/archive/documentation/GDR4/Catalogue_consolidation/chap_cu9cva/sec_cu9cva_ingestion/ssec_cu9cva_ingestion_counts.html),
[ap_hot definitions](https://gea.esac.esa.int/archive/documentation/GDR4/Gaia_archive/chap_datamodel/sec_dm_astrophysical_parameters/ssec_dm_ap_hot.html).

Native GSP-Phot distances are inferred using stellar models, photometry,
parallax and priors. DR4 documentation explicitly warns that its uncertainty
intervals understate uncertainty and that some distant Magellanic-Cloud stars
receive foreground-like solutions. A small formal interval is therefore
insufficient evidence for a reliable distant 3D position. This does not make
all GSP-Phot distances unusable. [DR4 method and limitations](https://gea.esac.esa.int/archive/documentation/GDR4/Data_analysis/chap_cu8par/sec_cu8par_apsis/ssec_cu8par_apsis_gspphot.html).

Published DR3 work mapped nearby spiral structure over roughly 4–5 kpc from
the Sun using about 580,000 selected hot stars plus young clusters. That work
used additional stellar classifications, separately assessed distances and
overdensity diagnostics. It does not show that an unselected all-star scatter
plot will reveal the same arms. [Gaia Collaboration / Drimmel et al.](https://arxiv.org/html/2206.06207v3).

A December 2026 DR4 preprint also uses specifically selected giant populations
and GSP-Phot distances, with alternative parameter/distance checks. It reports
spiral evidence for its young selection. This supports investigating tracer
populations in the current release rather than declaring Gaia incapable of
showing any arms. It is not a validation of our exploratory hot cut or of a
complete far-side reconstruction. [Poggio et al., preprint](https://arxiv.org/html/2612.24818v1).

The compact AP projection currently retains temperature, gravity, metallicity,
distance intervals and ESP-ELS labels, but omits GSP-Phot extinction, ages,
fit diagnostics and chosen-library columns. ESP-HS parameters belong to the
separate `ap_hot` product. A proper spiral-tracer selection needs targeted
enrichment and validation, not just more generic stars. The original XML and
the list of omitted columns remain in the native-product provenance.

The recommended acceptance milestone is a repeatable, release-aware map of
nearby arm segments from validated young tracers, with distance uncertainties,
selection/coverage masks and cross-checks against independent tracers. Then
extend the measured volume using appropriate distance products. Keep native
distance methods separate. Any future infrared, Cepheid, cluster or radio-maser
evidence should remain an explicitly named catalogue/layer. Missing volumes
stay missing; the renderer must not manufacture stars to complete a spiral.

ESA's familiar full face-on Milky Way illustration is a computer-modelled
view, rather than a direct external photograph or a simple plot of every
Gaia source. It is not an appropriate completeness target for an observed-only
star layer. [ESA illustration description](https://www.esa.int/media/top-down-view-of-the-milky-way-annotated).
