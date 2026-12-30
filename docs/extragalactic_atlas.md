# External-galaxy catalogue and image sources

Current point-model quality, controls, sources and rebuild steps: [image-based galaxy models](galaxy_image_models.md).

The newer [full galaxy/Messier acquisition](../datasets/extragalactic-acquisition/README.md) and [GLADE+ acquisition](../datasets/glade-plus/README.md) are separate scientific databases. Their full-catalogue plans cover HECATE, NED-LVS, OpenNGC/Messier and GLADE+ entries, with per-source completeness proofs and native uncertainties/units. Their progress does not change the 503-object illustrated collection described here; additional rows need a scalable verified rendering importer. Current remains the startup default.

The illustrated implementation described below contains **503 galaxies**, with original HECATE coordinates/distances, RC3 morphology, real observed images and separately labelled illustrative 3D structures. The new [verified catalogue-point viewer](galaxy_catalogue_viewer.md) additionally offers full NED, complete HECATE and verified GLADE as separate sources without spatial thinning. F5 opens that catalogue viewer; **Illustrated galaxies & photographs** opens the photo-based collection. Gaia stars remain a separate mode and data model.

## Primary catalogue provenance

[HECATE v1.1](https://hecate.ia.forth.gr/catalog.php), [Kovlakas et al. (2021)](https://arxiv.org/abs/2106.12101), supplies the native PGC identifiers, J2000 directions, distances/methods, intervals, angular axes, T and other source fields. The original 204,733-row CSV is retained unchanged at `datasets/galaxy_atlas/raw/HECATE_v1.1.csv` (88,681,242 bytes). Its pinned SHA-256 is `5fdac28e04939c815ce3ddca2307ab26546255dd7526ec34a902908e9556fa7f`. Every imported row is preserved as `native_json`.

RC3 is separately pinned from [NASA HEASARC](https://heasarc.gsfc.nasa.gov/W3Browse/all/rc3.html). Its original row/code, identifier and angular match are retained in `galaxy_details`. There are 501 exact-PGC/position matches; absent classifications stay unknown. Source-labelled RC3-derived broad groups differ from the original HECATE T-only grouping in 30 of the previous 500 entries. This changes neither original T nor catalogue measurements; see `verification/database-comparison.json`. HECATE and RC3 share historical source material, so they are not independent confirmations.

## Selection, geometry and images

The base sample selects finite NGC/IC rows at 0.1–80 Mpc, B≤13 and D25 semi-major axis≥0.5 arcmin, retaining only HECATE distance methods N/C/Cv. Candidates are ordered by apparent semi-major axis and PGC. Three explicit PGC priorities add M31/LMC/SMC, permitting the Clouds' true sub-0.1 Mpc distances and the LMC's ESO designation. Those priorities use reviewed ESO/ESA-Hubble images where Legacy coverage cannot supply useful cutouts.

The earlier 500 Legacy cutouts remain archived unchanged. The quality upgrade attempts larger 1024px survey renditions for all 500, using Legacy DR10 grz and CDS DSS2 colour. Five additional reviewed Hubble fields are available alongside the Local Group observations; four are preferred model textures, while M101 remains an inspector-only alternative pending reliable astrometric registration. Primary 512px display renditions preserve aspect ratio; full originals and earlier variants remain selectable. Each photo has its own full visible credit, source/policy URL, band, field/coverage note, dimensions and hash. [Legacy](https://www.legacysurvey.org/acknowledgment/), [ESO](https://www.eso.org/public/copyright/) and [ESA/Hubble](https://esahubble.org/copyright/) image-use policies are distinct. No APOD or third-party photographer work is assumed public domain. The [full review](galaxy_database_review.md) compares used sources and HiPS2FITS, ESASky, S4G and Galaxy Zoo alternatives.

This remains a bright, apparently large, image-footprint-selected illustration, not a complete Local Group census or unbiased cosmic-web map. Photo QA detects obvious blank/grey/black missing regions; it is not expert visual identification. Catalogue positions are observer-centred equatorial J2000, approximated as ICRS, in Mpc, using `x=D cos(dec) cos(ra), y=D cos(dec) sin(ra), z=D sin(dec)`. Native distances and 68% intervals remain estimates. No missing distance is invented or derived from a negative velocity.

Both viewers use 100,000 source-coloured volumetric points for a selected galaxy. The photograph guides density, colour and projected structure; catalogue PA/inclination guide approximate deprojection. Continuous disc thickness and a rounded bulge provide estimated depth. Geometry remains fixed during orbit; measurements and centres remain unchanged. The overview uses compact point models with adaptive detail, and original photographs remain in the information panel and Photos tab. The [current model guide](galaxy_image_models.md) documents controls, source registration and limitations.

## Other accessible catalogue resources

| Source | Potential use and present status |
|---|---|
| [Siena Galaxy Atlas 2020](https://www.legacysurvey.org/sga/sga2020/) | Improved geometry and large-galaxy mosaics; not a replacement for a distance catalogue. Not bulk-downloaded. |
| [NED Local Volume Sample](https://ned.ipac.caltech.edu/NED::LVS/) | Full native 2026-12-16 acquisition: 2,134,938 entries and 84 fields. Its galaxy-class records are now available in the separate verified catalogue viewer. Native luminosity-distance coordinates remain explicitly labelled; no comoving spatial conversion is assumed. |
| [NED-D](https://ned.ipac.caltech.edu/Library/Distances/) | Individual redshift-independent distances and references. HECATE already consolidates these; future refreshes should preserve method/calibration provenance. |
| [VizieR HECATE mirror](https://vizier.cfa.harvard.edu/viz-bin/VizieR-3?-source=J/MNRAS/506/1896/hecate) | Published-table queries. The Harvard ASU endpoint was tested during the prototype; the build uses the pinned author CSV. |

## Integration contract

SQLite `galaxies`, `images`, `metadata`, PGC-linked `galaxy_details` and `render_galaxies` view form the authoritative collection. JSON/CSV are generated exports. Native Starmaps verifies and loads JSON/images into a dedicated Mpc collection/camera; galaxies never enter `Star` or Gaia acquisition. Both viewers use local files at runtime. Explicit acquisition is bounded to two workers, at least two seconds between starts, survey cooldowns, 768 MiB collection storage and 20 GiB free disk space.
