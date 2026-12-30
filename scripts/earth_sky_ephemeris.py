#!/usr/bin/env python3
"""Compute an offline observer snapshot for the native Earth sky view."""
import argparse
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))
from starmaps.earth_sky import build, dumps

if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--latitude", type=float, required=True)
    parser.add_argument("--longitude", type=float, required=True)
    parser.add_argument("--height", type=float, default=0)
    parser.add_argument("--name", default="Observer")
    parser.add_argument("--utc", default="now")
    parser.add_argument("--references", action="store_true")
    parser.add_argument("--output", type=Path)
    args = parser.parse_args()
    result = build(args.latitude, args.longitude, args.height, args.utc, args.name, args.references)
    text = dumps(result)+"\n"
    if args.output:
        args.output.parent.mkdir(parents=True, exist_ok=True)
        args.output.write_text(text)
    print(text)
