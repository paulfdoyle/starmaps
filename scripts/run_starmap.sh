#!/bin/bash
# Keep Rust downloads, compiler output and scratch files on the catalogue disk.
set -euo pipefail
cd "$(dirname "$0")/.."
volume=$(python3 scripts/link_starmap.py --print-volume)
export STARMAPS_VOLUME="$volume"
root="$volume/starmaps-data"
for item in datasets data/raw/candidates data/processed/candidates; do
    if [[ ! -d "$item" || ! "$item" -ef "$root/$item" ]]; then
        echo "Missing or misdirected external data link: $item" >&2
        exit 1
    fi
done
[[ -d "$root/catalogues/galaxy-images/v1" ]] || { echo "Missing STARMAP catalogue store" >&2; exit 1; }
build="$volume/.rust-build"
export CARGO_HOME="$build/cargo" RUSTUP_HOME="$build/rustup"
export TMPDIR="$build/tmp" CARGO_TARGET_DIR="$build/target"
export PATH="$CARGO_HOME/bin:$PATH"
mkdir -p "$TMPDIR"
cargo build --locked --release -p starmaps-app --bin starmaps-app
# The viewer locates several large, regenerable indexes relative to HOME.
mkdir -p "$root/runtime"
HOME="$root/runtime" exec "$CARGO_TARGET_DIR/release/starmaps-app" "$@"
