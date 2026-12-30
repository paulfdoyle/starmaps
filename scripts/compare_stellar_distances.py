#!/usr/bin/env python3
"""Compare existing EDR3 distance alternatives, preserving each method and errors.

No DR4 identity is inferred. This deliberately bounded lookup uses the held
StarHorse q8 comparison sample plus the full native Bailer-Jones provider.
The full StarHorse registry is independently queryable with sky_registry.connect.
"""
import argparse
import json
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))
from starmaps.sky_registry import connect


def compare(edr3_id):
    if not str(edr3_id).isdigit() or not 0 < int(edr3_id) < 2**63:
        raise ValueError("An exact positive Gaia EDR3 source ID is required")
    ident = str(int(edr3_id))
    with connect(("layers", "bailer_jones")) as db:
        def rows(query, args):
            cursor = db.execute(query, args)
            names = [c[0] for c in cursor.description]
            return [dict(zip(names, row)) for row in cursor.fetchall()]
        sh = rows("SELECT * FROM layers.stellar_distance_alternatives WHERE release='gaia-edr3' AND source_id=?", [ident])
        bj = rows("SELECT method,distance_pc,lower_pc,upper_pc,flag FROM bailer_jones.distance_estimates WHERE source_id=?", [int(ident)])
    comparisons = [dict(starhorse_native_object_id=s["native_object_id"], alternative=b["method"],
                        fractional_difference=(s["distance_pc"] - b["distance_pc"]) / b["distance_pc"])
                   for s in sh for b in bj if s["distance_pc"] and b["distance_pc"] and b["distance_pc"] > 0]
    return dict(release="gaia-edr3", source_id=ident, starhorse_sample=sh, bailer_jones=bj,
                comparisons=comparisons, policy="Alternative measurements of the same EDR3 identity; no averaging, preferred-distance replacement or DR4 conversion",
                scope="StarHorse q8 is a bounded display sample; missing sample match does not mean absent from the complete native StarHorse catalogue")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--edr3-id", required=True)
    parser.add_argument("--output", type=Path)
    args = parser.parse_args()
    result = compare(args.edr3_id)
    text = json.dumps(result, indent=2, allow_nan=False) + "\n"
    if args.output:
        args.output.parent.mkdir(parents=True, exist_ok=True)
        args.output.write_text(text)
    print(text)
