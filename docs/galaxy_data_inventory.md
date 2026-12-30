# Galaxy data inventory — 26 December 2026

The app has three complete downloaded position-catalogue snapshots. All three
are published in the current renderer index, and their listed cache files are
present at the expected sizes. The 503-object galaxy atlas is a selected visual
collection; it is not the size of the galaxy database.

## Position catalogues

| Catalogue | Local native records | Galaxy classification | Current use |
| --- | ---: | --- | --- |
| HECATE v1.1 | 204,733 | 204,733 galaxy records | Nearby galaxy positions, names, sizes and distances; basis for the current image/model identity links |
| NED-LVS, 2026-12-16 | 2,134,938 | 2,106,468 records labelled G or G_Lens; other native types retained separately | Wider local-volume map, distance/source information and quality selections |
| GLADE+, CDS 2022 snapshot | 23,181,758 | 22,431,348 G-labelled entries and 750,410 quasars | Largest downloaded coverage; distance-method/quality distinctions are essential |

**All three downloads are complete.** GLADE's 47 sealed partitions are now all
published; old references to only one million downloaded/renderable rows are
historical. NED-LVS is the downloaded Local Volume Sample, not the whole NED
online database. The native GLADE G classification is not independent
confirmation of every entry as a distinct physical galaxy.

The catalogues overlap. M31/Andromeda can occur in several of them. Their counts
must not be added to claim a unique galaxy total. The acquisition registry keeps
source-specific identities and original measurements; it has not established a
single cross-catalogue physical-object census.

HECATE has 204,720 usable distance-map centres, with 13 retained as sky-only.
The last independently compared NED galaxy selection has 2,102,252 distance-map
centres. GLADE's current cache contains 22,635,026 distance-usable records **across
all object types**, including quasars; that is not a galaxy-only count. Source
and quality filters can reduce what the app displays.

Primary descriptions: [HECATE](https://hecate.ia.forth.gr/catalog.php),
[NED-LVS](https://ned.ipac.caltech.edu/NED::LVS/),
[GLADE+](https://glade.elte.hu/).

## Supporting catalogues

| Source | Downloaded scope | Role |
| --- | --- | --- |
| OpenNGC | 13,970 NGC/IC rows plus 64 addendum rows | Recognisable identifiers, positions, types, sizes and classifications; includes galaxies, clusters, nebulae, stars, duplicates and other entries |
| Messier | All 110 designations accounted for through OpenNGC; separate HEASARC snapshot has 109 entries | Familiar targets such as M31/M51, including many non-galaxies; source-specific M102 duplicate convention retained |
| RC3 | Full native file with 23,011 rows; 501 exact/position-checked matches in the 503-object atlas | Bright-galaxy morphology, bars/rings and classification provenance; not an extra active bulk galaxy layer |

OpenNGC has 10,522 rows labelled as individual galaxies across its two tables;
pairs, triples and groups remain separate source types. OpenNGC/Messier are
queryable in the acquisition database, but are not independent choices in the
current three-source galaxy renderer. RC3 enrichment is applied to the prepared
atlas collection, not automatically to every NED/GLADE object.

Sources: [OpenNGC](https://github.com/mattiaverga/OpenNGC),
[RC3](https://heasarc.gsfc.nasa.gov/W3Browse/all/rc3.html).

## Photographs and models

At 2026-12-26T23:49:05.205073+00:00, the image queue reported **6,733**
available verified image entries: 6,244 new and
489 reused. Downloading is still running.
This changes continuously. The current image layer is tied to HECATE PGC
identities; it is not yet a general cross-catalogue photo overlay for all NED
and GLADE entries. These are real survey observations on registered image planes;
their line-of-sight depth is unknown.

The separate **503 prepared galaxy models** are selected for images and visual
inspection, including M31, LMC and SMC. They use observed colours and structure,
with inferred thickness and unseen depth. They are illustrative 3D models, not
measurements of every star inside each galaxy. Their galaxies overlap the
position catalogues and image collection; these counts must not be added.

Gaia's Milky Way stars are a separate layer and are not another external-galaxy
catalogue in this application.

## Rendering choices and next steps

1. Use **HECATE** for nearby galaxies and the existing photo-linked view.
2. Use **NED-LVS** for a wider local-volume map, with source distance/quality
   information available.
3. Use **GLADE+** when maximum downloaded coverage is the goal. Keep quasars and
   uncertain/photometric distances distinguishable rather than implying equal
   distance precision.
4. Add photographs/models to verified identities; do not make a new galaxy for
   each catalogue or representation. Cross-catalogue imagery needs validated
   identity links before it can be extended beyond the current HECATE links.
5. Prefer a simple source presentation such as **Nearby — HECATE**,
   **Wider local volume — NED-LVS**, **Largest coverage — GLADE+**, with photos and
   model availability shown on the same objects.

A sky position requires direction; a 3D position also needs a usable distance.
Missing distances should remain sky-only. The present distance map plots native
catalogue radial estimates. Luminosity distance is not comoving separation: a
physically consistent cosmological structure map would need an explicit,
consistent distance/cosmology policy rather than merely plotting every distance
value as an interchangeable radius.

There is one verification/documentation gap to tidy before further expansion:
the saved whole-render comparison still covers an early 1,000,000-row GLADE
snapshot. The current native download and all 47 published cache parts have
completion/read-back proofs, but that older whole-render report does not certify
the final combined 23,181,758-row snapshot. Refresh that comparison and the old
progress documentation. This inventory does not run imports or change datasets.

Machine-readable findings and local source manifests:

- [Inventory](../datasets/galaxy-data-review/inventory-2026-12-26.json)
- [Renderer index](../datasets/extragalactic-render/index.json)
- [GLADE completion](../datasets/glade-plus/status.json)
- [Other acquisition completion](../datasets/extragalactic-acquisition/completion.json)
- [Image progress](../datasets/galaxy-images/status.json)
- [Last whole-render comparison](../datasets/extragalactic-render/verification.json)
