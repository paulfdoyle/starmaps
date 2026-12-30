#!/usr/bin/env python3
"""Plot the complete native cold-load record, including startup and slow frames.

.venv/bin/python scripts/plot_initial_galaxy_loading.py OUTPUT_DIR
Requires the repository's analysis environment (matplotlib).
"""
import json
from collections import defaultdict
from pathlib import Path
import sys


def plot(output):
    import matplotlib
    matplotlib.use('Agg')
    import matplotlib.pyplot as plt

    report = json.loads((output / 'report.json').read_text())
    frames = report['frames']
    buckets = defaultdict(list)
    for frame in frames:
        buckets[int(frame['seconds'])].append(frame)
    seconds = sorted(buckets)

    def series(field, reduce=max):
        return [reduce(f.get(field, 0.) for f in buckets[s]) for s in seconds]

    fig, axes = plt.subplots(3, 1, figsize=(12, 9), sharex=True,
                             constrained_layout=True)
    stats = report['all_frames']
    outcome = 'Complete' if report['completed'] else 'Incomplete diagnostic'
    verification = output / 'verification.json'
    if verification.exists() and not json.loads(verification.read_text())['passed']:
        outcome += ' · verification failed'
    slow_count = stats['over_33_ms']
    fig.suptitle(f"{outcome} · cold downloaded galaxy shapes\n"
                 f"p95 {stats['p95_ms']:.2f} ms · max {stats['max_ms']:.2f} ms · "
                 f"{slow_count:,} {'frame' if slow_count == 1 else 'frames'} over 33.33 ms")
    ax = axes[0]
    ax.plot(seconds, series('frame_ms'), color='#9b3043', lw=.9,
            label='Native frame interval: maximum each second')
    ax.axhline(33.333, color='#9b3043', ls='--', lw=1, label='33.33 ms limit')
    ax.axhline(16.667, color='#666666', ls=':', lw=1, label='16.67 ms')
    ax.set_yscale('log')
    ax.set_ylabel('Frame interval (ms)')
    ax.legend(loc='upper right', fontsize=8)
    peak = max(frames, key=lambda f: f['frame_ms'])
    ax.annotate(f"{peak['frame_ms']:.2f} ms at {peak['seconds']:.2f}s\n{peak['phase'].replace('_', ' ')}",
                xy=(peak['seconds'], peak['frame_ms']), xytext=(.15, .87),
                textcoords='axes fraction', arrowprops=dict(arrowstyle='->'),
                fontsize=8, bbox=dict(facecolor='white', alpha=.9, edgecolor='none'))
    ax.set_ylim(top=peak['frame_ms'] * 1.5)

    ax = axes[1]
    for field, label in [('update_ms', 'App update'), ('poll_ms', 'Index publication'),
                         ('pump_ms', 'Image ingestion'), ('sync_ms', 'Geometry capture/publication'),
                         ('gpu_prepare_ms', 'GPU callback host work')]:
        ax.plot(seconds, series(field), label=label, lw=.9)
    ax.axhline(16.667, color='#666666', ls=':', lw=1)
    ax.set_yscale('symlog', linthresh=1)
    ax.set_ylim(bottom=0)
    ax.set_ylabel('Host work (ms)\nmaximum each second')
    ax.legend(loc='upper left', fontsize=8, ncol=2)

    ax = axes[2]
    ax.plot(seconds, series('initial_loaded'), label='Initial sources prepared')
    ax.plot(seconds, series('published'), label='Published 3D shapes', alpha=.8)
    ax.axhline(report['initial_eligible'], color='#666666', ls='--', lw=1,
               label=f"Initial eligible inventory: {report['initial_eligible']:,}")
    ax.set_ylabel('Galaxies')
    ax.set_xlabel('Seconds from first native update (no warm-up removed)')
    arrivals = ax.twinx()
    arrivals.plot(seconds, series('arrival_loaded'), color='#8c4c9f', ls=':',
                  label='Genuine new arrivals prepared')
    arrivals.set_ylabel('New arrivals', color='#8c4c9f')
    arrivals.set_ylim(0, max(1, max(series('arrival_loaded'), default=0) * 1.1))
    lines, labels = ax.get_legend_handles_labels()
    extra_lines, extra_labels = arrivals.get_legend_handles_labels()
    ax.legend(lines + extra_lines, labels + extra_labels, loc='upper left', fontsize=8)
    for ax in axes:
        ax.grid(alpha=.2)
        ax.set_xlim(left=0)
    path = output / 'loading-performance.png'
    fig.savefig(path, dpi=160)
    plt.close(fig)
    print(path)


if __name__ == '__main__':
    plot(Path(sys.argv[1]))
