# Dock launch and Samsung_T5 access

The Dock points to the single canonical application at
`~/Applications/Starmaps.app` (`local.starmaps.viewer`). Native catalogue paths
come from the repository's verified indexes, rather than the shell's working
directory. The installed app includes a removable-drive purpose message. No drive
permission reset or security exception was needed for the successful launch.

## Findings and changes

The installed app, launched through macOS LaunchServices, successfully read and
rendered the complete NED catalogue from Samsung_T5 without a permission prompt.
The wait was in external-file opens, not a permission-denied error. An independent
Python control also took 2.07 seconds to open a 21 MB Arrow file, then only
0.009 seconds to read/hash its warm contents. Full GLADE previously repeated
external opens and validation over 47 parts before showing its numeric map.
This does not identify the underlying cause of the drive's open latency.

One earlier live process also outlived a replacement of its signed app bundle.
The installer now stages, signs and verifies the new bundle, stops only processes
running the exact installed executable, waits for exit, and then replaces the
bundle. If those processes cannot exit, installation aborts with the existing
bundle intact. The bundle identifier, application path and Dock icon stay the
same. Installer tests cover exact process matching, exit waiting and timeout.

User-initiated catalogue/image/detail work now holds a scoped macOS
`NSProcessInfo` activity. Each assertion ends on completion, failure or
cancellation and allows idle system sleep. This follows
[Apple's guidance for user-initiated asynchronous work](https://developer.apple.com/library/archive/documentation/Performance/Conceptual/power_efficiency_guidelines_osx/PrioritizeWorkAtTheAppLevel.html).
It avoids App Nap deferral, but is not claimed to resolve the underlying external
I/O latency. Launch timing logs live in `~/Library/Logs/Starmaps/`.

## Disposable local GLADE numeric index

A fully verified GLADE read writes a local 48-byte-per-record numeric index under
`~/Library/Caches/Starmaps/catalogue-index-v1/<generation>/`. Its binary payload
is **1,112,724,384 bytes** (about 1.04 GiB), plus a small JSON manifest. It contains
every GLADE record's original Float64 numeric values, flags, native row locator
and lossless type/method codes. The cache keeps the original NaN bits and signed
zero values; it does not round coordinates or sample records.

The key binds the catalogue and all original render-part hashes. The manifest
also binds record counts, part inventories, original Parquet provenance, label
dictionaries and detail-page mappings. Every local load verifies payload size,
SHA256 of both the manifest and payload, codes, numeric validity, unique native
locators and catalogue inventory.
A missing/stale/corrupt cache falls back to the original verified parts. Writes
are atomic, publish the manifest last, read back their checksum, and preserve a
20 GiB writer reserve. A cache-write failure does not invalidate a successfully
loaded catalogue. This is a regenerable cache, not another source catalogue.

The map no longer needs to open all 47 external Arrow files. Metadata readers
start unopened. Selecting an object or searching names opens the relevant
original part and checks its complete SHA256, schema, source provenance and
units before returning native details. Already verified handles and bounded
detail pages are reused. Name searches across the entire catalogue may still
open many parts; Samsung_T5 must remain connected for cold details, images and
other externally stored catalogues. Nothing is deleted or moved from the drive.

The existing 2 GiB managed resident-cache target and all views remain available.
The numeric index replaces the same in-memory all-record index when loaded; it
does not add a second permanent copy in RAM.

## Verification

```sh
python3 -m unittest discover -s tests -p test_macos_installer.py
cargo test --release --locked --offline -p starmaps-app extragalactic_catalogue --lib
cargo test --release --locked --offline -p starmaps-app lazy_details_match_eager_rows_filters_search_and_eviction --lib -- --ignored
cargo run --release --locked --offline -p starmaps-app --bin verify-galaxy-index -- datasets/performance/dock-launch/local-index-verification.json
python3 scripts/install_macos_app.py --skip-build
```

The bounded real-GLADE fixture compares every numeric bit, all native text,
quality/type filters, queries, full sky/map GPU bytes, page eviction and
cancellation against the original eager reader. It checks unopened metadata,
damaged numeric-cache rejection, stale-generation rejection and rejection of
a damaged original when cold details are requested. A small independent unit
fixture covers custom NaN payloads, signed zero, sparse native locators and
numeric-map availability while an original file is absent.

Production and Dock verification evidence is saved in
`datasets/performance/dock-launch/`.

The final index verification loaded all 23,181,758 numeric records in **2.17
seconds** and matched every original sky/map index and GPU byte. This measures
the numeric load only, not complete application startup. The first cache build
took 241 seconds with concurrent external work. The normal installed launch
verified both requested external parts and finished native detail loading by
10.54 seconds. Computer Use confirmed the full 21,884,622-centre map, native
name list and original details for catalogue ID 1253547 (source row 1253546).
The app was left open in that catalogue. Dock preferences contain exactly one
Starmaps entry, targeting this installed bundle. See
`datasets/performance/dock-launch/final-report.json` and the referenced original
launch log. No further bundle replacement was performed after this live check.

## SGA startup stall follow-up

The live Dock app was able to load the SGA galaxy PGC1059782 and its original survey cutout from Samsung_T5. The earlier sample showed a worker waiting in the OS external-file open; no permission-denied error or permission dialog was observed. This update avoids repeating that large external publication open after a verified read. It does not claim to repair USB hardware or alter macOS privacy settings.

`sky_publication_cache.rs` keeps the exact compressed SGA publication under `~/Library/Caches/Starmaps/sky-publications-v1/<publication-sha256>.json.gz`. Every load verifies the complete SHA-256 against the current published manifest before parsing every record. A changed manifest selects a new key. Missing or corrupt entries fall back to the original, and a valid source read atomically repairs the cache. Cache write failure leaves the verified source usable. All native identity, coordinate, distance and provenance checks still run. The parser now buffers gzip output in 64 KiB blocks rather than requesting individual decompressed bytes.

The current compressed publication is 70,243,267 bytes (about 67 MiB); the source catalogue and all images remain on Samsung_T5. Published cache entries have a 512 MiB disk budget with oldest entries evicted first, and writes preserve 20 GiB of internal free space. This is separate from the existing managed resident-memory target. A cold cache still needs the original drive read; cached catalogue metadata can load without reopening it. Cold images/details continue to use their original verified stores.

The read-only `verify-sky-startup` utility loads all published sky objects and warms only this disposable cache. It verified 383,620 SGA and 204,733 HECATE records, unchanged comparison-galaxy values and original catalogue hashes. The local-cache run took 3.85 seconds overall, including 2.31 seconds to read and decode SGA, and used the verified local compressed cache. These are catalogue load timings, not complete GUI startup measurements.

```sh
cargo test --release --locked --offline -p starmaps-app --lib sky_publication_cache
cargo test --release --locked --offline -p starmaps-app --lib sky_layers::
cargo run --release --locked --offline -p starmaps-app --bin verify-sky-startup -- datasets/performance/dock-sga-access/local-cache-read.json
```

Evidence is in `datasets/performance/dock-sga-access/`. Four cache tests cover offline reuse, corruption and generation checks, bad-source rejection, size bounds, write failure and safe pruning. Four sky-layer tests and 51 application tests also pass. Launch logs now identify cache read/hit, source read/verification and decode start/completion separately. The sky-layer audit retains the original publication path/hash and reports which read path was used.

The selected 3D galaxy also has one independent, bounded image-loading slot. It no longer waits for an unrelated atlas preview batch to finish. Retargeting cannot create more concurrent priority jobs, and a late preview of the same sealed observation cannot replace newer selected detail. A genuinely changed receipt still refreshes the source attribution. Focused-view readiness depends on its own verified image, rather than the atlas backlog. Two regression tests hold the background receiver to exercise these cases. Selected-image launch diagnostics identify the exact verified original JPEG and model-ready time. The final application suite now passes 53 tests.

### Galaxy images after a removable drive reconnect

The galaxy photo loader now probes its HECATE and SGA store volumes once per second on a bounded background worker. It detects removal, return at the same path, and replacement mount identity independently of image-index timestamps. A return clears image-read backoff and refreshes the local image inventory; the existing selected-object draw request then reloads the verified photo and photo-coloured 3D model. Camera position, rotation, catalogue records and already resident images are retained. The inspector explains that a missing drive will retry automatically.

Failed/disconnected worker channels release their loading slots. Work from before a volume change cannot publish stale results or queue download requests after cancellation. A selected image may bypass an obsolete blocked read, with at most two retired reads plus the usual selected and background slots; repeated cable changes cannot create unlimited workers. Retired reads are never joined on the UI thread. Idle windows schedule another update to process drive probes and read completions. A genuinely stalled OS/device read can still delay recovery if all bounded replacement slots are occupied until the OS releases one.

Regression checks use temporary stores under `datasets/`, without unplugging the real drive or altering original catalogues/photos:

```sh
cargo test --release --locked --offline -p starmaps-app --bin starmaps-app
```

The reconnect test renames a temporary store away and back, verifies a sealed JPEG, loads the 512×512 photo and all 24,576 detail points, and rejects an old held failure after successful recovery. Additional checks cover mount identity, retained resident detail, disconnected channels and bounded workers across repeated removal.
