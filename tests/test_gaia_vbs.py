"""Bounded full-product membership, metadata fidelity and explicit sky-only fallback."""
import copy
import json
from pathlib import Path
import tempfile
import unittest

import numpy as np
from astropy import units as u
from astropy.table import Table, MaskedColumn
from starmaps.catalog_download import assert_table_roundtrip
from starmaps.gaia_vbs import ALIAS, lookup_rows, runtime_rows, validate_completeness, validate_native, verify_snapshot


def fixture():
    ids=[3322962514118973952,6053808308391809920,6053808308391810048]
    table=Table({'source_id':np.array(ids,dtype=np.int64),'ra':[88.79,186.65,186.65],
                 'dec':[7.4,-63.1,-63.1],'ref_epoch':[2017.5]*3,
                 'matched_source_id':np.array([0,9007199254740993,0],dtype=np.int64),
                 'astrometric_params':np.array([3,95,95],dtype=np.int16)})
    table['parallax']=MaskedColumn([0.,12.,12.],mask=[True,False,False],unit=u.mas)
    for name in ['pmra','pmdec']:table[name]=MaskedColumn([0.,1.,1.],mask=[True,False,False],unit=u.mas/u.yr)
    for name in ['ra','dec']:table[name].unit=u.deg
    table['parallax_error']=MaskedColumn([0.,.1,.1],mask=[True,False,False],unit=u.mas)
    table['ref_epoch'].unit=u.yr
    table['ra'].meta={'ucd':'pos.eq.ra','votable_field':{'unit':'deg','description':'Native angle'}}
    lookup={str(value):{'hip_id':hip,'name':name} for value,hip,name in zip(ids,['27989','60718','60718b'],['Betelgeuse','Acrux A','Acrux B'])}
    hip={value:{'Vmag':mag,'CombMag':None,'VarFlag':2,'SpType':spec,'B-V':colour}
         for value,mag,spec,colour in [(27989,.45,'M2Ib',1.5),(60718,.76,'B0.5IV',-.2)]}
    return table,lookup,hip


class GaiaVBSTests(unittest.TestCase):
    def test_full_product_requires_both_counts_and_all_native_fields(self):
        table = Table({f'field_{i}': np.arange(49) for i in range(62)})
        count = Table({'n': [49]})
        lookup = {str(i): {} for i in range(49)}
        validate_completeness(table, table[:0], lookup, count, count)
        for before, after in [(Table({'n': [48]}), count), (count, Table({'n': [50]}))]:
            with self.assertRaisesRegex(ValueError, '49 rows'):
                validate_completeness(table, table[:0], lookup, before, after)
        with self.assertRaisesRegex(ValueError, '49 rows'):
            validate_completeness(table[:-1], table[:0], lookup, count, count)
        with self.assertRaisesRegex(ValueError, '62 fields'):
            validate_completeness(table[table.colnames[:-1]], table[:0], lookup, count, count)

    def test_complete_native_membership_retains_exact_large_ids_and_masks(self):
        table,lookup,hip=fixture()
        names=validate_native(table,table[:0],lookup)
        rows=runtime_rows(table,names,lookup,hip)
        self.assertEqual(len(rows),3)
        self.assertEqual(rows[1]['matched_source_id'],'9007199254740993')
        self.assertIsNone(rows[0]['native_parallax_mas'])
        self.assertEqual(rows[1]['native_parallax_mas'],12.)
        self.assertTrue(all(r['approved_distance_pc'] is None for r in rows))
        self.assertEqual(rows[2]['alias_of'],ALIAS[rows[2]['source_id']])

    def test_truncation_duplicate_or_missing_independent_id_is_rejected(self):
        table,lookup,_=fixture()
        with self.assertRaisesRegex(ValueError,'membership'):
            validate_native(table[:-1],table[:0],lookup)
        broken=table.copy();broken['source_id'][1]=broken['source_id'][0]
        with self.assertRaisesRegex(ValueError,'Duplicate'):
            validate_native(broken,table[:0],lookup)
        changed=dict(lookup);changed['1']=changed.pop(next(iter(changed)))
        with self.assertRaisesRegex(ValueError,'membership'):
            validate_native(table,table[:0],changed)

    def test_unit_scale_epoch_and_direction_are_checked(self):
        table,lookup,_=fixture()
        wrong=table.copy();wrong['ra'].unit=u.arcsec
        with self.assertRaisesRegex(ValueError,'unit'):
            validate_native(wrong,table[:0],lookup)
        with self.assertRaisesRegex(ValueError,'unit'):
            validate_native(wrong,wrong[:0],lookup)
        wrong=table.copy();wrong['ref_epoch'][0]=2000
        with self.assertRaisesRegex(ValueError,'epoch'):
            validate_native(wrong,table[:0],lookup)
        wrong=table.copy();wrong['ra'][0]=360
        with self.assertRaisesRegex(ValueError,'direction'):
            validate_native(wrong,table[:0],lookup)

    def test_fallback_is_unchanged_hipparcos_v_not_estimated_gaia_g(self):
        table,lookup,hip=fixture();rows=runtime_rows(table,{n.lower():n for n in table.colnames},lookup,hip)
        p=rows[0]['photometry']
        self.assertEqual(p['value'],.45)
        self.assertEqual((p['band'],p['unit'],p['source'],p['field'],p['role']),
                         ('JohnsonV','mag','Hipparcos ESA1997','Vmag','fallback'))
        self.assertIsNone(p['observation_epoch'])
        self.assertIsNone(rows[2]['photometry'])
        changed=copy.deepcopy(lookup);changed[str(table['source_id'][0])]['hip_id']='123'
        with self.assertRaisesRegex(ValueError,'identity'):
            runtime_rows(table,{n.lower():n for n in table.colnames},changed,hip)

    def test_native_units_metadata_types_and_mask_round_trip(self):
        table,_,_=fixture()
        with tempfile.TemporaryDirectory() as d:
            path=Path(d)/'native.ecsv.gz';table.write(path,format='ascii.ecsv')
            assert_table_roundtrip(table,Table.read(path,format='ascii.ecsv'))

    def test_lookup_preserves_documented_alias_and_large_integer(self):
        html='<table><tr><td>alpha Cru B</td><td>60718b</td><td>Acrux B</td><td>-</td><td>1.69</td><td>6053808308391810048</td><td>-</td></tr></table>'
        rows=lookup_rows(html)
        self.assertEqual(rows['6053808308391810048']['hip_id'],'60718b')
        self.assertEqual(rows['6053808308391810048']['estimated_g_from_hipparcos'],1.69)
        with self.assertRaisesRegex(ValueError,'Duplicate'):
            lookup_rows(html+html)

    def test_publication_manifest_must_be_verified_version(self):
        with tempfile.TemporaryDirectory() as d:
            p=Path(d);(p/'manifest.json').write_text(json.dumps({'format':'starmaps.gaia-vbs-snapshot',
                'version':1,'status':'verified_sky_supplement'}))
            with self.assertRaisesRegex(ValueError,'version'):
                verify_snapshot(p)
