# Catalogue coverage and expansion review — 26 December 2026

We already have the complete Gaia DR4 **main-source row set for the selected columns**. The next useful milestone is to connect the completed catalogues, improve the provenance and selection of 3D distances, and expose galaxies, planets, deep-sky objects and named sky patterns consistently. Increasing a raw record counter alone will not produce an accurate whole-Galaxy reconstruction.

This review used read-only SQL against the published database, native Parquet row counts, local catalogue manifests, a live NASA confirmed-planet comparison and the existing constellation line file. The database and application defaults were not changed. Download and import workers were not restarted.

The reproducible results are in [the review dataset](../datasets/catalogue-review-20261226T105102Z/review-summary.json), with a [catalogue inventory](../datasets/catalogue-review-20261226T105102Z/catalogue-inventory.csv), [SQL queries and results](../datasets/catalogue-review-20261226T105102Z/database-audit.json), [stellar-selection counts](../datasets/catalogue-review-20261226T105102Z/stellar-counts.json), [NASA checks](../datasets/catalogue-review-20261226T105102Z/exoplanet-audit.json) and [pattern audit](../datasets/catalogue-review-20261226T105102Z/constellation-audit.json).

The central database exposes **2,000,160,573 release-qualified source entries** through `catalogue_objects`:

| Catalogue | Direct SQL count |
|---|---:|
| Gaia DR4 main source | 2,000,033,276 |
| Hipparcos ESA1997 | 118,218 |
| Legacy Current | 9,079 |
| Total source entries | **2,000,160,573** |

These are not that many distinct physical Milky Way stars. Hipparcos and Current overlap Gaia, some Gaia sources are nonstellar or unclassified, unresolved systems can have one catalogue entry, and some stars belong to other galaxies. The billion-row data remain in verified Parquet files referenced by the database; its locally indexed `source_objects` table contains 11,671,587 entries. The database is approximately 2.90 GiB, rather than a second copy of all native measurements.

My full-main-source SQL scan found:

| Explicit Gaia selection | Sources |
|---|---:|
| Published stellar probability at least 0.9 | 1,633,296,910 |
| Missing that stellar-probability field | 360,577,580 |
| Any class, positive finite native GSP-Phot model distance | 992,124,238 |
| Stellar probability at least 0.9 and positive finite model distance | 975,641,818 |
| Stellar probability at least 0.9 and parallax/error at least 10 | 129,480,606 |
| Previous row, RUWE at most 1.4 and native unreliable-astrometry flag false | 117,717,891 |

The last row is a counted diagnostic selection, **not** a newly approved DR4 distance policy. Native parallax bias, DR4-specific fit diagnostics, binaries, extinction and systematic distance errors still matter. The existing app's reviewed nearby core is a different, stricter selection with 190,782 Gaia records. Positive model distances are not equivalent to accurate far-side Galactic positions.

The completed local products provide substantial material before another large acquisition:

| Product | Available records | Completeness and integration |
|---|---:|---|
| Gaia DR4 main source | 2,000,033,276 | Complete main-source rows, 37 retained native columns; central database |
| Gaia DR4 AP-XP | 999,939,280 | Complete rows, 16 retained columns; overlapping source measurements, not additional stars |
| Hipparcos | 118,218 | Complete main table; useful bright-sky identities and photometry |
| Gaia DR4 hot-star parameters | 13,045,699 | Complete native `ap_hot`; separate database and an existing optional young-tracer viewer layer |
| StarHorse EDR3 2021 | 362,392,321 | All 384 parts verified and accessible on Samsung_T5 |
| StarHorse 2023 spectroscopic products | 11,076,433 | All eight survey products verified and accessible; includes the complete 562,424-row APOGEE product |
| Bailer-Jones EDR3 distances | 1,467,744,818 | Complete native distance catalogue; 1,346,621,631 photogeometric estimates; separate database |
| Hunt & Reffert cluster members | 1,290,001 distinct DR3 IDs | 7,167 cluster/group objects and 1,291,929 membership associations; separate database |
| Published Cepheid tracers | 3,424 | Native quality, ages and distance outliers retained |
| VVV Cepheids / RRab | 1,294 / 16,488 | Separate complete publications; Cepheid classification review remains important |
| Maser publications | 199 / 99 | Reid/VERA measurements of star-forming regions; overlapping lists, not 298 new independent stars |
| Red MSX | 2,798 | Mixed YSO/HII/evolved sources and uncertain distances; not a pure star list |

StarHorse and Bailer-Jones mostly provide **alternative measurements of overlapping Gaia sources**. Do not add these counts to two billion and call the sum unique stars. Their native EDR3/DR3 identities require release-aware associations to DR4. The StarHorse product inventory and all 392 accessible Parquet footer counts were checked during this review; the large immutable files were not re-downloaded or exhaustively rehashed. Bailer-Jones's eight-column export has no angular coordinates, so it cannot produce XYZ by itself.

For new star coverage, catalogue size and suitability differ:

| Catalogue | Coverage / size | Value for this project |
|---|---|---|
| Gaia DR4 main source | All-sky; 2.000 billion main records, already here | Best existing astrometric backbone |
| Gaia DR4 all-source astrometry | 2.793 billion entries | Broader inventory with heterogeneous/fallback astrometry and spurious/duplicate flags; not 793 million automatically trustworthy additional 3D stars |
| DECaPS2 | 3,319,085,597 objects over 2,700 square degrees | Deeper, reddened Galactic-plane sources; larger raw list but much smaller sky footprint |
| DECaPS2 stellar-inference value-added catalogue | 709,129,917 rows | A promising targeted distance/extinction pilot combining DECaPS, infrared surveys and Gaia; inferred distances still need validation |
| VVV/VVVX | More than 1.5 billion infrared objects in its footprint | Complementary access through dust, variable-star and bulge/disc work; not an all-sky set of precise individual distances |

ESA's [table counts](https://gea.esac.esa.int/archive/documentation/GDR4/Catalogue_consolidation/chap_cu9cva/sec_cu9cva_ingestion/ssec_cu9cva_ingestion_counts.html) and [all-source astrometry description](https://gea.esac.esa.int/archive/documentation/GDR4/Gaia_archive/chap_datamodel/sec_dm_all--source_catalogues/ssec_dm_all_source_astrometry.html) distinguish the main and all-source products. [NOIRLab documents both DECaPS2 tables and their footprint](https://datalab.noirlab.edu/data/decaps). [ESO describes the infrared VVV/VVVX coverage](https://cdn3.eso.org/public/news/eso2413/).

For Galactic structure, use complementary populations: existing hot/young-star candidates and young clusters for nearby arm segments; Cepheids and maser/HII tracers for more distant star formation; spectroscopic StarHorse giants for disc/bulge populations; and RR Lyrae for older bulge/halo structure. Assess coverage, extinction, classification and distance uncertainty separately for each. None of these supplies a complete observed 3D census of the entire Milky Way. Empty areas in a point plot may be selection or extinction effects, rather than a real absence of stars.

The hot catalogue and candidate layer are already implemented, so downloading `ap_hot` again is unnecessary. The published layer has 12,842 hotter candidates, 226,807 in its broader O/B/A-labelled profile, and 268,495 unique IDs across its overlapping profiles. Its intrinsic distance cut is within 5 kpc of the Sun, with a vertical cut; its boundary must not be interpreted as the Galaxy's edge. The next task is to compare these existing populations against independent tracers and distance alternatives. See [the existing young-layer review](gaia_young_layer.md).

The exoplanet requirement is satisfied at the database level. `planet_measurements` exposes **6,488 unique confirmed planets, 704 native fields and 4,877 named host systems**. I verified the native Parquet SHA-256, queried the database, and compared the full planet-name set with NASA TAP between two live count requests on 26 December. Both NASA counts were 6,488, with no missing or extra local planet names. This establishes current name-set completeness; it does not assert every parameter value is unchanged since the saved snapshot.

All 6,488 have sky directions. There are 6,460 planet rows with positive host distances and 28 without; those 28 should remain available in the sky view. Exact release-specific Gaia/HIP evidence associates 6,077 planets with an object in the main catalogue union. The other 411 are still present and must remain searchable using their NASA host data. A host association is not a requirement for retaining a planet. The older indexed `host_links` subset covers only 2,700 distinct planets, so a complete planet layer should query the full planet product rather than equate that subset with the whole archive. NASA is also absent from the current three-row `catalogues` metadata registry despite its registered product/view; include it in the proposed unified registry.

Maintain immutable, periodically refreshed confirmed snapshots using [NASA's PS/PSCompPars services](https://exoplanetarchive.ipac.caltech.edu/docs/TAP/usingTAP.html), with references, errors and host identity evidence preserved. For greater discovery coverage, add Gaia's **9,595 candidate rows** and TESS/Kepler candidates as explicitly separate confirmation states, with cross-catalogue identity checks; candidate rows are not additional confirmed planets. [ESA's candidate-table description](https://gea.esac.esa.int/archive/documentation/GDR4/Gaia_archive/chap_datamodel/sec_dm_performance_verification/ssec_dm_gaia_exoplanet_candidates.html) gives the product's scope.

Galaxy coverage can improve immediately without finding another native catalogue: the full pinned HECATE CSV already contains **204,733 unique PGC entries**, all with valid sky directions and **204,720 with positive native distances**. The current separate galaxy SQLite database/viewer includes only **503**. Its selection favours large, bright nearby galaxies and requires suitable images. Publish all valid catalogue rows as searchable point/outline objects; keep photographs and the 503 detailed illustrative models optional. The 13 entries without positive native distances should remain sky-only. Image-derived galaxy point models are visual models, not resolved measured star lists.

After HECATE integration, use [GLADE+](https://glade.elte.hu/index.html) for a much wider galaxy layer: approximately **22.5 million galaxies**, plus a separate quasar population. Its publisher supplies a roughly 6-GB text catalogue. Cross-identify PGC/NED/other aliases before combining it with HECATE; retain redshift, distance method and uncertainty. Distinguish luminosity/comoving/angular-diameter distances and record any cosmology used for a large-scale 3D map. [HECATE's own scope](https://hecate.ia.forth.gr/index.php) is the local Universe, not a complete list of all galaxies. Gaia galaxy-candidate products can later add an explicitly probabilistic angular layer.

For familiar nebulae, clusters and other sky objects, add [OpenNGC and its addendum](https://github.com/mattiaverga/OpenNGC), including Messier aliases. The addendum matters because M40 and M45 are not NGC/IC objects. Preserve object type, angular extent, position angle, magnitudes, names and nebula outlines; keep unknown distances null. Use the already acquired cluster catalogue for independent cluster distances and membership. SIMBAD can provide targeted identifier/type enrichment. Solar-System objects need dated ephemerides, such as JPL Horizons, rather than static catalogue positions. Record source-specific licences and attribution in each imported product.

The recognizable-shape requirement needs a graph, not more star rows. The legacy `archive/python_scripts/constellationship.fab` already contains **88 pattern records using 746 distinct HIP IDs**, including Orion, Ursa Major and Ursa Minor. Every HIP record exists in our Hipparcos database. HIP 55203 has native sexagesimal RA/Dec, but its numeric angular fields and parallax are null; its sky-direction adapter needs an explicit documented fallback, not an invented 3D distance. The file also has five self-edges and 90 repeated undirected edges to normalize while retaining the original source/version. The current Rust code has no constellation-pattern module; centring the camera on Orion is not the same as drawing its figure.

Only 576 of the 746 endpoints currently have a distance in the reviewed Hipparcos inverse-parallax table. That includes 7/22 Orion endpoints, 16/19 Ursa Major endpoints and 7/7 Ursa Minor endpoints. These are counts under the current quality policy, not proof that no other published distance exists. The main Big Dipper stars are already represented; add the Big Dipper/Plough and Little Dipper as separately named asterisms rather than equating each with its entire IAU constellation.

Store versioned `sky_patterns`, `pattern_vertices`, `pattern_edges`, aliases and source attribution. Keep official constellation regions/boundaries separate: the [IAU defines 88 sky areas but does not prescribe stick figures](https://www.iau.org/IAU/IAU/Astronomy-FAQs/Constellations.aspx?hkey=bb9dc841-0618-41b5-ac70-149741062141). Confirm the legacy Stellarium-derived file's exact upstream version and skyculture licence before redistribution.

In sky view, project the pattern vertices with the stars at a consistent epoch, retain anchor stars through LOD/magnitude filtering, clip lines correctly at the horizon/RA seam, and provide names and a toggle. In 3D, highlight the same linked stars and optionally draw their connectors at their measured/inferred depths. Offer an **As seen from Earth** camera or observer-centred angular overlay to recover the familiar shape. A constellation generally changes shape from another viewpoint and is not a physical assembly. For vertices without accepted distances, show direction rays or sky-only annotations instead of placing them on a fabricated shell. Transform official boundary frames explicitly rather than treating B1875 boundaries as J2000 coordinates.

Recommended implementation order:

1. **Unify access to completed products.** Add a type-aware catalogue/object registry over the existing immutable files and companion databases. Preserve release/native IDs, alternate distances, errors, classifications and associations; avoid duplicating billion-row products. Publish separate counts for native rows, source identities, probabilistic stellar selections, accepted 3D objects and rendered glyphs.
2. **Deliver recognizable sky navigation.** Import the small pattern graph and aliases, resolve the numeric-coordinate gap, normalize edges, and ship Orion/Big Dipper/Little Dipper acceptance cases in sky view and Earth-aligned 3D. Add OpenNGC/addendum names and outlines alongside them.
3. **Expose the complete planet layer and HECATE galaxy layer.** Use every planet row, preserving unlinked/unknown-distance cases, and expand galaxy points from 503 to the full 204,733 native HECATE records independently of thumbnails. Retain the detailed 503 models as optional visuals.
4. **Improve Galactic structure with existing measurements.** Associate EDR3/DR3 products to DR4 using published release-aware evidence, build separate StarHorse/Bailer-Jones distance comparisons, and compare young stars, clusters, Cepheids, masers and older populations with selection masks and uncertainty views. Validate features before naming spiral arms.
5. **Expand selectively after that foundation works.** Add GLADE+ galaxy metadata and a bounded DECaPS2 stellar-inference/VVV pilot in dusty directions, measuring newly identified sources and usable distance information. Add candidate exoplanets with separate states. A complete all-source/spectra/image mirror is a different storage project and is not needed for this milestone.

Acceptance should include current NASA name-set equality; no accidental source/measurement double counting; all named pattern vertices resolvable in the sky; explicit unknown-distance behaviour; consistent Earth-view alignment; all HECATE rows accessible without an image; and unchanged scientific source products. Keep native pc/Mpc, frames, epochs and distance kinds explicit. Use spatial tiles/LOD for the billion-row views and load detailed galaxy imagery/models only on selection. Preserve the existing working free-space reserve and external-drive availability checks before any new staged acquisition.
