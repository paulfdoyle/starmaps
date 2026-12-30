"""Synthetic fixtures only: exact identity, uncertainty holds and scientific cuts."""
import copy
import tempfile
import hashlib
from pathlib import Path
import unittest
from unittest.mock import patch
from types import SimpleNamespace

import numpy as np
import pyarrow as pa
import pyarrow.parquet as pq
from astropy.coordinates import SkyCoord
from astropy import units as u

from starmaps.gaia_young import exact_left_join, enrichment_query, guard, verify_hot_file, download_hot
from starmaps.gaia_young_sample import select, SELECTION

DATASETS = Path(__file__).resolve().parents[1]/'datasets'


def fixture(changes=None):
    sky = SkyCoord(l=90*u.deg,b=0*u.deg,frame='galactic').icrs
    row = dict(source_id=2**60+1, flags_esphs='0', teff_esphs=20000.,
        teff_esphs_uncertainty=500., logg_esphs=4., ag_esphs=.2,
        ag_esphs_uncertainty=.03, s_ra=sky.ra.deg,s_dec=sky.dec.deg,
        s_ref_epoch=2017.5,s_parallax=1.,s_parallax_error=.1,
        q_tentative_parallax_bias=0.,s_phot_g_mean_mag=10.,
        s_phot_bp_mean_mag=11.,s_phot_rp_mean_mag=11.,
        s_ruwe=1.,s_unreliable_astrometry=False,s_unreliable_g_photometry=False,
        sq_astrometric_gof_al=1.,s_classprob_dsc_combmod_star=.99,
        q_visibility_periods_used=15.,a_distance_gspphot=1000.,
        a_distance_gspphot_lower=950.,a_distance_gspphot_upper=1050.,
        a_teff_gspphot=19000.,a_spectraltype_espels='B',a_flags_espels_spectraltype='1',
        q_ag_gspphot=.25,q_ag_gspphot_lower=.2,q_ag_gspphot_upper=.3,
        q_logpost_spread_gspphot=12.,q_mcmcaccept_gspphot=.3,q_libname_gspphot='OB',
        q_age_gspphot=.05,q_age_gspphot_lower=.04,q_age_gspphot_upper=.07)
    row.update(changes or {})
    schema = pa.schema([pa.field(k, pa.string() if isinstance(v,str) or k in ['flags_esphs','a_spectraltype_espels','a_flags_espels_spectraltype','q_libname_gspphot']
                                else pa.bool_() if k.startswith('s_unreliable') else pa.int64() if k=='source_id' else pa.float64()) for k,v in row.items()])
    return pa.Table.from_pylist([row],schema=schema)


ROTATION = SkyCoord(x=[1,0,0]*u.pc,y=[0,1,0]*u.pc,z=[0,0,1]*u.pc,
                    representation_type='cartesian',frame='icrs').galactic.cartesian.xyz.to_value(u.pc)


class YoungSelectionTests(unittest.TestCase):
    def test_completed_hot_resume_keeps_counters_and_makes_no_network_request(self):
        import json
        with tempfile.TemporaryDirectory(dir=DATASETS) as d:
            root=Path(d);hot=root/'hot';hot.mkdir()
            data=hot/'native.parquet';pq.write_table(pa.table({'source_id':pa.array([2**60+1,2**60+2],type=pa.int64())}),data)
            plan=hot/'plan.json';plan.write_text('{}')
            manifest={'status':'verified','rows':2,'plan_sha256':hashlib.sha256(plan.read_bytes()).hexdigest(),
                      'files':[{'path':str(data),'rows':2,'sha256':hashlib.sha256(data.read_bytes()).hexdigest()}]}
            (hot/'manifest.json').write_text(json.dumps(manifest));(hot/'progress.json').write_text('unchanged')
            with patch('starmaps.gaia_young.HOT_ROWS',2),patch('starmaps.gaia_young.guard'),patch('starmaps.gaia_young.BulkStore',side_effect=AssertionError('Must not create a network client')):
                self.assertEqual(download_hot(root),manifest)
            self.assertEqual((hot/'progress.json').read_text(),'unchanged')

    def test_hot_file_unit_and_duplicate_gates(self):
        from starmaps.gaia_bulk import VOP
        for fault in [None,'unit','duplicate']:
            with self.subTest(fault=fault), tempfile.TemporaryDirectory(dir=DATASETS) as d:
                path=Path(d)/'native.parquet'
                unit='kK' if fault=='unit' else 'K'
                xml=(f'<VOTABLE><RESOURCE><PARAM name="RELEASE" value="Gaia DR4"/><TABLE>'
                     f'<FIELD name="source_id" datatype="long"/>'
                     f'<FIELD name="teff_esphs" datatype="float" unit="{unit}"/>'
                     f'<FIELD name="ag_esphs" datatype="float" unit="mag"/>'
                     f'</TABLE></RESOURCE></VOTABLE>').encode()
                data=pa.table({'source_id':pa.array([2**53+1,2**53+1 if fault=='duplicate' else 2**53+2],type=pa.int64()),
                               'teff_esphs':pa.array([20000.,None],type=pa.float32()),'ag_esphs':pa.array([.2,None],type=pa.float32())})
                pq.write_table(data.replace_schema_metadata({VOP:xml}),path)
                receipt={'sha256':hashlib.sha256(path.read_bytes()).hexdigest(),'entry':{'region':'000'}}
                if fault:
                    with self.assertRaises(AssertionError):verify_hot_file(path,receipt)
                else:
                    proof=verify_hot_file(path,receipt);self.assertEqual(proof['rows'],2)
                    self.assertEqual(proof['id_min'],2**53+1)

    def test_explicit_profiles_and_native_columns_unchanged(self):
        table = fixture(); original=copy.deepcopy(table.to_pydict())
        cuts, profiles, values = select(table,ROTATION)
        self.assertTrue(all(v[0] for v in cuts.values()))
        for name in ['nearby_ob_candidates','younger_hot_candidates','model_age_upper_200myr','parallax_snr10']:
            self.assertTrue(profiles[name][0],name)
        self.assertFalse(profiles['next_best_parameters'][0])
        self.assertEqual(table.to_pydict(),original)
        np.testing.assert_allclose([values['galactic_x_pc'][0],values['galactic_y_pc'][0],values['galactic_z_pc'][0]],[-8200,1000,0],atol=1e-8)

    def test_unknown_distance_stays_in_parent_and_never_gets_xyz(self):
        table=fixture({'a_distance_gspphot':None,'a_distance_gspphot_lower':None,'a_distance_gspphot_upper':None})
        _,profiles,values=select(table,ROTATION)
        self.assertEqual(len(table),1)
        self.assertFalse(profiles['nearby_ob_candidates'][0])
        self.assertTrue(np.isnan(values['galactic_x_pc'][0]))

    def test_unknown_or_bad_native_flags_do_not_become_reliable(self):
        for changes in [{'s_unreliable_astrometry':None}, {'flags_esphs':str(2**35)},
                        {'q_tentative_parallax_bias':None},{'teff_esphs_uncertainty':0.},
                        {'sq_astrometric_gof_al':4.}, {'s_parallax_error':0.}]:
            with self.subTest(changes=changes):
                _,profiles,_=select(fixture(changes),ROTATION)
                self.assertFalse(profiles['nearby_ob_candidates'][0])

    def test_next_best_and_age_subsets_are_explicit(self):
        _,p,_=select(fixture({'flags_esphs':'1'}),ROTATION)
        self.assertFalse(p['nearby_ob_candidates'][0]);self.assertTrue(p['next_best_parameters'][0])
        _,p,_=select(fixture({'q_age_gspphot_upper':.3}),ROTATION)
        self.assertTrue(p['nearby_ob_candidates'][0]);self.assertFalse(p['model_age_upper_200myr'][0])

    def test_disagreeing_or_unordered_distance_is_held(self):
        for changes in [{'a_distance_gspphot_lower':1100.},{'a_distance_gspphot':3000.,'a_distance_gspphot_lower':2950.,'a_distance_gspphot_upper':3050.}]:
            _,p,_=select(fixture(changes),ROTATION);self.assertFalse(p['nearby_ob_candidates'][0])

    def test_exact_join_preserves_large_ids_units_and_unknowns(self):
        parent=pa.table({'source_id':pa.array([2**60+1,2**60+2],type=pa.int64())})
        other=pa.Table.from_arrays([pa.array([2**60+2],type=pa.int64()),pa.array([42.])],
            schema=pa.schema([pa.field('source_id',pa.int64()),pa.field('distance',pa.float64(),metadata={'unit':'pc'})]))
        actual,count=exact_left_join(parent,other,'q_')
        self.assertEqual(count,1);self.assertEqual(actual['q_distance'].to_pylist(),[None,42.])
        self.assertEqual(actual.schema.field('q_distance').metadata[b'unit'],b'pc')
        empty=other.slice(0,0);actual,count=exact_left_join(parent,empty,'q_')
        self.assertEqual(count,0);self.assertEqual(actual['q_distance'].null_count,2)

    def test_query_sky_ranges_use_exact_integers_and_left_joins(self):
        q=enrichment_query(47)
        self.assertIn(str(47*2**57),q);self.assertIn(str(48*2**57),q)
        self.assertEqual(q.count('LEFT OUTER JOIN'),2)
        self.assertNotIn('TOP ',q)

    def test_live_reserve_stops_before_writing(self):
        with tempfile.TemporaryDirectory(dir=DATASETS) as d:
            with patch('starmaps.gaia_young.shutil.disk_usage',return_value=SimpleNamespace(free=24*1024**3)):
                with self.assertRaisesRegex(OSError,'reserve'):guard(Path(d),1)


if __name__ == '__main__':
    unittest.main()
