#!/usr/bin/env python3
"""Publish existing catalogues for the native sky / 3D viewer; no downloads."""
import argparse
import json
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))
from starmaps.sky_layers import publish
from starmaps.sky_registry import DEFAULT

if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, default=DEFAULT)
    parser.add_argument("--through", type=int, choices=range(1, 6), default=5)
    args = parser.parse_args()
    print(json.dumps(publish(args.output, args.through), indent=2))
