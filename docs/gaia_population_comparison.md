# Matched population / centre-detail comparison

Compared 25 December 2026 using **eight native Rust/Metal captures**: both modes, face-on and edge-on, with optional distance cuts off and with both enabled.

[Side-by-side local gallery](../data/processed/galaxy_preview_verification/sampling-comparison-20261225T142835Z/comparison.html) · [Full review and original screenshots](../data/processed/galaxy_preview_verification/sampling-comparison-20261225T142835Z/comparison.md) · [Machine-readable verification](../data/processed/galaxy_preview_verification/sampling-comparison-20261225T142835Z/comparison-report.json).

The comparison freezes the **same 746,722,344 eligible model-distance sources**, **1,576,076,877 processed source rows** and **1,424 verified native regions** in both modes. Native region evidence and scientific parent counters match exactly. The sky footprint covers 78.07% of native angular area, with source rows in 177/192 level-2 cells. Acquisition and both live importers continue independently of these frozen snapshots.

Both views use the same Galactic-centre target, 30,000 pc view scale, default illustrative point size and 200,000-star draw cap. Density and nearby-core overlays are off. No source measurements, positions, uncertainties or defaults changed.

| Mode | Retained points | Points passing both cuts | Drawn with cuts off | Drawn with both cuts |
| --- | ---: | ---: | ---: | ---: |
| Population | 1,000,000 | 122,698 | 200,000 | 122,698 |
| Centre detail | 255,027 | 453 | 200,000 | 453 |

Both cuts mean native interval half-width / median ≤20% and native parallax / formal error ≥10. These are counts of retained preview points passing the cuts, not exact counts of qualifying stars in the full scientific parent. The full catalogue has not lost records.

The unfiltered population sample has **82.24% within 1 kpc of the plane**, **77.04% within 5 kpc of the Sun**, and **2.55% beyond 25 kpc**. Edge-on shows a flattened concentration; face-on remains locally biased and contains gaps. The centre-detail sample instead has **20.51%, 2.29% and 30.83%** respectively: its raw spatial quotas greatly emphasize distant sparse regions, giving a rounded cloud. Applying the original unfiltered N/k weights brings centre-detail's estimated parent back to **81.84%, 76.96% and 2.55%**, closely agreeing with population. This is a sampling effect, not a coordinate transformation error.

With both cuts, **99.53% of the population sample is within 5 kpc of the Sun**. The SNR cut is the main driver: SNR alone retains 122,732 population points, while interval width alone retains 931,792. Strict cuts leave very few centre-detail points because that cache already thinned dense nearby volumes. An upstream quality-aware retention scheme would be required to provide a rich centre-detail preview for that subset; filtering a small cache cannot recover omitted points.

For inspection of the acquired observed Galaxy distribution, prefer **Population with cuts off**, or use the interval-width control as an explicitly labelled precision selection. Use SNR ≥10 for local precision-selected work, accepting the loss of distant structure. Use Centre detail for spatial exploration without interpreting its raw point density as physical stellar density. Narrow formal intervals and high SNR do not eliminate every systematic error.

All eight captures passed independent selection, camera, projection, on-screen-count and native-pixel checks. There are **93,336 shared Gaia IDs** with exactly matching native measurements between the caches. All 512 checked glyph positions agree within **0.000085 logical pixels**. Neither mode substitutes stellar distances or invents absent structure.

Reproduce the analysis against these pinned inputs and existing native capture/audit sidecars:

```bash
./.venv/bin/python scripts/compare_galaxy_views.py \
  --comparison data/processed/galaxy_preview_verification/sampling-comparison-20261225T142835Z
```

The local gallery references the original images without editing or resampling the files. The in-app browser rejected its local-file URL, so browser interaction was not used as verification; the native captures and numerical checks are independently available. Hard-linked source bytes in the pinned caches must never be edited. `live-status.json` records actual worker locks and free space separately. Current remains the startup default, individual-star mode remains active, and the 10 GiB physical minimum remains protected by the existing writer reserves.
