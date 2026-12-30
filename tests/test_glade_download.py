"""Complete catalogue intervals and catalogue identities, not invented galaxies."""
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch

import numpy as np
import pyarrow as pa
import pyarrow.parquet as pq
from astropy.table import Table
from astropy.io.votable import parse

ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT/'scripts'))
import download_glade as worker
from starmaps.starhorse_download import read_asu


class GladeTests(unittest.TestCase):
    def test_bulk_transport_respects_existing_client_limits(self):
        worker.TapClient(worker.BASE,timeout=worker.REQUEST_TIMEOUT,retries=1)

    def test_complete_native_interval_and_exact_ids_required(self):
        job={'rows':2,'low':5,'high':6}
        table=Table({'recno':[6,5],'GLADE+':np.array([17,19],dtype=np.int32)})
        worker.verify_membership(table,job)
        table['recno'][0]=5
        with self.assertRaisesRegex(ValueError,'locators'):worker.verify_membership(table,job)
        table['recno'][0]=6;table['GLADE+'][0]=19
        with self.assertRaisesRegex(ValueError,'native IDs'):worker.verify_membership(table,job)

    def test_probe_is_not_complete_data_and_native_units_precision_are_known(self):
        path=ROOT/'datasets/extragalactic-acquisition/sources/glade-retry-probe.vot'
        source=parse(path).get_first_table()
        fields={f.name:f for f in source.fields}
        self.assertEqual(len(fields),41)
        self.assertEqual(str(fields['dL'].unit),'Mpc')
        self.assertEqual(str(fields['e_dL'].unit),'Mpc')
        self.assertEqual(fields['dL'].datatype,'double')
        self.assertEqual(fields['e_Jmag'].datatype,'float')
        self.assertEqual(fields['f_dL'].datatype,'unsignedByte')
        self.assertNotIn('x_Mpc',fields)
        with self.assertRaisesRegex(ValueError,'overflow'):
            read_asu(path,catalogue='VII/291/gladep',ivoid='ivo://cds.vizier/vii/291')
        # A real HTTP200 server-error document is retried as transport, not
        # published as an empty catalogue or accepted as source measurements.
        with self.assertRaisesRegex(OSError,'temporarily unavailable'):
            worker.check_transport_error(ROOT/'datasets/extragalactic-acquisition/sources/glade-probe.vot')
        worker.check_transport_error(path)

    def test_global_ids_are_checked_without_merging_quasars_or_catalogue_measurements(self):
        with tempfile.TemporaryDirectory(dir=ROOT/'datasets/glade-plus',prefix='test-') as directory:
            work=Path(directory);products=[]
            for i,ids in enumerate([[1,2],[2,3]]):
                path=work/f'{i}.parquet'
                table=pa.table({'GLADE+':ids,'Type':['G','Q'],'dL':[100.,200.],
                    'e_dL':[1.,2.],'f_dL':[2,3],'zhelio':[.01,.02],'zcmb':[.011,.021],'f_zcmb':[0,1]})
                pq.write_table(table,path)
                products.append({'path':str(path),'native_type_counts':{'G':1,'Q':1}})
            with patch.object(worker,'WORK',work),patch.object(worker,'STORE',work),patch.object(worker,'TOTAL',4),patch.object(worker,'guard',lambda *args:None):
                self.assertEqual(worker.registry(products),{'G':2,'Q':2})
                with self.assertRaisesRegex(ValueError,'uniqueness'):
                    worker.registry(products,complete=True)


if __name__=='__main__':unittest.main()
