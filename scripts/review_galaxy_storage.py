#!/usr/bin/env python3
"""Read-only galaxy storage audit and bounded, in-memory page-codec experiment.

Does not open/control the installed app, rebuild caches, or write source data.
Only the JSON report under datasets/performance/galaxy-storage-review is written.
The codec trial samples 32 evenly spaced 160 KiB spans of the local spatial
payload. Timings are warm in-memory Python/PyArrow trials, not app benchmarks.
"""
import argparse
from datetime import datetime, timezone
import json
from pathlib import Path
import statistics
import subprocess
import time

import numpy as np
import pyarrow as pa

from build_unified_galaxy_map import RECORD

ROOT = Path(__file__).resolve().parents[1]


def files_below(root):
    return [dict(path=str(p), bytes=p.stat().st_size) for p in root.rglob('*') if p.is_file()]


def trial(raw_pages, shuffled, codec_name, level):
    codec = pa.Codec(codec_name, compression_level=level) if level is not None else pa.Codec(codec_name)
    prepare = lambda raw: (np.frombuffer(raw, dtype='u1').reshape(-1, 40).T.copy().tobytes()
                           if shuffled else raw)
    restore = lambda raw: (np.frombuffer(raw, dtype='u1').reshape(40, -1).T.copy().tobytes()
                           if shuffled else raw)
    started = time.perf_counter()
    encoded = [codec.compress(prepare(raw)).to_pybytes() for raw in raw_pages]
    encode_ms = (time.perf_counter() - started) * 1000
    durations = []
    for _ in range(5):
        started = time.perf_counter()
        decoded = [restore(codec.decompress(block, len(raw)).to_pybytes())
                   for block, raw in zip(encoded, raw_pages)]
        durations.append((time.perf_counter() - started) * 1000)
        assert all(a == b for a, b in zip(raw_pages, decoded)), 'Lossless page verification failed'
    raw_bytes = sum(map(len, raw_pages))
    return dict(layout='byte_shuffled_40' if shuffled else 'current_aos_40', codec=codec_name,
                level=level, raw_bytes=raw_bytes, compressed_bytes=sum(map(len, encoded)),
                size_fraction=sum(map(len, encoded)) / raw_bytes,
                encode_ms=encode_ms, decode_and_restore_median_ms=statistics.median(durations),
                per_page_decode_and_restore_median_ms=statistics.median(durations) / len(raw_pages),
                exact_roundtrip=True)


def main(output):
    base = Path.home() / 'Library/Caches/Starmaps'
    cache = base / 'unified-galaxies-v1'
    pointer_bytes = (cache / 'index.json').read_bytes()
    pointer = json.loads(pointer_bytes)
    generation = Path(pointer['path'])
    manifest = json.loads((generation / 'manifest.json').read_text())
    index = json.loads((ROOT / 'datasets/extragalactic-render/index.json').read_text())
    publications = index['collections'] + [json.loads((ROOT / 'datasets/sga-2020/render-source.json').read_text())]
    publication_inventory = [dict(source=p['source'], records=p['records'], parts=len(p['parts']),
                                  bytes=sum(part['bytes'] for part in p['parts'])) for p in publications]
    inventories = []
    for directory in sorted(base.iterdir()):
        if directory.is_dir():
            files = files_below(directory)
            inventories.append(dict(cache=directory.name, bytes=sum(f['bytes'] for f in files), files=files))
    data = np.memmap(generation / 'leaves.bin', dtype=RECORD, mode='r')
    page_rows = 4096
    starts = np.linspace(0, len(data) - page_rows, 32, dtype=np.int64)
    pages = [data[start:start + page_rows].tobytes() for start in starts]
    trials = [trial(pages, shuffled, codec, level)
              for shuffled in [False, True]
              for codec, level in [('lz4_frame', None), ('zstd', 1), ('zstd', 3)]]
    # Verify a proposed hot/cold layout can preserve every *existing display*
    # field and exact 64-bit IDs/locators. Native Float64 measurements stay in
    # the scientific files. This is a feasibility experiment, not a migration.
    hot_dtype = np.dtype([('xyz', '<f4', 3), ('radius', '<f4'), ('flags', '<u4')])
    cold_dtype = np.dtype([('id', '<u8'), ('locator', '<u8')])
    assert hot_dtype.itemsize == 20 and cold_dtype.itemsize == 16
    for raw in pages:
        r = np.frombuffer(raw, dtype=RECORD)
        hot, cold = np.empty(len(r), hot_dtype), np.empty(len(r), cold_dtype)
        hot['xyz'], hot['radius'] = r['xyz'], r['radius']
        hot['flags'] = (r['masks'].astype('u4') | r['source'].astype('u4') << 16
                        | r['method'].astype('u4') << 20 | r['nearest'].astype('u4') << 23
                        | r['members'].astype('u4') << 24)
        cold['id'], cold['locator'] = r['id'], r['locator']
        rebuilt = np.zeros(len(r), dtype=RECORD)
        rebuilt['xyz'], rebuilt['radius'] = hot['xyz'], hot['radius']
        rebuilt['id'], rebuilt['locator'] = cold['id'], cold['locator']
        for field, shift, mask in [('masks', 0, 65535), ('source', 16, 15), ('method', 20, 7),
                                   ('nearest', 23, 1), ('members', 24, 15)]:
            rebuilt[field] = (hot['flags'] >> shift) & mask
        rebuilt['pad'] = r['pad']  # Padding is not scientific content.
        assert rebuilt.tobytes() == raw
    queries = json.loads((ROOT / 'datasets/performance/unified-galaxies/actual-query-report.json').read_text())
    # Read-only inventory, without filesystem throughput tests on shared drives.
    links = []
    usb = subprocess.run(['system_profiler', 'SPUSBHostDataType', '-json'],
                         capture_output=True, text=True, timeout=25)
    def collect_links(value):
        if isinstance(value, dict):
            name = value.get('_name', '')
            if any(part in name.lower() for part in ['portable ssd t5', 'aj30']):
                links.append(dict(device=name, negotiated_link=value.get('USBDeviceKeyLinkSpeed')))
            for child in value.values():
                collect_links(child)
        elif isinstance(value, list):
            for child in value:
                collect_links(child)
    if usb.returncode == 0:
        collect_links(json.loads(usb.stdout))
    result = dict(
        measured_utc=datetime.now(timezone.utc).isoformat(),
        scope='Galaxy catalogue and local runtime caches; not a whole-project/drive usage audit or native-app benchmark',
        installed_app_touched=False, source_or_cache_modified=False,
        current_usb_links=links,
        publications=publication_inventory,
        published_bytes=sum(p['bytes'] for p in publication_inventory),
        local_caches=inventories,
        spatial=dict(generation=manifest['generation'], records=manifest['variants'],
                     nodes=manifest['nodes'], shapes=manifest['shapes'], files=manifest['files'],
                     all_on_eligible_entries=manifest['totals'][7],
                     additional_placement_records=manifest['variants'] - manifest['totals'][7]),
        existing_query_evidence={k: queries[k] for k in ['scope', 'open_ms', 'query_median_ms', 'query_p95_ms', 'query_max_ms']},
        codec_experiment=dict(
            scope='32 evenly spaced spans of existing internal-SSD leaves; independent 160 KiB blocks; five warm in-memory decode repetitions. Includes Python allocation and unshuffle. Excludes filesystem latency, native Rust overhead, checksums and app frame delivery; no projected speedup claimed',
            sample_pages=len(pages), page_bytes=page_rows * 40, raw_bytes=sum(map(len, pages)),
            fraction_of_payload=sum(map(len, pages)) / (generation / 'leaves.bin').stat().st_size,
            results=trials),
        hot_cold_feasibility=dict(
            hot_bytes_per_record=20, cold_bytes_per_record=16, previous_bytes_per_record=40,
            geometry_read_fraction=0.5, combined_size_fraction=0.9,
            projected_hot_bytes=manifest['variants'] * 20,
            projected_cold_bytes=manifest['variants'] * 16,
            caveat='Layout arithmetic before secondary-index/alignment overhead, not a production benchmark. Two padding bytes omitted and existing display flags packed losslessly. Native Float64 fields and source IDs unchanged',
            sampled_existing_display_fields_bit_exact=True))
    assert (cache / 'index.json').read_bytes() == pointer_bytes, 'Cache generation changed during audit'
    output.parent.mkdir(parents=True, exist_ok=True)
    output.write_text(json.dumps(result, indent=2) + '\n')
    print(json.dumps({k: result[k] for k in ['published_bytes', 'spatial', 'codec_experiment', 'hot_cold_feasibility']}, indent=2))


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--output', type=Path, default=ROOT / 'datasets/performance/galaxy-storage-review/review.json')
    main(parser.parse_args().output)
