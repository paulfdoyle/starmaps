#!/usr/bin/env python3
"""Read-only face/edge-on audit of a pinned Gaia rendering generation.

Uses independent Astropy coordinates and existing native GPU captures. Does
not alter a source measurement, importer policy, download queue or app default.
"""
import argparse
import csv
import hashlib
import json
from pathlib import Path

import numpy as np
import pyarrow.ipc as ipc
from astropy import units as u
from astropy.coordinates import SkyCoord
from PIL import Image

ROOT = Path(__file__).resolve().parents[1]
ESA_DISTANCE = ('https://gea.esac.esa.int/archive/documentation/GDR4/'
                'Gaia_archive/chap_datamodel/sec_dm_main_source_catalogue/'
                'ssec_dm_gaia_source.html#distance_gspphot')


def sha256(path):
    with path.open('rb') as stream:
        return hashlib.file_digest(stream, 'sha256').hexdigest()


def geometry(xyz, distance, weights):
    weights = weights / weights.sum()
    mean = np.sum(xyz * weights, axis=1)
    variance = np.sum((xyz - mean[:, None]) ** 2 * weights, axis=1)
    return {
        'centroid_galactocentric_kpc': mean.tolist(),
        'vertical_to_inplane_rms_ratio': float(np.sqrt(variance[2] / variance[:2].mean())),
        'fraction_abs_z_below_1_kpc': float(weights[np.abs(xyz[2]) < 1].sum()),
        'fraction_within_5_kpc_of_sun': float(weights[distance < 5].sum()),
        'fraction_within_2_kpc_of_sun': float(weights[distance < 2].sum()),
        'fraction_within_2_kpc_of_centre_guide': float(weights[np.linalg.norm(xyz, axis=0) < 2].sum()),
        'fraction_sunward_half_x_below_zero': float(weights[xyz[0] < 0].sum()),
        'fraction_heliocentric_distance_over_25_kpc': float(weights[distance > 25].sum()),
    }


def check_capture(folder, name, table, icrs, fingerprint):
    frame = json.loads((folder / f'{name}.json').read_text())
    assert frame['catalogue'] == 'galaxy-preview'
    assert frame['archive']['fingerprint'] == fingerprint
    assert frame['scene_records'] == len(table) == frame['eligible']
    assert not frame['include_nearby_core'] and not frame['density_overlay']['enabled']
    left, top, width, height = frame['plot_rect']
    scale = frame['view_scale_pc']
    target = np.array(frame['orbit_target_icrs_pc'])
    # Independent Astropy reference for the camera's adopted centre guide.
    centre = SkyCoord(l=0*u.deg, b=0*u.deg, distance=8200*u.pc,
                      frame='galactic').icrs.cartesian.xyz.to_value(u.pc)
    np.testing.assert_allclose(target, centre, atol=1e-6)
    camera = np.array(frame['camera_rows'])
    x, y, z = camera @ (icrs - target[:, None])
    depth = 3 * scale + z
    front = depth > max(scale * .0001, 1e-8)
    xy = np.array([left + width/2 + x*min(width, height)*1.32/depth,
                   top + height/2 + y*min(width, height)*1.32/depth])
    rendered = (front & (xy[0] >= left-20) & (xy[0] <= left+width+20)
                & (xy[1] >= top-20) & (xy[1] <= top+height+20))
    assert int(rendered.sum()) == frame['on_screen_glyphs']
    lookup = {str(v): i for i, v in enumerate(table['source_id'].to_numpy())}
    errors = [float(np.max(np.abs(xy[:, lookup[g['id']]] - g['logical_xy'])))
              for g in frame['glyph_checks']]
    assert len(errors) == 64 and max(errors) < .003
    interior = (rendered & (xy[0] > left+6) & (xy[0] < left+width-6)
                & (xy[1] > top+6) & (xy[1] < top+height-6))
    outside = interior & (((xy[0]-left-width/2)/(width/2))**2
                          + ((xy[1]-top-height/2)/(height/2))**2 > 1.05)
    indices = np.flatnonzero(outside)
    witnesses = []
    pixels = np.asarray(Image.open(folder/f'{name}.png').convert('RGB')).astype(np.int16)
    ppp = frame['pixels_per_point']
    for i in indices[np.linspace(0, max(0, len(indices)-1), min(16, len(indices)), dtype=int)]:
        px, py = np.rint(xy[:, i]*ppp).astype(int)
        patch = pixels[py-3:py+4, px-3:px+4]
        assert np.max(np.abs(patch - [6, 10, 14])) > 4
        witnesses.append({'source_id': str(table['source_id'][int(i)].as_py()),
                          'logical_xy': xy[:, i].tolist()})
    return {'native_rows_selected': frame['scene_records'],
            'expected_and_actual_on_screen_glyphs': int(rendered.sum()),
            'max_independent_projection_error_logical_px': max(errors),
            'stars_outside_inscribed_viewport_ellipse': int(outside.sum()),
            'actual_GPU_pixel_witnesses_outside_ellipse': witnesses,
            'adopted_centre_camera_verified': True,
            'scale_pc': scale, 'all_retained_stars_visible': bool(rendered.all())}


def andromeda():
    path = ROOT/'datasets/galaxy_atlas/raw/HECATE_v1.1.csv'
    with path.open() as stream:
        row = next(r for r in csv.DictReader(stream) if r['PGC'] == '2557')
    sky = SkyCoord(ra=float(row['RA'])*u.deg, dec=float(row['DEC'])*u.deg,
                   distance=float(row['D'])*u.Mpc).galactic
    xyz = sky.cartesian.xyz.to_value(u.kpc)
    xyz[0] -= 8.2
    export = json.loads((path.parents[1]/'galaxies.json').read_text())
    in_export = any(int(g['pgc']) == 2557 for g in export['galaxies'])
    progress = json.loads((path.parents[1]/'acquisition-progress.json').read_text())
    rejection = next((r for r in progress.get('rejected', []) if str(r['pgc']) == '2557'), None)
    return {'catalogue': 'HECATE v1.1', 'catalogue_sha256': sha256(path),
            'pgc': 2557, 'name': row['OBJNAME'], 'native_row': row,
            'ra_deg': float(row['RA']), 'dec_deg': float(row['DEC']),
            'distance_kpc': float(row['D'])*1000,
            'interval68_kpc': [float(row['D_LO68'])*1000, float(row['D_HI68'])*1000],
            'galactic_l_b_deg': [float(sky.l.deg), float(sky.b.deg)],
            'galactocentric_xyz_kpc': xyz.tolist(), 'present_in_image_selected_export': in_export,
            'image_rejection': rejection, 'inserted_into_gaia': False}


def plot(xyz, weights, m31, output):
    import matplotlib
    matplotlib.use('Agg')
    import matplotlib.pyplot as plt
    from matplotlib.colors import LogNorm
    fig, axes = plt.subplots(2, 2, figsize=(12, 10), constrained_layout=True)
    edges = np.linspace(-30, 30, 241)
    sums = []
    for row, yaxis in enumerate([1, 2]):
        for col, w in enumerate([np.ones(len(weights)), weights]):
            ax = axes[row, col]
            values, _, _ = np.histogram2d(xyz[0], xyz[yaxis], bins=[edges, edges], weights=w)
            sums.append(float(values.sum()))
            artist = ax.imshow(np.ma.masked_less_equal(values.T, 0), origin='lower',
                               extent=[-30, 30, -30, 30], interpolation='nearest',
                               cmap='magma', norm=LogNorm(vmin=1, vmax=max(2, values.max())))
            ax.scatter([-8.2], [0], marker='*', s=80, color='#45e4e6', edgecolors='black',
                       linewidths=.5, label='Sun')
            ax.scatter([0], [0], marker='+', s=80, color='#3fcfff', label='Centre guide')
            ax.set(xlabel='Galactic x (kpc)', ylabel=f'Galactic {"y" if row == 0 else "z"} (kpc)',
                   title=f'{"Face-on" if row == 0 else "Edge-on"} · '
                         f'{"retained centre-detail points" if col == 0 else "N/k-expanded observed parent"}')
            ax.set_facecolor('#060a0e')
            fig.colorbar(artist, ax=ax, shrink=.8,
                         label='sample records / pixel' if col == 0 else 'estimated parent sources / pixel')
    axes[0, 0].legend(loc='upper left', fontsize=8)
    fig.suptitle(f'{len(weights):,} unchanged native positions · 0.25 kpc pixels · no smoothing')
    fig.supxlabel('Centre-detail sampling changes point density. Weights expand only the observed matched parent; '
                  'coverage and distance-model biases remain.', fontsize=9)
    fig.savefig(output/'face-edge-comparison.png', dpi=160)
    plt.close(fig)
    fig, axes = plt.subplots(1, 2, figsize=(11, 5), constrained_layout=True)
    for ax, axis in zip(axes, [1, 2]):
        # Reference geometry only: the published distance model's bound, not a
        # Galactic halo edge and not a generated stellar population.
        ax.add_patch(plt.Circle((-8.2, 0), 100, fill=False, linestyle='--',
                               color='gray', label='GSP-Phot 100-kpc model limit'))
        ax.scatter([-8.2], [0], marker='*', color='orange', label='Sun')
        ax.scatter([0], [0], marker='+', color='blue', label='Milky Way centre guide')
        p = m31['galactocentric_xyz_kpc']
        ax.scatter([p[0]], [p[axis]], marker='o', facecolor='none', edgecolor='purple',
                   label='M31 · HECATE catalogue position')
        ax.annotate('Andromeda (M31)', (p[0], p[axis]), xytext=(8, 8), textcoords='offset points')
        ax.set(xlim=(-550, 150), ylim=(-450, 750), aspect='equal', xlabel='Galactic x (kpc)',
               ylabel=f'Galactic {"y" if axis == 1 else "z"} (kpc)',
               title='Face-on projection' if axis == 1 else 'Edge-on projection')
        ax.grid(alpha=.2)
    axes[0].legend(loc='lower left', fontsize=7)
    fig.suptitle('Andromeda is outside the present Milky Way model-distance volume')
    fig.supxlabel('HECATE v1.1: D = 772.2 kpc (68% interval 736.6–815.0). Reference markers only; no stars invented.', fontsize=9)
    fig.savefig(output/'andromeda-location.png', dpi=160)
    plt.close(fig)
    return sums


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--snapshot', type=Path, required=True)
    parser.add_argument('--captures', type=Path, required=True)
    parser.add_argument('--output', type=Path, required=True)
    args = parser.parse_args()
    args.output.mkdir(parents=True, exist_ok=True)
    pointer = json.loads((args.snapshot/'latest.json').read_text())
    path = args.snapshot/pointer['snapshot']
    assert sha256(path) == pointer['sha256']
    manifest = json.loads(path.read_text())
    assert sha256(args.snapshot/manifest['arrow']) == manifest['arrow_sha256']
    table = ipc.open_file(args.snapshot/manifest['arrow']).read_all()
    summary = manifest['state']['summary']
    assert len(table) == summary['point_rows']
    assert len(np.unique(table['source_id'].to_numpy())) == len(table)
    for name in ['distance_pc', 'lower_pc', 'upper_pc']:
        assert table.schema.field(name).metadata[b'unit'] == b'pc'
    distance = table['distance_pc'].to_numpy()/1000
    sky = SkyCoord(ra=table['ra_deg'].to_numpy()*u.deg, dec=table['dec_deg'].to_numpy()*u.deg,
                   distance=distance*u.kpc)
    xyz = sky.galactic.cartesian.xyz.to_value(u.kpc)
    xyz[0] -= 8.2
    weights = table['population'].to_numpy()/table['sample_rows'].to_numpy()
    assert weights.sum() == summary['valid_3d_rows']
    captures = {name: check_capture(args.captures, name, table, sky.cartesian.xyz.to_value(u.pc),
                                    summary['fingerprint'])
                for name in ['face-on', 'edge-on', 'wide-face-on']}
    assert captures['wide-face-on']['all_retained_stars_visible']
    m31 = andromeda()
    sums = plot(xyz, weights, m31, args.output)
    native_maps = json.loads((args.captures/'structure-analysis.json').read_text())['structure_analysis']
    assert native_maps['source_key'].startswith(summary['fingerprint'])
    actual_sums = [native_maps[k] for k in ['face_sample_sum', 'face_weighted_sum',
                                           'edge_sample_sum', 'edge_weighted_sum']]
    np.testing.assert_allclose(sums, actual_sums, rtol=1e-12, atol=1e-5)
    report = {'status': 'verified_face_edge_geometry_and_no_circular_viewport_mask',
              'summary': summary,
              'retained_point_geometry': geometry(xyz, distance, np.ones(len(table))),
              'expanded_observed_parent_geometry': geometry(xyz, distance, weights),
              'retained_native_distance_range_kpc': [float(distance.min()), float(distance.max())],
              'captures': captures, 'native_histogram_sums_match_independent_astropy': True,
              'published_distance_model_bound_kpc': 100, 'ESA_distance_field_documentation': ESA_DISTANCE,
              'andromeda': m31,
              'interpretation': ['Raw centre-detail points overrepresent sparse outer volumes; they are not a physical density map.',
                                 'The weighted observed parent is flattened but remains strongly local and incomplete.',
                                 'A curved 100-kpc boundary comes from the native distance model, not circular viewport clipping.',
                                 'Missing angular regions and distance-model effects can create radial wedges; do not identify them as spiral arms.',
                                 'Native intervals do not capture every systematic error. M31 is outside this distance method; no catalogue mixing was performed.']}
    (args.output/'structure-report.json').write_text(json.dumps(report, indent=2)+'\n')
    print(json.dumps({k: report[k] for k in ['status', 'retained_point_geometry',
                                            'expanded_observed_parent_geometry',
                                            'retained_native_distance_range_kpc']}, indent=2))


if __name__ == '__main__':
    main()
