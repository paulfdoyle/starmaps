#!/usr/bin/env python3
"""Read-only audit of heliocentric sampling, population weights and Galaxy shape."""
import argparse
import json
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT/'src'))
import numpy as np
import pyarrow.parquet as pq
from astropy.coordinates import SkyCoord
from astropy import units as u
from starmaps import gaia_structure as g
from starmaps.hipparcos_download import file_sha256


def weighted_quantiles(values, weights, quantiles=(.16, .5, .84)):
    good = np.isfinite(values) & np.isfinite(weights) & (weights > 0)
    values, weights = values[good], weights[good]
    order = np.argsort(values)
    positions = (np.cumsum(weights[order]) - weights[order]/2)/weights.sum()
    return np.interp(quantiles, positions, values[order]).tolist()


def geometry(xyz, distance, weights):
    norm = weights/weights.sum()
    mean = np.sum(xyz*norm, axis=1)
    variance = np.sum((xyz-mean[:, None])**2*norm, axis=1)
    plane = np.abs(xyz[2]) < 1
    radius = np.hypot(xyz[0], xyz[1])
    disc = (radius < 20) & (np.abs(xyz[2]) < 3)
    return {'centroid_kpc': mean.tolist(),
        'vertical_to_inplane_rms_ratio': float(np.sqrt(variance[2]/np.mean(variance[:2]))),
        'fraction_abs_z_below_1_kpc': float(norm[plane].sum()),
        'fraction_disc_R_below_20_abs_z_below_3': float(norm[disc].sum()),
        'fraction_heliocentric_distance_over_25_kpc': float(norm[distance > 25].sum()),
        'distance_kpc_quantiles_16_50_84': weighted_quantiles(distance, weights),
        'abs_z_kpc_quantiles_16_50_84': weighted_quantiles(np.abs(xyz[2]), weights)}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--work', type=Path, default=g.WORK)
    parser.add_argument('--output', type=Path, required=True)
    args = parser.parse_args()
    args.output.mkdir(parents=True, exist_ok=True)
    raw = (args.work/'state.json').read_bytes()
    state = json.loads(raw)
    pieces, intervals, strata = [], [], []
    for p in state['partitions']:
        if not p['sample_rows']: continue
        table = pq.read_table(args.work/(g.data_prefix(p)+'-measurements.parquet'),
            columns=['source_id', 'ra', 'dec', 'l', 'b', 'distance_gspphot'])
        assert table.num_rows == p['sample_rows']
        for field in ['ra', 'dec', 'l', 'b']:
            assert table.schema.field(field).metadata[b'unit'] == b'deg'
        assert table.schema.field('distance_gspphot').metadata[b'unit'] == b'pc'
        ids = table['source_id'].to_numpy()
        values = np.array([table[c].to_numpy() for c in ['ra', 'dec', 'l', 'b', 'distance_gspphot']])
        pieces.append(np.vstack([values, np.full(len(ids), p['population_rows']/len(ids))]))
        ap = pq.read_table(args.work/(g.data_prefix(p)+'-ap.parquet'))
        for field in ['distance_gspphot', 'distance_gspphot_lower', 'distance_gspphot_upper']:
            assert ap.schema.field(field).metadata[b'unit'] == b'pc'
        ai = ap['source_id'].to_numpy(); order = np.argsort(ai)
        idx = order[np.searchsorted(ai[order], ids)]
        assert np.array_equal(ai[idx], ids)
        lo = ap['distance_gspphot_lower'].to_numpy()[idx]
        hi = ap['distance_gspphot_upper'].to_numpy()[idx]
        med = ap['distance_gspphot'].to_numpy()[idx]
        np.testing.assert_array_equal(med, values[4])
        valid = np.isfinite(lo) & np.isfinite(hi) & (lo > 0) & (lo <= med) & (med <= hi)
        intervals.append(np.where(valid, (hi-lo)/(2*med), np.nan))
        strata.append({'id':p['id'], 'cell':p['cell'], 'lo_pc':p['distance_lo_pc'],
            'hi_pc':p['distance_hi_pc'], 'sample_rows':len(ids), 'population_rows':p['population_rows']})
    data = np.concatenate(pieces, axis=1)
    ra, dec, lon, lat, pc, weights = data
    distance = pc/1000
    independent = SkyCoord(ra=ra*u.deg, dec=dec*u.deg, frame='icrs').galactic
    chosen = np.linspace(0, len(ra)-1, 128, dtype=int)
    native = SkyCoord(l=lon[chosen]*u.deg, b=lat[chosen]*u.deg, frame='galactic')
    # Longitude alone is ill-conditioned near the Galactic poles. Compare
    # angular separations; 0.1 arcsec is <0.05 pc at 100 kpc, far below a pixel
    # in this 0.25-kpc diagnostic. Preserve the native l/b; use the independently
    # transformed ICRS positions, as in the viewer, for the spatial audit.
    separations = independent[chosen].separation(native).arcsec
    assert separations.max() < .1, separations.max()
    l, b = np.deg2rad(independent.l.deg), np.deg2rad(independent.b.deg)
    xyz = np.array([distance*np.cos(b)*np.cos(l)-8.2,
                    distance*np.cos(b)*np.sin(l), distance*np.sin(b)])
    assert np.isclose(weights.sum(), sum(p['population_rows'] for p in strata))
    relative = np.concatenate(intervals)
    shells = []
    for lo, hi in zip(g.SHELLS_PC[:-1], g.SHELLS_PC[1:]):
        cut = (pc >= lo) & (pc < hi)
        volume = 4*np.pi/3*((hi/1000)**3-(lo/1000)**3)
        shells.append({'lo_pc':lo, 'hi_pc':hi, 'sample_rows':int(cut.sum()),
            'expanded_survey_rows':float(weights[cut].sum()),
            'unweighted_points_per_kpc3':float(cut.sum()/volume)})
    radius = np.hypot(xyz[0], xyz[1]); phi = np.arctan2(xyz[1], xyz[0])
    r_edges = np.array([0,2,4,6,8,10,12,16,20,25,30,50,110.])
    phi_edges = np.linspace(-np.pi, np.pi, 13)
    z_edges = np.array([-110,-25,-10,-3,-1,-.3,0,.3,1,3,10,25,110.])
    points = np.column_stack([radius, phi, xyz[2]])
    counts, _ = np.histogramdd(points, bins=[r_edges, phi_edges, z_edges])
    expanded, _ = np.histogramdd(points, bins=[r_edges, phi_edges, z_edges], weights=weights)
    cells = [{'r_bin':int(i), 'azimuth_bin':int(j), 'height_bin':int(k),
              'retained_stars':int(counts[i,j,k]), 'estimated_survey_population':float(expanded[i,j,k])}
             for i, j, k in np.ndindex(counts.shape)]
    report = {'status':'diagnosed_observer_centred_sampling_not_true_galaxy_density',
        'snapshot_rows':len(distance), 'snapshot_pairs':len(state['partitions']),
        'native_population_expansion':float(weights.sum()),
        'coordinate_reference':'Sun at (-8.2,0,0) kpc; Galactic-centre guide at (0,0,0)',
        'max_native_galactic_vs_icrs_separation_arcsec':float(separations.max()),
        'diagnostic_coordinates':'Independently transformed ICRS; native l/b retained unchanged',
        'equal_quota_point_geometry':geometry(xyz, distance, np.ones(len(distance))),
        'population_expanded_survey_geometry':geometry(xyz, distance, weights),
        'formal_relative_half_interval_quantiles_16_50_84':weighted_quantiles(relative, np.ones(len(relative))),
        'sun_distance_shells':shells,
        'inner_to_outer_unweighted_volume_density_ratio':shells[0]['unweighted_points_per_kpc3']/shells[-1]['unweighted_points_per_kpc3'],
        'galactocentric_coverage':{'r_edges_kpc':r_edges.tolist(), 'azimuth_edges_rad':phi_edges.tolist(),
            'height_edges_kpc':z_edges.tolist(), 'cells_with_retained_stars':int((counts>0).sum()),
            'planned_cells':counts.size, 'cells':cells,
            'meaning':'Zero means no retained evidence, not an empty physical Galactic volume. These are sample counts, not a completeness proof.'},
        'interpretation':['Equal quotas per heliocentric angle/distance stratum create a strong artificial observer-centred point-density peak.',
            'N/k restores estimated counts of the selected Gaia/GSP-Phot parent only. It does not repair observation, extinction, missing-AP selection or distance-model errors.',
            'Changing the coordinate origin, increasing zoom or translating stars cannot repair the sampling distribution.',
            'Use Galactocentric coverage diagnostics and population-proportional star selection as separate objectives; equal quotas in any coordinate grid are not a population-density map.'],
        'native_files_modified':False,
        'sources':{'gspphot':'https://gea.esac.esa.int/archive/documentation/GDR4/Data_analysis/chap_cu8par/sec_cu8par_apsis/ssec_cu8par_apsis_gspphot.html',
            'selection':'https://gea.esac.esa.int/archive/documentation/GDR4/Data_analysis/chap_cu8par/sec_cu8par_intro/ssec_cu8par_intro_completeness.html'}}
    (args.output/'structure-report.json').write_text(json.dumps(report, indent=2)+'\n')
    (args.output/'structure-state.json').write_bytes(raw)
    plot(xyz, weights, args.output, len(distance))
    print(json.dumps({k:v for k,v in report.items() if k not in ['galactocentric_coverage']}, indent=2))


def plot(xyz, weights, output, rows):
    import matplotlib
    matplotlib.use('Agg')
    import matplotlib.pyplot as plt
    from matplotlib.colors import LogNorm
    fig, axes = plt.subplots(2, 2, figsize=(12, 9.5), constrained_layout=True)
    edges = np.linspace(-30, 30, 241)
    for row, yaxis in enumerate([1, 2]):
        for col, values in enumerate([np.ones(len(weights)), weights]):
            ax = axes[row,col]
            image, _, _ = np.histogram2d(xyz[0], xyz[yaxis], bins=[edges, edges], weights=values)
            artist = ax.imshow(np.ma.masked_less_equal(image.T,0), origin='lower', extent=[-30,30,-30,30],
                interpolation='nearest', cmap='magma', norm=LogNorm(vmin=1,vmax=max(2,image.max())))
            ax.scatter([-8.2],[0], marker='*', s=65, color='#45e4e6', edgecolors='black', linewidths=.5, label='Sun')
            ax.scatter([0],[0], marker='+', s=65, color='#3fcfff', label='Galactic-centre guide')
            ax.set_facecolor('#080b11'); ax.set_aspect('equal')
            ax.set_xlabel('Galactic x (kpc)'); ax.set_ylabel('Galactic '+('y' if yaxis==1 else 'z')+' (kpc)')
            ax.set_title(('Face-on' if row==0 else 'Edge-on')+' · '+('equal-quota sample' if col==0 else 'N/k-expanded survey counts'))
            fig.colorbar(artist, ax=ax, shrink=.8, label='sample records / pixel' if col==0 else 'estimated survey sources / pixel')
    axes[0,0].legend(loc='upper left', fontsize=8)
    fig.suptitle(f'{rows:,} unchanged native positions · 0.25 kpc pixels · no smoothing', fontsize=14)
    fig.supxlabel('Diagnostic only. Weights expand the selected survey; extinction, missing data and model-distance bias remain.', fontsize=9)
    fig.savefig(output/'sampling-geometry.png', dpi=160); plt.close(fig)


if __name__ == '__main__': main()
