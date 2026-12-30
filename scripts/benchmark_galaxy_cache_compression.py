#!/usr/bin/env python3
"""Read-only source review; benchmark codecs using temporary derived files."""
import hashlib
import json
from pathlib import Path
import shutil
import tempfile
import time
import pyarrow as pa
import pyarrow.ipc as ipc


def main():
    root = Path(__file__).resolve().parents[1]
    output = root / "datasets/performance/system"
    output.mkdir(parents=True, exist_ok=True)
    if shutil.disk_usage(output).free < 20 * 1024**3:
        raise RuntimeError("Not enough space above the project's 20 GiB writer reserve")
    index = json.loads((root / "datasets/extragalactic-render/index.json").read_text())
    source = next(c for c in index["collections"] if c["source"] == "glade")
    part = source["parts"][0]
    original = ipc.open_file(pa.memory_map(part["path"], "r"))
    hashes = [hashlib.sha256(original.get_batch(i).serialize().to_pybytes()).hexdigest()
              for i in range(original.num_record_batches)]
    results = {}
    with tempfile.TemporaryDirectory(prefix="codec-", dir=output) as temp:
        for codec in [None, "lz4", "zstd"]:
            path = Path(temp) / f"{codec or 'uncompressed'}.arrow"
            started = time.monotonic()
            with ipc.new_file(path, original.schema, options=ipc.IpcWriteOptions(compression=codec)) as writer:
                for i in range(original.num_record_batches):
                    writer.write_batch(original.get_batch(i))
            write_seconds = time.monotonic() - started
            started = time.monotonic()
            decoded = ipc.open_file(pa.memory_map(str(path), "r"))
            rows = sum(decoded.get_batch(i).num_rows for i in range(decoded.num_record_batches))
            read_seconds = time.monotonic() - started
            assert decoded.schema.equals(original.schema, check_metadata=True)
            actual = [hashlib.sha256(decoded.get_batch(i).serialize().to_pybytes()).hexdigest()
                      for i in range(decoded.num_record_batches)]
            assert actual == hashes, f"Lossless round-trip failed for {codec}"
            results[codec or "uncompressed"] = dict(bytes=path.stat().st_size, rows=rows,
                write_seconds=write_seconds, warm_read_seconds=read_seconds,
                exact_decoded_batch_and_schema_match=True)
            del decoded
    baseline = results["uncompressed"]["bytes"]
    for result in results.values():
        result["size_fraction"] = result["bytes"] / baseline
    report = dict(source_part=part["path"], source_sha256=part["sha256"], results=results,
        scope="One GLADE partition; warm-cache reads. Not representative of all partitions or a controlled cold-start benchmark.",
        original_cache_changed=False, temporary_files_removed=True)
    (output / "compression.json").write_text(json.dumps(report, indent=2) + "\n")
    print(json.dumps(report, indent=2))


if __name__ == "__main__":
    main()
