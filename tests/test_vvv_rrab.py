"""Meaningful unit, fixed-frame, missing-distance and export identity checks."""
import json
from pathlib import Path
import sys
import unittest

import numpy as np
import pyarrow as pa
import pyarrow.parquet as pq
from astropy.coordinates import SkyCoord
from astropy.table import Table,MaskedColumn
from astropy import units as u

ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT/'scripts'))
from download_vvv_rrab import verify_main,native_arrow
from starmaps.starhorse_download import read_asu,native_equal,CATALOGUE,IVOID


class VvvRrabTests(unittest.TestCase):
    def main(self):
        table=Table()
        table['ID']=['actual-A','actual-B','sky-only']
        table['GLON']=[0.,90.,180.]*u.deg;table['GLAT']=[0.,0.,0.]*u.deg
        eq=SkyCoord(l=table['GLON'],b=table['GLAT'],frame='galactic').icrs
        table['RAJ2000']=eq.ra;table['DEJ2000']=eq.dec
        for name,values in [('Dist',[1.,2.,0.]),('e_Dist',[.1,0.,0.]),
                            ('X',[1.,0.,0.]),('Y',[0.,2.,0.]),('Z',[0.,0.,0.])]:
            table[name]=MaskedColumn(np.array(values,dtype=np.float32),mask=[False,False,True],unit='kpc')
        table['Flag']=['VVV','VVV','OGLE']
        return table

    def test_native_sun_frame_axes_and_held_unknown_distance(self):
        table=self.main();report=verify_main(table,expected_origins={'VVV':2,'OGLE':1})
        self.assertEqual(report['position_rows'],2);self.assertEqual(report['held_position_rows'],1)
        self.assertEqual(report['reported_positive_error_rows'],1)
        self.assertEqual(table['X'][0],1.)
        self.assertTrue(np.ma.is_masked(table['Dist'][2]))
        table['X'][0]=-1.
        with self.assertRaisesRegex(ValueError,'XYZ'):verify_main(table,expected_origins={'VVV':2,'OGLE':1})

    def test_pc_cannot_be_accepted_as_kpc_and_origin_counts_cannot_change(self):
        table=self.main();table['Dist'].unit='pc'
        with self.assertRaisesRegex(ValueError,'units'):verify_main(table,expected_origins={'VVV':2,'OGLE':1})
        table=self.main()
        with self.assertRaisesRegex(ValueError,'completeness'):verify_main(table,expected_origins={'VVV':3})

    def test_native_widths_masks_reported_error_and_unit_metadata_survive(self):
        table=self.main();fields=[{'name':name,'unit':str(table[name].unit) if table[name].unit else None}
                                 for name in table.colnames]
        arrow=native_arrow(table,{'catalogue':'fixture','schema':fields},{'fixture':True})
        self.assertEqual(arrow['Dist'].type,pa.float32())
        self.assertEqual(arrow['Dist'].to_pylist(),[1.,2.,None])
        self.assertEqual(arrow['e_Dist'][1].as_py(),0.)
        self.assertEqual(json.loads(arrow.schema.field('Dist').metadata[b'native_unit_json']),'kpc')
        output=pa.BufferOutputStream();pq.write_table(arrow,output)
        self.assertTrue(native_equal(arrow,pq.read_table(pa.BufferReader(output.getvalue()))))

    def test_explicit_export_identity_and_incomplete_schema_probe_cannot_publish(self):
        probe=ROOT/'datasets/vvv-rrab/raw/table3-schema-probe.vot'
        with self.assertRaisesRegex(ValueError,'overflow'):
            read_asu(probe,catalogue='J/A+A/689/A240/table3',ivoid='ivo://cds.vizier/j/a+a/689/a240')
        with self.assertRaisesRegex(ValueError,'identity'):
            read_asu(probe,catalogue=CATALOGUE,ivoid=IVOID)


if __name__=='__main__':unittest.main()
