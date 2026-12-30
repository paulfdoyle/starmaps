# Galaxy database and rendering review

Current point-model quality, controls, sources and rebuild steps: [image-based galaxy models](galaxy_image_models.md).

The revised collection contains **503 galaxies**: the previous 500 plus Andromeda (M31/PGC 2557), the Large Magellanic Cloud (PGC 17223) and the Small Magellanic Cloud (PGC 3085). It stays separate from Gaia stars. All catalogue centres and distances remain HECATE native values, in Mpc.

## Why the three were missing

| Object | Previous exclusion | Correction |
|---|---|---|
| Andromeda / M31 | Its Legacy DR10 cutout was a completely uniform missing-coverage tile; image acceptance consequently excluded the galaxy. | Explicit Local Group priority; a reviewed ESA/Hubble-published DSS2 wide field replaces the unusable cutout. |
| Large Magellanic Cloud | At 0.0499 Mpc it failed the 0.1 Mpc minimum; its HECATE identifier ESO056-115 also failed the NGC/IC-name restriction. | Explicit PGC priority, permitting its actual distance and name; ESO/VISTA imagery and common aliases. |
| Small Magellanic Cloud | Its 0.0615 Mpc distance failed the 0.1 Mpc minimum. | Explicit PGC priority, ESO/VISTA imagery and common aliases. |

These are catalogue estimates from the pinned HECATE release, rather than newly calculated distances. At the full 70 Mpc overview these neighbours cluster around Earth; the **Local Group**, **M31**, **LMC** and **SMC** buttons make them accessible without changing their positions. A model's physical dimensions use D25; this is an isophotal extent, not the boundary of its halo.

## Images assessed and used

| Source | Access and coverage | Use in this revision |
|---|---|---|
| [Legacy Imaging Surveys](https://www.legacysurvey.org/viewer/) | Coordinate cutouts; detailed optical composites within the survey footprint. Some large nearby objects have missing tiles or substantial processing artefacts. | Preserved the previous 500 images. Footprint checks remain; coverage is not assumed to be all-sky. [Image-use policy](https://www.legacysurvey.org/acknowledgment/). |
| [ESO VISTA/VMC: LMC](https://www.eso.org/public/images/eso1914a/) and [SMC](https://www.eso.org/public/images/eso1714a/) | Public, credited, screensize JPEGs of the stellar distributions in near-infrared bands. The full scientific mosaics are enormous and unnecessary for this viewer. | Downloaded the two small publisher renditions, retained unchanged. Labelled **near infrared**, with full credit and coverage notes. The LMC can also display an [annotated optical overview](https://www.eso.org/public/images/eso1021d/). [ESO CC BY 4.0 policy](https://www.eso.org/public/copyright/). |
| [ESA/Hubble DSS2 Andromeda wide field](https://esahubble.org/images/heic1502b/) and [Hubble PHAT detail](https://esahubble.org/images/heic1502a/) | Public, individually credited renditions. The wide field covers M31 and its surroundings; PHAT resolves a section of the disc rather than the whole galaxy. | Both are cached, selectable in the inspector. Optical/near-infrared bands and partial PHAT coverage are explicit. [ESA/Hubble CC BY 4.0 policy](https://esahubble.org/copyright/). |
| [CDS HiPS2FITS](https://alasky.cds.unistra.fr/hips-image-services/hips2fits) | Coordinate and WCS-based JPEG/FITS cutouts from DSS2, SDSS, Pan-STARRS, 2MASS, GALEX, WISE and other surveys. Licences and acknowledgements depend on the underlying survey. | DSS2 colour now supplies larger fallback observations when chromatic/coverage checks reject Legacy. Original observations remain selectable. DSS reuse conditions are [survey-specific](https://archive.stsci.edu/dss/faq.html); the service itself does not confer a blanket CC licence. |
| [ESASky](https://www.esa.int/es/articles/about-us/meet-us/sites-and-establishments/esa-esac/explore-the-cosmos-with-esasky) | Multiwavelength mission observations and footprints. Different instruments cover different fields and scales. | Useful follow-up for a per-galaxy observation explorer, with each instrument/band/footprint recorded. No bulk mission data downloaded. |

The cached additions total five original outreach images, plus three 512px square display crops. Full publisher images keep their aspect ratio in the inspector. Cropping/size changes are recorded; no recolouring or AI changes are applied. A photo's field centre, coverage and orientation need not equal the catalogue galaxy centre. These images are **not** calibrated textures for a reconstructed disc. Foreground stars, image processing and annotations remain where present in the originals. No APOD or third-party photographer image is assumed to be public domain just because it appears on a NASA page.

## Morphology and additional sources

The previous database reduced HECATE's numeric Hubble T to four broad groups. That cannot identify a bar. This revision PGC-cross-matches the [RC3 release hosted by NASA HEASARC](https://heasarc.gsfc.nasa.gov/W3Browse/all/rc3.html): **501/503 matched**, with an angular consistency check. Blended/component PGC identifiers are not coerced into single-galaxy matches.

- Preserve the original HECATE row, T, direction, distance and uncertainty.
- Store the original RC3 row/code, its source, angular separation and classification flags in `galaxy_details`.
- Decode ordinary SA, strong-bar SB and intermediate SAB families, spiral stages, lenticular/elliptical forms, and recorded outer rings/pseudorings/lenses.
- Keep an absent bar classification **unknown**. Missing values never mean unbarred, and numeric T never creates bar evidence.
- Broad render/filter morphology uses the source-labelled derived classification; the Clouds retain ESO's irregular dwarf description alongside historical RC3 barred Magellanic codes. Sm lies near a broad spiral/irregular boundary, so the raw class remains visible.

The detailed catalogue has **138 strong-bar**, **113 intermediate-bar**, **149 unbarred**, **40 unknown-bar** and **63 not-applicable elliptical** entries. These are RC3 classifications, not new measurements or a modern consensus. Wavelength, dust, inclination and classification system can change the description. HECATE and RC3 also share historical input catalogues; they are not independent confirmations. For example, an RC3 SA label should not be read as proof that no later infrared study can find a bar.

Useful next sources are [S4G at IRSA](https://irsa.ipac.caltech.edu/data/SPITZER/S4G/overview.html) for infrared stellar structure and fitted components, its [classification study](https://arxiv.org/abs/1501.00454), and [Galaxy Zoo releases](https://static.zooniverse.org/data.galaxyzoo.org/) for bar/arm classifications and probabilities over their respective footprints. Their coverage, resolution, magnitude cuts, and probability thresholds differ. They should become separate sourced measurements, rather than silently overwrite RC3 or fill unknowns by guesswork. No large additional classification/image release has been downloaded in this revision.

## 3D structure and observed information

Both viewers use 100,000 source-coloured volumetric points for a selected galaxy. The photograph guides density, colour and projected structure; catalogue PA/inclination guide approximate deprojection. Continuous disc thickness and a rounded bulge provide estimated depth. Geometry remains fixed during orbit; measurements and centres remain unchanged. The overview uses compact point models with adaptive detail, and original photographs remain in the information panel and Photos tab. The [current model guide](galaxy_image_models.md) documents controls, source registration and limitations.

Clicking a structure, list row or gallery card zooms into an isolated close-up. Drag/arrows orbit, wheel zooms, **Observed angle** restores the Earth-view orientation, and **Back to neighbourhood** returns. The inspector compares original astronomical observations with individual credits, bands, field coverage and terms.

## Reproduction and evidence

```sh
.venv/bin/python tools/galaxy_atlas/atlas.py build --count 503
# Or enrich an existing prepared collection using cached images:
.venv/bin/python tools/galaxy_atlas/atlas.py enrich
.venv/bin/python tools/galaxy_atlas/atlas.py verify
cargo build --release --locked --offline -p starmaps-app
./target/release/starmaps-app --catalogue galaxies --inspect-id M31
.venv/bin/python tools/galaxy_atlas/verify_native.py
.venv/bin/python -m unittest discover -s tools/galaxy_atlas -p 'test_*.py'
cargo test --locked --offline -p starmaps-app --lib
```

`datasets/galaxy_atlas/review.json` records source hashes, matches, required neighbours and bar counts. `verification.json` checks the database, export, all primary images and original observation hashes/dimensions. `native-verification/report.json` records actual Metal captures of all three native tabs and physical close-ups of M31/LMC/SMC, independent centre/model projection checks, and a Current-star regression capture. Browser reports and captures live in `verification/`. Interactive checks are identified separately from automated geometry checks.
