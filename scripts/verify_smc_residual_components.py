#!/usr/bin/env python3
"""Read back all SMC diagnostic rows and independently histogram every point."""
import csv
import json
from collections import Counter
from pathlib import Path

import numpy as np
import pyarrow.parquet as pq
from PIL import Image

from gaia_diagnostic_io import digest, now, save
from build_kinematic_memberships import array_dict
from starmaps.kinematic_membership import measurements
from starmaps.star_colours import BP_RP_BOUNDARIES
from render_full_gaia_galaxy_prior import ROTATION


ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT/'datasets/gaia-light-diagnostics/smc-residual-components'


def main():
    manifest = json.loads((OUT/'manifest.json').read_text())
    maps = np.load(OUT/'point-colour-counts.npy', mmap_mode='r')
    assert digest(OUT/'point-colour-counts.npy') == manifest['point_buffer_sha256']
    counts = np.load(OUT/'counts.npz')
    rebuilt = np.zeros_like(maps)
    totals = np.zeros((2, 3), dtype=np.int64)
    radial = np.zeros((2, 3, 70), dtype=np.int64)
    identifiers = []
    extra = Counter()
    examples = []
    for entry in manifest['files']:
        path = OUT/entry['file']
        assert digest(path) == entry['sha256']
        table = pq.read_table(path)
        assert len(table) == entry['rows']
        assert str(table.schema.field('source_id').type) == 'int64'
        a = array_dict(table)
        identifiers.append(a['source_id'])
        assert (np.diff(a['source_id']) > 0).all()
        _, _, valid = measurements(a)
        np.testing.assert_array_equal(valid, a['valid_joint_astrometry'])
        field = (a['raw_smc_probability'] <= .05)&(a['raw_smc_log_bayes_factor'] <= -np.log(10))
        expected = np.where(~valid, 2, np.where(field | a['foreground_parallax_evidence']
                            | a['foreground_cluster_evidence'] | a['explicit_nonstellar'], 0, 1))
        np.testing.assert_array_equal(expected, a['diagnostic_group'])
        np.testing.assert_array_equal(field, a['raw_field_evidence'])
        assert ((a['current_distance_kpc'] >= 2)&(a['current_distance_kpc'] < 50.24)).all()
        assert (a['published_group_id'] == 0).all()
        assert not (a['stored_decision'] == 1).any()
        stars = np.isfinite(a['classprob_dsc_combmod_star'])&(a['classprob_dsc_combmod_star'] >= .9)
        colour = a['phot_bp_mean_mag']-a['phot_rp_mean_mag']
        colour_bin = np.digitize(colour, BP_RP_BOUNDARIES).astype(np.int64)
        colour_bin[~np.isfinite(colour)|(colour < -1)|(colour > 5)] = 2
        ra, dec = np.deg2rad(a['ra']), np.deg2rad(a['dec'])
        unit = np.column_stack((np.cos(dec)*np.cos(ra), np.cos(dec)*np.sin(ra), np.sin(dec)))
        galactic = (ROTATION@unit.T).T*a['current_distance_kpc'][:, None]
        galactic[:, 0] -= 8.2
        for pop, selection in enumerate([np.ones(len(table), dtype=bool), stars]):
            totals[pop] += np.bincount(expected[selection], minlength=3)
            for group in range(3):
                choose = selection&(expected == group)
                radial[pop, group] += np.histogram(a['current_distance_kpc'][choose], np.arange(71))[0]
                for view in range(2):
                    x, y = galactic[:, 0], galactic[:, view+1]
                    inside = choose&(x >= -15)&(x < 25)&(y >= -55)&(y < 5)
                    ix = np.floor((x[inside]+15)*768/40).astype(np.int64)
                    iy = np.floor((y[inside]+55)*1024/60).astype(np.int64)
                    np.add.at(rebuilt[pop, group+1, view], (colour_bin[inside], iy, ix), 1)
        ambiguous = expected == 1
        for threshold, label in [(.99, '99'), (.999, '999')]:
            high = ambiguous&(a['raw_smc_probability'] >= threshold)
            extra[f'ambiguous_raw_probability_ge_{label}'] += int(high.sum())
            extra[f'ambiguous_raw_probability_ge_{label}_finite_published_smc_score'] += int((high&np.isfinite(a['published_smc_score'])).sum())
            extra[f'ambiguous_raw_probability_ge_{label}_best_host_not_smc'] += int((high&(a['stored_best_host_id'] != 2)).sum())
        extra['field_explicit_nonstellar'] += int(((expected == 0)&a['explicit_nonstellar']).sum())
        for group in range(3):
            for i in np.flatnonzero(expected == group)[:3]:
                examples.append([str(int(a['source_id'][i])), group, float(a['current_distance_kpc'][i]),
                                 float(a['ruwe'][i]), float(a['raw_smc_probability'][i]),
                                 float(a['raw_smc_log_bayes_factor'][i])])
        print('Verified source rows', sum(len(x) for x in identifiers), flush=True)
    rebuilt[:, 0] = rebuilt[:, 1:].sum(axis=1, dtype=np.uint32)
    np.testing.assert_array_equal(maps, rebuilt)
    np.testing.assert_array_equal(counts['category_counts'], totals)
    np.testing.assert_array_equal(counts['radial'], radial)
    in_frame = rebuilt.sum(axis=(3, 4, 5), dtype=np.int64)
    np.testing.assert_array_equal(counts['frames'][:, :, :, 0], in_frame)
    panel_totals = np.column_stack((totals.sum(axis=1), totals))
    np.testing.assert_array_equal(counts['frames'].sum(axis=-1), np.repeat(panel_totals[:, :, None], 2, axis=2))
    ids = np.concatenate(identifiers)
    assert len(np.unique(ids)) == len(ids) == manifest['totals']['remaining_model_distance_beam']
    images = json.loads((OUT/'images.json').read_text())['images_sha256']
    for name, checksum in images.items():
        assert digest(OUT/name) == checksum
        with Image.open(OUT/name) as image:
            image.verify()
    with (OUT/'example-source-ids.csv').open('w', newline='') as stream:
        writer = csv.writer(stream)
        writer.writerow(['source_id', 'diagnostic_group', 'current_distance_kpc', 'ruwe', 'raw_smc_probability', 'raw_smc_log_bayes_factor'])
        writer.writerows(examples)
    proof = {'status': 'passed', 'completed_utc': now(), 'source_rows': len(ids),
             'source_files': len(identifiers), 'all_ids_exact_int64_and_unique': True,
             'classification_and_quality_readback': True, 'every_colour_pixel_matches_independent_numpy_histogram': True,
             'category_frame_and_radial_counts_match': True, 'images_hash_checked_and_decoded': len(images),
             'additional_counts': dict(extra), 'manifest_sha256': digest(OUT/'manifest.json'),
             'verifier_sha256': digest(__file__)}
    save(OUT/'readback-verification.json', proof)
    print(json.dumps(proof, indent=2), flush=True)


if __name__ == '__main__':
    main()
