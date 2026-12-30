#!/usr/bin/env python3
"""Prepare full-catalogue GPU benchmark input from existing verified Arrow data.

Uses bounded Arrow batches. Originals are read-only. The temporary .bin is about
350 MB and can be removed after the ignored native GPU benchmark has run.
"""
import json
from pathlib import Path
import time
import numpy as np
import pyarrow as pa
import pyarrow.ipc as ipc


def main():
    root = Path(__file__).resolve().parents[1]
    out = root / "datasets/performance/glade"
    out.mkdir(parents=True, exist_ok=True)
    started = time.monotonic()
    index = json.loads((root / "datasets/extragalactic-render/index.json").read_text())
    source = next(c for c in index["collections"] if c["source"] == "glade")
    count, maximum = 0, 1.
    with (out / "gpu-input.bin").open("wb") as stream:
        for part in source["parts"]:
            reader = ipc.open_file(pa.memory_map(part["path"], "r"))
            for i in range(reader.num_record_batches):
                batch = reader.get_batch(i)
                def column(name):
                    return batch.column(batch.schema.get_field_index(name)).to_numpy(zero_copy_only=False)
                mask = (column("kind") == 0) & ((column("flags") & 11) == 3)
                if not np.any(mask):
                    continue
                ra, dec = np.deg2rad(column("ra_deg")[mask]), np.deg2rad(column("dec_deg")[mask])
                distance = column("distance_mpc")[mask]
                points = np.column_stack([distance * np.cos(dec) * np.cos(ra),
                                          distance * np.cos(dec) * np.sin(ra),
                                          distance * np.sin(dec), column("method")[mask]]).astype("<f4")
                stream.write(points.tobytes())
                count += len(points)
                maximum = max(maximum, float(np.max(distance)))
    report = dict(catalogue="glade", native_rows=source["records"],
                  galaxy_class_records=source["galaxy_records"],
                  eligible_default_distance_centres=count, max_distance_mpc=maximum,
                  index_fingerprint=index["fingerprint"], bytes=count * 16,
                  seconds_to_prepare=time.monotonic() - started)
    (out / "gpu-input.json").write_text(json.dumps(report, indent=2) + "\n")
    print(json.dumps(report, indent=2))


if __name__ == "__main__":
    main()
