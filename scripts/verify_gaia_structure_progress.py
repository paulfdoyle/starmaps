#!/usr/bin/env python3
"""Read-only independent audit of verified spatial strata while acquisition continues."""
import json
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT/'src'))
import numpy as np
import pyarrow.parquet as pq
from astropy.coordinates import SkyCoord
from astropy import units as u
from starmaps.hipparcos_download import file_sha256
from starmaps.gaia_structure import WORK, sampling_progress


def galactic_direction_error_deg(ra, dec, longitude, latitude):
    icrs = SkyCoord(ra=ra*u.deg,dec=dec*u.deg,frame='icrs')
    native = SkyCoord(l=longitude*u.deg,b=latitude*u.deg,frame='galactic')
    # Longitude is singular at a pole; compare directions on the sphere rather
    # than coordinate components. Keep the existing 1e-5 degree angular bound.
    return icrs.galactic.separation(native).deg


def main():
    state = json.loads((WORK/'state.json').read_text())
    seen = set(); results = []
    for part in state['partitions']:
        for name, info in part['files'].items():
            assert (WORK/name).stat().st_size == info['bytes'] and file_sha256(WORK/name) == info['sha256']
        if not part['sample_rows']:
            results.append({'id':part['id'],'sample_rows':0,'population_rows':0}); continue
        table = pq.read_table(WORK/(part.get('data_prefix',part['id'])+'-measurements.parquet'))
        ap = pq.read_table(WORK/(part.get('data_prefix',part['id'])+'-ap.parquet'))
        assert table.schema.metadata[b'source_table'] == b'gaiadr4.gaia_source'
        assert ap.schema.metadata[b'source_table'] == b'gaiadr4.ap_xp'
        for name, unit in [('ra','deg'),('dec','deg'),('parallax','mas'),('parallax_error','mas'),('distance_gspphot','pc')]:
            assert u.Unit(table.schema.field(name).metadata[b'unit'].decode()).to(u.Unit(unit)) == 1
        columns = {name:table[name].to_numpy() for name in ['ra','dec','l','b','distance_gspphot','parallax']}
        ids = table['source_id'].to_pylist()
        assert len(ids) == part['sample_rows'] and not seen.intersection(ids)
        seen.update(ids)
        by_id = {r['source_id']:r for r in ap.to_pylist()}
        assert set(by_id) == set(ids)
        d = columns['distance_gspphot']
        position = SkyCoord(ra=columns['ra']*u.deg,dec=columns['dec']*u.deg,distance=d*u.pc,frame='icrs')
        np.testing.assert_allclose(np.linalg.norm(position.cartesian.xyz.value,axis=0),d,rtol=3e-15,atol=0)
        longitude_error = (position.galactic.l.deg-columns['l']+180)%360-180
        angular_error = galactic_direction_error_deg(columns['ra'],columns['dec'],columns['l'],columns['b'])
        assert np.max(angular_error) < 1e-5
        valid_intervals = 0
        for source_id, distance in zip(ids,d):
            r = by_id[source_id]
            assert r['distance_gspphot'] == distance
            lo,hi = r['distance_gspphot_lower'],r['distance_gspphot_upper']
            valid_intervals += int(lo is not None and hi is not None and np.isfinite(lo) and np.isfinite(hi) and 0 < lo <= distance <= hi)
        quota = part.get('sample_quota',state.get('legacy_quota_per_stratum',state['quota_per_stratum']))
        assert part['sample_rows'] == min(quota,part['population_rows'])
        assert part['population_weight'] == part['population_rows']/part['sample_rows']
        results.append({'id':part['id'],'sample_rows':len(ids),'population_rows':part['population_rows'],
            'population_weight':part['population_weight'],'native_model_distance_pc':[float(d.min()),float(d.max())],
            'ordered_finite_positive_16_84_intervals':valid_intervals,
            'negative_native_parallaxes_preserved':int(np.count_nonzero(columns['parallax']<0)),
            'max_astropy_galactic_angular_separation_deg':float(np.max(angular_error)),
            'max_astropy_galactic_direction_error_deg':float(max(np.max(abs(longitude_error)),np.max(abs(position.galactic.b.deg-columns['b']))))})
    report = {'status':'verified_completed_strata_only_not_a_complete_galaxy_sample',
              'completed_strata':len(results),'planned_strata':state['strata_count'],
              'completed_rows':len(seen),'sampling_progress':sampling_progress(state),'strata':results,
              'limits':'Native model distances and formal credible intervals are not certified physical positions or precision-core approval.'}
    output = ROOT/'data/processed/gaia_structure_verification'; output.mkdir(parents=True,exist_ok=True)
    (output/'progress.json').write_text(json.dumps(report,indent=2)+'\n')
    print(json.dumps(report,indent=2))


if __name__ == '__main__': main()
