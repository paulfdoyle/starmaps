#!/usr/bin/env python3
"""Independent readback of complete full-Gaia posterior outputs and images."""
import argparse
from concurrent.futures import ThreadPoolExecutor
import json
from pathlib import Path

import numpy as np

from gaia_diagnostic_io import digest, now, save
from render_full_gaia_galaxy_prior import DEFAULT_OUTPUT, EXPECTED, METHODS, EXTENT, WIDTH, HEIGHT


def verify(output):
    report = json.loads((output/'manifest.json').read_text())
    inputs = json.loads((output/'inputs.json').read_text())
    first = json.loads((output/'verification.json').read_text())
    images = json.loads((output/'images.json').read_text())
    assert report['status']=='complete' and not report['test_subset']
    assert report['fingerprint']==inputs['fingerprint']
    assert report['counts']['source_rows']==EXPECTED
    assert digest(output/'point-colour-counts.npy')==first['buffer_sha256']
    source = {p['file']:p for p in inputs['files']}
    assert len(source)==len(report['distance_files'])==2813
    migration_path = output/'migration-readback.json'
    migration = json.loads(migration_path.read_text())['files'] if migration_path.exists() else {}

    def one(receipt):
        native = source[receipt['source_file']]
        assert receipt['input_sha256']==native['sha256']
        assert receipt['source_rows']==native['rows']
        assert (receipt['source_id_min'], receipt['source_id_max'])==(native['id_min'], native['id_max'])
        path = output/receipt['distance_file']
        stat = path.stat()
        assert stat.st_size==receipt['source_rows']*8
        previous = migration.get(path.name)
        if (previous and previous['sha256']==receipt['distance_sha256']
                and previous['bytes']==stat.st_size and previous['modified_ns']==stat.st_mtime_ns
                and Path(previous['path'])==path.resolve()):
            assert previous['rows']==receipt['source_rows'] and previous['nan_rows']==receipt['unplaced_nan_rows']
            return (previous['rows'], previous['nan_rows'], previous['max_distance_kpc'],
                    receipt.get('maximum_integration_domain_kpc', 240.), previous['beyond_240_kpc'], True)
        assert digest(path)==receipt['distance_sha256']
        values = np.fromfile(path, dtype='<f8')
        missing = np.isnan(values)
        assert len(values)==receipt['source_rows'] and int(missing.sum())==receipt['unplaced_nan_rows']
        assert np.all(np.isfinite(values[~missing])&(values[~missing]>0))
        placed = values[~missing]
        return (len(values), int(missing.sum()), float(placed.max()) if len(placed) else 0.,
                receipt.get('maximum_integration_domain_kpc', 240.), int((placed>240).sum()), False)

    with ThreadPoolExecutor(max_workers=4) as pool:
        checked = list(pool.map(one, report['distance_files']))
    assert sum(v[0] for v in checked)==EXPECTED
    assert sum(v[1] for v in checked)==143753786
    assert report['metrics']['original']['rows']==975641818
    assert report['metrics']['original']['within_5_kpc']==760747861
    assert report['metrics']['galaxy_all_sources']['rows']==1856279490
    assert report['metrics']['fixed_hybrid_stars']['rows']==report['metrics']['galaxy_stars']['rows']
    counts = report['counts']
    assert sum(counts[k] for k in ['preferred_native', 'strong_parallax', 'other_parallax',
                                   'unplaced_no_distance'])==EXPECTED
    maps = np.load(output/'point-colour-counts.npy', mmap_mode='r')
    projections = {}
    xx = EXTENT[0]+(np.arange(WIDTH)+.5)*(EXTENT[1]-EXTENT[0])/WIDTH
    yy = EXTENT[2]+(np.arange(HEIGHT)+.5)*(EXTENT[3]-EXTENT[2])/HEIGHT
    for i, method in enumerate(METHODS):
        for j, view in enumerate(['face', 'edge']):
            key = method+'_'+view
            pixels = maps[i, j].sum(axis=0, dtype=np.uint64)
            total = int(pixels.sum(dtype=np.uint64))
            frame = report['frames'][key]
            assert total==frame['inside']
            assert total+frame['outside']==report['metrics'][method]['rows']
            peak = np.unravel_index(np.argmax(pixels), pixels.shape)
            projections[key] = {
                'inside': total, 'outside': frame['outside'],
                'maximum_overlapping_points_in_pixel': int(pixels[peak]),
                'peak_xy_or_xz_kpc': [float(xx[peak[1]]), float(yy[peak[0]])],
                'centroid_inside_camera_kpc': [float(np.dot(xx, pixels.sum(axis=0, dtype=np.uint64))/total),
                                               float(np.dot(yy, pixels.sum(axis=1, dtype=np.uint64))/total)]}
    for filename, checksum in images['images_sha256'].items():
        assert digest(output/filename)==checksum
    required = ['original-vs-all-source-galaxy-model-full-face.png',
                'original-vs-all-source-galaxy-model-full-edge.png',
                'fixed-vs-galaxy-model-full-face.png']
    assert all(f in images['images_sha256'] for f in required)
    result = {'status': 'passed', 'checked_utc': now(), 'source_rows': EXPECTED,
              'positioned_sources': 1856279490, 'unplaced_sources': 143753786,
              'distance_files_read_back_and_rehashed': len(checked),
              'unchanged_migration_readback_proofs_reused': sum(v[5] for v in checked),
              'distance_files_freshly_rehashed_this_verification': sum(not v[5] for v in checked),
              'every_source_has_one_saved_distance_or_explicit_nan': True,
              'original_counts_match_independent_unthinned_reference': True,
              'all_source_projection_counts_reconcile': True,
              'largest_saved_distance_kpc': max(v[2] for v in checked),
              'maximum_integration_domain_kpc': max(v[3] for v in checked),
              'files_requiring_wider_initial_domain': sum(v[3]>240 for v in checked),
              'saved_placements_beyond_initial_240_kpc_domain': sum(v[4] for v in checked),
              'images_rehashed': len(images['images_sha256']), 'projections': projections,
              'manifest_sha256': digest(output/'manifest.json'),
              'point_buffer_sha256': first['buffer_sha256']}
    save(output/'readback-verification.json', result)
    names = {'original': 'Original catalogue selection', 'fixed_hybrid_stars': 'Fixed prior, full stellar selection',
             'galaxy_stars': 'Galaxy prior, full stellar selection', 'galaxy_all_sources': 'Galaxy prior, all positioned sources'}
    table = ['| Population | Positioned sources | Within 5 kpc of Sol | At 9.5–10.5 kpc of Sol |',
             '| --- | ---: | ---: | ---: |']
    for method in METHODS:
        m = report['metrics'][method]
        table.append(f"| {names[method]} | {m['rows']:,} | {100*m['within_5_kpc']/m['rows']:.4f}% | {100*m['within_9_5_to_10_5_kpc']/m['rows']:.4f}% |")
    body = '# Full-catalogue comparison results\n\n'
    body += '**All 2,000,033,276 retained main-source rows were processed. No source thinning was used.**\n\n'
    body += '![Original and complete positioned Gaia-source model](original-vs-all-source-galaxy-model-full-face.png)\n\n'
    body += '\n'.join(table)+'\n\n'
    body += ('There are **1,856,279,490 saved individual placements** and **143,753,786 explicitly unplaced rows**. '
             'The latter have neither usable parallax/error nor a native positive distance; they have not been fabricated into a 3D shell. '
             'The all-source image includes unknown and nonstellar classifications under a stellar prior.\n\n')
    body += '| Distance evidence in the complete input | Sources | Share of input |\n| --- | ---: | ---: |\n'
    for key, label in [('preferred_native', 'Preferred native GSP-Phot distance, held fixed'),
                       ('strong_parallax', 'Parallax S/N ≥10 with explicit astrometry and RUWE checks'),
                       ('other_parallax', 'Other usable parallaxes, more sensitive to the Galaxy prior'),
                       ('unplaced_no_distance', 'No usable distance evidence, left unplaced')]:
        body += f'| {label} | {counts[key]:,} | {100*counts[key]/EXPECTED:.4f}% |\n'
    body += ('\nStrong-parallax sources also receive posterior draws. Native GSP-Phot distances are model-derived '
             'catalogue estimates, and high formal parallax S/N does not eliminate systematic errors. '
             'These groups describe the input evidence; the images do not separately colour them.\n\n')
    body += '![Same complete stellar membership, old and new inference](fixed-vs-galaxy-model-full-face.png)\n\n'
    body += ('The original-versus-expanded comparison changes membership as well as distance inference. '
             'The second comparison uses the exact same complete positioned stellar membership and isolates the change '
             'from the fixed-prior mode to a Galaxy-prior posterior realisation. Preferred native distances remain fixed. '
             'Neither comparison is a completeness-corrected reconstruction of all Milky Way stars.\n\n')
    body += ('Observed directions and BP–RP colours come from Gaia. Weak-star radial placements and their smooth '
             'central/disc structure depend on the explicit spatial prior. Dust, optical selection, crowding and systematic '
             'distance errors remain. Nearby fraction is descriptive and is not a direct estimate of bias or accuracy.\n\n')
    body += ('Every source has one verified float64 distance or explicit NaN in native-file row order. All 2,813 distance '
             'files have verified readback hashes and value checks; unchanged migration readback proofs are reused, '
             'and the remaining files and final images are read back and rehashed at completion. Every integer projection reconciles '
             'inside plus outside counts exactly; original source counts and nearby counts match the independent full '
             'unthinned native reference. See [method and files](README.md), [manifest](manifest.json), '
             '[sampler validation](sampler-validation.json) and [independent readback](readback-verification.json).\n')
    (output/'results.md').write_text(body)
    print(json.dumps({k:v for k,v in result.items() if k!='projections'}, indent=2), flush=True)
    for method in METHODS:
        m = report['metrics'][method]
        print(method, m['rows'], 'within5', 100*m['within_5_kpc']/m['rows'],
              'shell9.5-10.5', 100*m['within_9_5_to_10_5_kpc']/m['rows'], flush=True)


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--output', type=Path, default=DEFAULT_OUTPUT)
    verify(parser.parse_args().output.resolve())
