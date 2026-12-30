# Spacecraft, surface sites and fiction subsets

Open **Galaxies → Spacecraft & landers** or **Science-fiction subsets** in native Starmaps. The browser companion has the same two entry buttons. Moon, Mars, Venus and Titan detail panels also offer **Explore landing sites**. These catalogue views own their camera; closing them restores the astronomical parent. Click a locator or list entry to approach over three seconds, drag to rotate a model, and use **Saved overview** or scroll out to return over 4.5 seconds.

## Data coverage

`datasets/galaxy_atlas/space-exploration.json` joins an acquired CelesTrak payload catalogue, public active orbital elements, a JPL Horizons snapshot, and a curated surface-site index. The snapshot is **2026-12-27 00:00 UTC**, independent of the existing Solar System animation date. Positions are heliocentric ICRF-aligned Cartesian kilometres. Earth satellites use SGP4, a TEME-to-GCRS rotation, and the same dated Earth's heliocentric translation. Seven-day element-age limits and propagation checks withhold invalid states. This is not live tracking.

The acquired registry contains roughly 20,800 undecayed payload records. Position coverage is smaller. It is not a census of classified spacecraft, every historical remnant, or every new launch. JPL-only targets without a verified launch/status match are labelled trajectory candidates; a predicted trajectory does not establish that a spacecraft is operational. Rocket stages/simulations found in the Horizons listing are excluded from the joined view. Source responses, epoch, status codes, source URLs and hashes remain cached. An unplaced record stays searchable.

`spacecraft-models.json` indexes **54 official visualization assets** from NASA 3D Resources and NASA-hosted Eyes/science resources. Specific mission names are matched conservatively, with explicit exceptions for short acronyms. A full-size ISS model is not assigned to a SwissCube or an individual attached ISS module. Model availability is separate from position/status. Many public satellites have no verified public mesh.

Meshes preserve source scene transforms and sampled material colours, then normalize their artist units for inspection. Bounded LOD copies have at most 50,000 vertices/100,000 triangles and a 3 MB binary limit. Source originals, hashes, NASA repository commit and usage/credit links remain available. Model size, attitude, deployment state and engineering dimensions are illustrative. Voyager/Pioneer/MER family assets and historical Apollo configurations do not assert identical current hardware. Model previews are labelled separately from observational imagery. Perseverance uses a 44,999-triangle mesh with coincident artist geometry welded before simplification, preserving panel surfaces for the driving demo.

`landing-sites.json` starts with **77 surface mission/site records**, including Apollo, Surveyor, Luna, recent lunar landers, Mars landers/rovers, Venera/Vega, Huygens and small-body surface missions. This is an expandable index, not complete coverage of every impactor, fragment or newly launched surface payload. Published coordinates, older approximate coordinates, uncertain regions and unverified locations are distinct. Unknown coordinates remain null. Apollo coordinates retain their original LRO/DE421 frame note; low-precision generic SPICE IAU orientation is used for rendering, so this is not a survey-grade coordinate transform. Globe geometry uses mean radii, without terrain elevation. Huygens' published west longitude is converted to east longitude.

A rover landing site is not its current location. The acquired NASA traverse files are displayed on Mars; Perseverance also has a separately labelled published endpoint at sol 2072. Curiosity’s file is retained as route geometry without guessing its endpoint chronology. Many successful missions are now inactive, and sample-return ascent stages departed. Apollo's full lunar-module model is historical; only the descent stage remains at the marked site. Venus estimates can differ by around 100–150 km. Do not read the number of printed decimals as position accuracy.

There are 36 acquired mission/site images. Other entries use an explicitly labelled global body-map context where available, or link to their source without an invented photo. Image titles and credits identify photographs, terrain maps, mission artwork and model previews; not every record yet has a verified site photograph. NASA/partner asset credits and Solar System Scope's CC BY 4.0 map credit remain attached. See each original source for third-party restrictions.

## Fiction database and identity model

`scifi-stars.json` and `scifi-stars.sqlite3` are generated together. SQLite separates `stars`, `works`, `universes`, `appearances` and `star_universes`. A star has one canonical physical ID and position, with many appearance records. Books, films and episodes have independent IDs and a parent universe ID. A series-only association is possible while its individual-work indexing is pending.

Choose one book/film, one universe, all tagged stars, or combine checked works with **Any** (union) / **Every** (intersection). Export saves canonical star IDs plus the selected criteria for later reuse. Native export: `datasets/galaxy_atlas/subsets/scifi-selected.json`. Browser export downloads the same subset format. Overlapping appearances never duplicate the physical star.

The index contains **36 canonical entries and 17 works**. All six released Bobiverse books have distinct, source-linked subsets, including *The Infinite Extent* (2026), listed in [Audible’s series announcement](https://www.audible.com/press/press-releases/the-infinite-extent). Coverage remains a **partial concordance**, rather than a claim that every mention in every edition has been checked.

| Bobiverse book | Placed stars | Indexed entries |
| --- | ---: | ---: |
| We Are Legion (We Are Bob) | 11 | 11 |
| For We Are Many | 20 | 21 |
| All These Worlds | 15 | 17 |
| Heaven’s River | 11 | 11 |
| Not Till We Are Lost | 3 | 6 |
| The Infinite Extent | 3 | 5 |

Later-book coverage is particularly incomplete: book 5 uses a [secondary recap](https://progressiontime.com/primers/bobiverse/book-05/), and book 6 a [secondary summary](https://sobrief.com/books/the-infinite-extent), alongside publisher metadata. Evidence distinguishes named systems, known setting hosts and explicitly labelled host inferences. Reader chapter locators are attributed to the reader concordance, without inventing edition-specific pages. An association in one book is never automatically copied to every later book. Fictional settings such as Jabberwocky and the Nemesis galaxy remain searchable without fabricated astrometry.

In **Views → Science-fiction books / universes**, choose a book or universe and press **Highlight in main starmap**. The ordinary 3D stellar map keeps its catalogue points and native colours, with gold rings and names at independently sourced Hipparcos reference positions. **Fit highlighted stars** frames the placed subset; **Clear** removes the overlays. Ring/name clicks open the reference information. The same **Science-fiction highlights** controls are directly available in the main map’s left panel. Browser handoff opens the existing nearby Gaia scene, preserving its astronomical parent; matched Gaia IDs can be approached normally. References absent from the Gaia display sample still get clearly identified independent markers. Physical catalogue data are not rewritten to make a fiction match.

Main-map handoff supports the catalogue’s Any/Every combined selection. Native launch examples: `--fiction-work bob-2` or `--fiction-universe bobiverse`. Other works/universes remain a small initial sample, **not all stars in all science fiction**. Forty Eridani A can belong to Project Hail Mary, Bobiverse and Star Trek while retaining one astronomical identity. SQLite also stores bibliographic/coverage metadata in `work_metadata`.

Real positions use the existing local Hipparcos I/239 catalogue, propagated from J1991.25 to J2016.0 with proper motion and zero assumed radial velocity. Distances use the published parallax, including its limitations; this does not replace newer astrometry. Supplementary Gaia cross-matches are retained for review without changing the Gaia catalogue. An Alpha Centauri system-level reference uses component A as a navigation anchor, with that convention stated. Fictional planetary aliases do not claim those planets exist. Fictional/unresolved locations stay unplaced.

Primary reference for the PHM real-star association: [NASA's science behind Project Hail Mary](https://science.nasa.gov/the-science-behind-project-hail-mary/). Bobiverse associations cite [a reader chapter timeline](https://www.reddit.com/r/bobiverse/comments/j779xf/) and [reader location concordance](https://www.reddit.com/r/bobiverse/comments/j4f57b/), with source links on individual records. These are reviewable bibliographic assertions, not a downloaded copy of the books.

## Rebuild and verification

Run from the repository root in the existing virtual environment:

```sh
.venv/bin/python tools/galaxy_atlas/acquire_spacecraft.py
.venv/bin/python tools/galaxy_atlas/build_spacecraft_models.py
.venv/bin/python tools/galaxy_atlas/build_spacecraft_extras.py
.venv/bin/python tools/galaxy_atlas/build_space_exploration.py
.venv/bin/python tools/galaxy_atlas/build_scifi_stars.py
.venv/bin/python -m unittest discover -s tools/galaxy_atlas -p 'test_*.py'
cargo test -p starmaps-app --release --lib
cargo test -p starmaps-app --release --bin starmaps-app extragalactic_ui
.venv/bin/python tools/galaxy_atlas/verify_explorer_native.py
python3 tools/galaxy_atlas/atlas.py serve --port 8772
node tools/galaxy_atlas/verify_explorer_browser.cjs
node tools/galaxy_atlas/verify_explorer_entry.cjs
node tools/galaxy_atlas/verify_fiction_mars_browser.cjs
.venv/bin/python tools/galaxy_atlas/verify_fiction_mars_native.py
```

Network acquisition caches responses and applies a 25 MB per-source bound. Refresh public element products only at the provider's recommended cadence. The optional model acquisition dependencies are pinned in `tools/galaxy_atlas/requirements-spacecraft.txt`; rendering the shipped bounded assets does not need those Python packages. Browser verification uses the existing Playwright setup, with `PLAYWRIGHT_MODULE` and `ATLAS_BROWSER_EXECUTABLE` if necessary. Verification reports and screenshots live under the atlas `verification/` and `native-verification/` directories.

See [Mars driving demo](mars_rover_simulation.md) for the implemented measured-terrain demonstration, controls and scientific limits.

Validation: 56 Python atlas tests, 84 Rust library tests (one ignored), and 20 native explorer/navigation tests (three ignored) pass. Browser checks cover fiction handoff, highlights over Gaia, Mars route/free drive and exact parent-camera restoration.

Example database queries (one row per physical identity):

```sql
-- One work; swap phm-book for bob-1, bob-2, etc.
SELECT s.id, s.name FROM stars s JOIN appearances a ON a.star_id=s.id
WHERE a.work_id='phm-book';
-- A whole universe, including series-only associations awaiting book indexing.
SELECT s.id, s.name FROM stars s JOIN star_universes u ON u.star_id=s.id
WHERE u.universe_id='bobiverse';
-- Shared stars, appearing in both selected books.
SELECT s.id, s.name FROM stars s JOIN appearances a ON a.star_id=s.id
WHERE a.work_id IN ('phm-book','bob-1')
GROUP BY s.id HAVING count(DISTINCT a.work_id)=2;
```
