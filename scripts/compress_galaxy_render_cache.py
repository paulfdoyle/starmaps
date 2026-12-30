#!/usr/bin/env python3
"""Publish a lossless compressed generation, preserving every input and index.

Prepare first, validate the prepared index with the Rust reader,
then run with --activate-prepared and --rust-report. Uses the publisher's lock and byte-for-byte decoded
batch comparisons; never changes native catalogues or existing render parts.
"""
import argparse
import copy
import fcntl
import hashlib
import json
import os
from pathlib import Path
import time

import pyarrow as pa
import pyarrow.ipc as ipc
import publish_galaxy_catalogues as publisher


def batch_hash(batch):
    return hashlib.sha256(batch.serialize().to_pybytes()).hexdigest()


def prepare(index_path, store):
    before_bytes = index_path.read_bytes()
    previous = json.loads(before_bytes)
    document = copy.deepcopy(previous)
    publisher.guard(store, 256 * 2**20)
    store.mkdir(parents=True, exist_ok=True)
    original_bytes = compressed_bytes = records = 0
    for collection in document['collections']:
        for i, part in enumerate(collection['parts']):
            publisher.guard(store, 256 * 2**20)
            original = Path(part['path'])
            if publisher.file_sha256(original) != part['sha256']:
                raise ValueError(f'Original render checksum mismatch: {original}')
            key = hashlib.sha256((collection['source'] + part['source_parquet_sha256']
                                  + publisher.LOADED_NORMALIZER_SHA256).encode()).hexdigest()
            target = store / (key + '.arrow')
            if target == original:
                # Already activated with this exact writer version.
                compressed_bytes += part['bytes']
                original_bytes += part.get('lossless_migration_from', {}).get('bytes', part['bytes'])
                records += part['rows']
                continue
            temporary = target.with_suffix('.arrow.part')
            source = ipc.open_file(pa.memory_map(str(original), 'r'))
            try:
                with ipc.new_file(temporary, source.schema,
                                  options=ipc.IpcWriteOptions(compression='zstd')) as writer:
                    for j in range(source.num_record_batches):
                        writer.write_batch(source.get_batch(j))
                restored = ipc.open_file(pa.memory_map(str(temporary), 'r'))
                if not source.schema.equals(restored.schema, check_metadata=True):
                    raise ValueError('Compressed schema metadata changed')
                if source.num_record_batches != restored.num_record_batches:
                    raise ValueError('Compressed batch inventory changed')
                rows = 0
                for j in range(source.num_record_batches):
                    a, b = source.get_batch(j), restored.get_batch(j)
                    if batch_hash(a) != batch_hash(b):
                        raise ValueError(f'Decoded values or validity bits changed: {original}, batch {j}')
                    rows += b.num_rows
                if rows != part['rows']:
                    raise ValueError('Compressed record count changed')
                del restored, source
                with temporary.open('rb') as handle:
                    os.fsync(handle.fileno())
                temporary.replace(target)
            finally:
                temporary.unlink(missing_ok=True)
            old = {k: part[k] for k in ['path', 'sha256', 'bytes']}
            part.update(path=str(target), sha256=publisher.file_sha256(target),
                        bytes=target.stat().st_size, storage_codec='zstd',
                        storage_generation='v2-zstd', lossless_migration_from=old,
                        all_source_records_and_normalized_values_readback_verified=True)
            publisher.durable_json(target.with_suffix('.json'), part)
            original_bytes += old['bytes']; compressed_bytes += part['bytes']; records += rows
            print(f"{collection['source']} {i+1}/{len(collection['parts'])}: {rows:,} rows verified", flush=True)
    document['previous_normalizer_sha256'] = previous.get('normalizer_sha256')
    document['normalizer_sha256'] = publisher.LOADED_NORMALIZER_SHA256
    document['storage_codec'] = 'zstd'
    document.pop('fingerprint', None)
    fingerprint = hashlib.sha256(json.dumps(document, sort_keys=True).encode()).hexdigest()
    document['fingerprint'] = fingerprint
    generations = index_path.parent / 'generations'
    generations.mkdir(exist_ok=True)
    prior = generations / ('before-zstd-' + hashlib.sha256(before_bytes).hexdigest() + '.json')
    if not prior.exists():
        publisher.durable_json(prior, previous)
    prepared = generations / ('zstd-' + fingerprint + '.json')
    publisher.durable_json(prepared, document)
    report = dict(prepared_index=str(prepared), rollback_index=str(prior), activated=False,
                  active_index_sha256=hashlib.sha256(before_bytes).hexdigest(),
                  original_render_bytes=original_bytes, compressed_render_bytes=compressed_bytes,
                  size_fraction=compressed_bytes / original_bytes, verified_records=records,
                  all_decoded_batches_bitwise_equal=True, originals_preserved=True,
                  updated_unix=time.time())
    publisher.durable_json(index_path.parent / 'compression-migration.json', report)
    return report


def activate(index_path, prepared, rust_report):
    report_path = index_path.parent / 'compression-migration.json'
    report = json.loads(report_path.read_text())
    checked = json.loads(rust_report.read_text())
    data = prepared.read_bytes()
    if (str(prepared) != report['prepared_index']
            or checked.get('equivalent_counts_indices_and_gpu_bytes') is not True
            or hashlib.sha256(data).hexdigest() != checked['prepared_index_sha256']
            or hashlib.sha256(index_path.read_bytes()).hexdigest() != report['active_index_sha256']):
        raise ValueError('Prepared generation, Rust validation or active index changed')
    document = json.loads(data)
    for collection in document['collections']:
        for part in collection['parts']:
            if publisher.file_sha256(Path(part['path'])) != part['sha256']:
                raise ValueError('Verified compressed part changed before activation')
    publisher.durable_json(index_path, document)
    report.update(activated=True, rust_validation=str(rust_report))
    publisher.durable_json(report_path, report)
    return report


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--activate-prepared', type=Path)
    parser.add_argument('--rust-report', type=Path)
    parser.add_argument('--index', type=Path, default=publisher.CONTROL / 'index.json')
    parser.add_argument('--store', type=Path, default=publisher.STORE)
    args = parser.parse_args()
    with (args.index.parent / '.publisher.lock').open('a+') as lock:
        fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        if args.activate_prepared:
            if not args.rust_report:
                parser.error('--rust-report is required for activation')
            report = activate(args.index, args.activate_prepared, args.rust_report)
        else:
            report = prepare(args.index, args.store)
        print(json.dumps(report, indent=2))
