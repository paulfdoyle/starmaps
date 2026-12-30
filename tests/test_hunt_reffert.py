"""Exact binary fidelity and separate star, cluster and membership identities."""
from pathlib import Path
import sys
from types import SimpleNamespace
import unittest

import duckdb
import numpy as np
from astropy.table import Table,MaskedColumn
from astropy import units as u

ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT/'scripts'))
from download_hunt_reffert import compare_serializers,validate_member_records,canonical_fits_table,verify_directions,verify_relationships
from astropy.io.votable import parse


class HuntReffertTests(unittest.TestCase):
    def members(self):
        t=Table()
        t['recno']=np.array([3,1,2],dtype=np.int32)
        t['Seq']=np.array([902,900,901],dtype=np.int32)
        t['GaiaDR3']=np.array([2**60+17,2**60+31,2**60+17],dtype=np.int64)
        t['ID']=np.array([0,2,2],dtype=np.int16)
        t['Prob']=MaskedColumn([.8,.9,0.],mask=[False,False,True])
        return t

    def test_exact_native_ids_repeated_memberships_and_unknown_probability(self):
        table=self.members();validate_member_records(table,1,3)
        self.assertEqual(int(table['GaiaDR3'][0]),2**60+17)
        self.assertEqual(len(set(table['GaiaDR3'])),2)
        self.assertEqual(len(table),3)
        self.assertNotIn('distance',table.colnames)
        self.assertEqual(int(table['ID'][0]),0)
        self.assertTrue(np.ma.is_masked(table['Prob'][2]))

    def test_transport_locators_and_physical_star_ids_are_not_interchangeable(self):
        t=self.members();t['recno'][0]=2
        with self.assertRaisesRegex(ValueError,'record locators'):validate_member_records(t,1,3)
        t=self.members();t['GaiaDR3']=np.asarray(t['GaiaDR3'],dtype=float)
        with self.assertRaisesRegex(ValueError,'int64'):validate_member_records(t,1,3)
        t=self.members();t['Prob'][0]=1.01
        with self.assertRaisesRegex(ValueError,'probability'):validate_member_records(t,1,3)

    def test_binary_values_and_null_masks_must_match_exactly(self):
        a=Table();a['GaiaDR3']=np.array([2**60+17],dtype=np.int64)
        a['Plx']=MaskedColumn([.123456789012345],mask=[False],unit=u.mas)
        a['Name']=['source-name   ']
        b=a.copy();b['Name']=['source-name']
        fields=[SimpleNamespace(name=name) for name in a.colnames]
        compare_serializers(a,b,fields)
        self.assertEqual(a['Name'][0],'source-name   ')
        b['Plx'][0]+=.000000001
        with self.assertRaisesRegex(ValueError,'Exact binary'):compare_serializers(a,b,fields)
        b=a.copy();b['Plx'].mask[0]=True
        with self.assertRaisesRegex(ValueError,'null mismatch'):compare_serializers(a,b,fields)
        b=a.copy();b['Plx'].unit='arcsec'
        with self.assertRaisesRegex(ValueError,'unit mismatch'):compare_serializers(a,b,fields)

    def test_real_bounded_binary2_fits_fidelity_all_columns(self):
        raw=ROOT/'datasets/hunt-reffert2024/raw'
        native=parse(raw/'members-binary2-benchmark.vot').get_first_table()
        a=native.to_table(use_names_over_ids=True);b=canonical_fits_table(raw/'members-typed-benchmark.fits')
        a.sort('Seq');b.sort('Seq')
        report=compare_serializers(a,b,native.fields)
        self.assertEqual(len(a),10000)
        self.assertEqual(len(report),64)
        self.assertTrue(all(v['binary_values_exact'] for v in report.values()))

    def test_native_cluster_latitude_precision_does_not_hide_longitude_errors(self):
        from astropy.coordinates import SkyCoord
        direction=SkyCoord(l=[39.9315049]*u.deg,b=[12.7149999]*u.deg,frame='galactic').icrs
        t=Table();t['RA_ICRS']=direction.ra.deg;t['DE_ICRS']=direction.dec.deg
        t['GLON']=[39.9315049];t['GLAT']=np.array([12.72],dtype=np.float32)
        schema=[{'name':'GLON','precision':'8'},{'name':'GLAT','precision':'E3'}]
        report=verify_directions(t,schema)
        self.assertGreater(report['max_latitude_axis_error_arcsec'],18.)
        t['GLON'][0]+=.01
        with self.assertRaisesRegex(ValueError,'coordinate axes'):verify_directions(t,schema)
        t['GLON'][0]-=.01;t['GLAT'][0]+=.1
        with self.assertRaisesRegex(ValueError,'coordinate axes'):verify_directions(t,schema)

    def test_unresolved_literature_references_are_preserved_but_never_joined(self):
        with duckdb.connect() as db:
            db.execute("CREATE TABLE native_clusters AS SELECT 0 ID,'cluster' Name")
            db.execute("CREATE TABLE native_members AS SELECT 0 ID,'cluster' Name")
            db.execute('CREATE TABLE native_crossma AS SELECT * FROM (VALUES (1,0),(2,7777),(3,NULL)) t(recno,ID)')
            with self.assertRaisesRegex(ValueError,'Unreviewed'):
                verify_relationships(db)
            with self.assertRaisesRegex(ValueError,'Unreviewed'):
                verify_relationships(db,{'unresolved_crossmatch_references':[{'recno':2,'ID':7776}]})
            report=verify_relationships(db,{'unresolved_crossmatch_references':[{'recno':2,'ID':7777}]})
            self.assertFalse(report['all_crossmatch_parent_references_resolve'])
            self.assertEqual(report['unresolved_native_crossmatch_rows'],1)
            self.assertEqual(db.execute('SELECT ID,resolved_native_cluster_id,relationship_status FROM crossmatch_relationships ORDER BY recno').fetchall(),
                [(0,0,'resolved_native_cluster'),(7777,None,'unresolved_native_reference'),(None,None,'native_no_match')])
            db.execute('DROP VIEW crossmatch_relationships')
            db.execute("INSERT INTO native_members VALUES (7777,'missing')")
            with self.assertRaisesRegex(ValueError,'member relationship'):
                verify_relationships(db,{'unresolved_crossmatch_references':[{'recno':2,'ID':7777}]})


if __name__=='__main__':unittest.main()
