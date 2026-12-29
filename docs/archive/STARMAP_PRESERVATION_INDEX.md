# StarMap — full-content preservation index

**Date:** 29 December 2026  
**Repository:** paulfdoyle/starmaps  
**Purpose:** Preserve the actual detailed work, sources and assets rather than replace them with a summary.

## 1. Preservation rules

- All existing files, including eight comprehensive scientific, educational and design documents and the complete prototype, are retained unchanged in this archival commit. No deletion, editing, compression of prose or replacement with an abridged overview.
- This archive is additive. The new stellar plan fills a previously missing standalone topic. New source links and explicit factual qualifications do not rewrite historical documents.
- Retain the source documents themselves, original artwork, derivatives, exact user instructions, available assistant responses, and prior Git history. An index is a navigation aid, not a substitute for reading them.
- No application source or dataset has been changed in the preservation pass. The initial production target remains native Rust desktop, not web or touch.
- The complete early chat transcript and original dynamic image search results were not retrievable; the archive labels the available excerpts and visual references and does not fabricate missing wording or claim to possess the exact old images. If a conversation export or original images become available, add them verbatim as separate archival files.

## 2. Full documents (not summaries)

| Document | Full file |
|---|---|
| Stellar catalogue and Milky Way coverage (new additive technical plan) | [STARMAP_STELLAR_CATALOGUE_AND_COVERAGE_PLAN.md](../STARMAP_STELLAR_CATALOGUE_AND_COVERAGE_PLAN.md) |
| Galactic dust mapping | [STARMAP_DUST_INTEGRATION_PLAN.md](../STARMAP_DUST_INTEGRATION_PLAN.md) |
| Cosmological mapping | [STARMAP_COSMOLOGICAL_MAPPING_PLAN.md](../STARMAP_COSMOLOGICAL_MAPPING_PLAN.md) |
| Solar System, actual Mars rover routes, spacecraft mission history and education | [STARMAP_SOLAR_SYSTEM_AND_EDUCATION_PLAN.md](../STARMAP_SOLAR_SYSTEM_AND_EDUCATION_PLAN.md) |
| Detailed lesson library: all 19 lesson plans | [STARMAP_LESSON_LIBRARY.md](../STARMAP_LESSON_LIBRARY.md) |
| UX/UI design specification, seven wireframes and acceptance criteria | [STARMAP_UX_UI_DESIGN_SPECIFICATION.md](../STARMAP_UX_UI_DESIGN_SPECIFICATION.md) |
| BCO public exhibition and presenter plan | [STARMAP_BCO_EXHIBITION_PLAN.md](../STARMAP_BCO_EXHIBITION_PLAN.md) |
| Integrated programme roadmap | [STARMAP_PROGRAMME_ROADMAP.md](../STARMAP_PROGRAMME_ROADMAP.md) |
| Native Rust first delivery strategy | [STARMAP_NATIVE_RUST_DEVELOPMENT_PLAN.md](../STARMAP_NATIVE_RUST_DEVELOPMENT_PLAN.md) |
| Nine-view interactive high-fidelity design reference (source, assets, test scripts) | [ui-prototype/README.md](../ui-prototype/README.md) |

## 3. Original artifacts and source register

- [Earlier dust plan — original Markdown file, preserved byte-for-byte](2026-12-29/STARMAP_DUST_INTEGRATION_PLAN_ORIGINAL.md)
- [Available chat record — full available user wording and later assistant prose; early excerpts labelled](2026-12-29/STARMAP_CONVERSATION_RECORD.md)
- [Source register — all original reference URLs grouped by document, plus verified Gaia sources and image provenance](STARMAP_SOURCE_REGISTER.md)
- [Original artwork and image provenance](2026-12-29/IMAGE_PROVENANCE.md)
- [Original full-resolution PNG](2026-12-29/six-cinematic-views-of-the-cosmos-original.png)
- [Six cropped prototype images and asset manifest](../ui-prototype/assets/README.md)

![Original six-view StarMap illustration sheet (AI-generated, not scientific observational images)](2026-12-29/six-cinematic-views-of-the-cosmos-original.png)

External scientific imagery is linked to original source pages with credits and licence references, rather than represented as copied physical files. Preserve data licences and scientific status at each use.

## 4. Immutable revision history

| Milestone | Git commit |
|---|---|
| Detailed education, UX and BCO documents | [eecc890](https://github.com/paulfdoyle/starmaps/commit/eecc8904146e646768f63bad5037767b48bc6272) |
| Interactive UI design reference | [55e743a](https://github.com/paulfdoyle/starmaps/commit/55e743af00b393dc693fd06bbcb187d45021fb50) |
| Native Rust local-first direction, immediately preceding this archive | [2310db5](https://github.com/paulfdoyle/starmaps/commit/2310db52f2f4f53fec5833607b3777bece0c3af8) |

All prior committed revisions remain available through Git history.

## 5. Byte-level inventory of preserved project files

The following existing blobs were captured from the pre-archive main tree, and must remain identical in this preservation commit. Git blob hashes include the Git object header; they are not file SHA-256 hashes. Entries below are original source files, not reduced copies.

| Path | Bytes | Git blob SHA |
|---|---:|---|
| `AGENTS.md` | 2951 | `63be50d02e964b9c5b458e3c3dbb3df8349e9014` |
| `README.md` | 1497 | `ef24800267c4a4f725f265cd4e72e86067167868` |
| `docs/STARMAP_BCO_EXHIBITION_PLAN.md` | 21434 | `9ae1fe447d7226b9376a9a7536706cb416b65858` |
| `docs/STARMAP_COSMOLOGICAL_MAPPING_PLAN.md` | 16113 | `531ff04ef6eb4f1ca7c9e08d73c8029900871d79` |
| `docs/STARMAP_DUST_INTEGRATION_PLAN.md` | 10247 | `fece6dd84d3dd9cfe6fc77c11bc52e95b595916f` |
| `docs/STARMAP_LESSON_LIBRARY.md` | 28939 | `877be3e53b954a69a69d57a184bc7d0181523cbf` |
| `docs/STARMAP_NATIVE_RUST_DEVELOPMENT_PLAN.md` | 9056 | `dc58dd97ac4ca009511198414ad1798dd6ef6f0f` |
| `docs/STARMAP_PROGRAMME_ROADMAP.md` | 10854 | `b036e3b98ae27b17fbfb08e980c99a37f284f126` |
| `docs/STARMAP_SOLAR_SYSTEM_AND_EDUCATION_PLAN.md` | 20875 | `91bf711ee6ccaade9ff62009b435056a9fc2b260` |
| `docs/STARMAP_UX_UI_DESIGN_SPECIFICATION.md` | 24661 | `1f265ce358d255840c02916f22bdbdee4cf8678d` |
| `docs/ui-prototype/README.md` | 5655 | `599cd9989018ce944ce871613404436caf8805b9` |
| `docs/ui-prototype/app.js` | 34884 | `db4c7cea91bc4638f9e256d61f61b19b674b093f` |
| `docs/ui-prototype/assets/README.md` | 929 | `b8a5e500d3c81ec1c93c9a961b2a51f6082fadd4` |
| `docs/ui-prototype/assets/deep.jpg` | 66275 | `611b855169f5156f0124c28bac76c65bd729134d` |
| `docs/ui-prototype/assets/earth.jpg` | 66168 | `85c3464fdc1ab74fd2e51b52232a3dc256b9c90f` |
| `docs/ui-prototype/assets/galaxy.jpg` | 47896 | `1f58089d5fc3da1ffa829a4bee1936748897244e` |
| `docs/ui-prototype/assets/mars.jpg` | 44459 | `a12c35ca0903d27a70f04d97fbd4aa8ce20ab743` |
| `docs/ui-prototype/assets/rover.jpg` | 68181 | `fcb55eca036e4c6e493d9cbf942aa016c421a75d` |
| `docs/ui-prototype/assets/sky.jpg` | 62179 | `3df18203f1547a688fc0e22a3d4b2d3b1f0b61a9` |
| `docs/ui-prototype/check.cjs` | 3877 | `e6950a83b565fd12849af25ca6d5e0ceb42346f2` |
| `docs/ui-prototype/index.html` | 465 | `1c132c4a61f89f529f10a851fdd4081b372a004b` |
| `docs/ui-prototype/smoke.cjs` | 1944 | `c1796c2dbd9f7f395b699e2820b753e34effee41` |
| `docs/ui-prototype/style.css` | 13430 | `74a1b68161a0f613a700b3b1b5f78b9729f2762f` |

Additional original binary/text files recovered from the working files:

| File | Bytes | Git blob SHA | SHA-256 |
|---|---:|---|---|
| Original dust markdown | 7231 | `1c9975c8b1a767a10fbf55e8db169fa26496e09f` | `1b2467a01270f2041764691f5eb95f405586eb9a51da322969c6886f88122784` |
| Original generated PNG | 2595889 | `6d55151890da7af434e966e89f61b8951e4bcbb1` | `5b8604dee0b0ca9054f415ebf84f7b6a1e4aa68ef18a74faa63dc1ad55875df0` |

## 6. Remaining verification boundaries

The existing template/fixture smoke checks passed in the prior prototype task. No live browser screenshots or native Rust integration were produced there because the browser executable was missing and the native application source was not available. Original dynamic reference image binaries and early full assistant wording were not retrievable. The linked references and full existing documents preserve the technical work; no claim is made that this archive constitutes the full exact conversation export or a fully verified scientific dataset. Do not silently substitute synthetic or summary material for original data.
