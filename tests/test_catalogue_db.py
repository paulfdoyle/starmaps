"""Identity integrity: overlapping selections must never duplicate sources."""
import unittest
import json
import tempfile
from pathlib import Path
import duckdb
import pyarrow as pa
import pyarrow.parquet as pq
from starmaps.catalogue_db import schema,add_objects,exact_host_id,refresh_archive
from starmaps.hipparcos_download import file_sha256


class CatalogueIdentityTests(unittest.TestCase):
    def setUp(self):
        self.c=duckdb.connect();schema(self.c)

    def tearDown(self):self.c.close()

    def stage(self,ids,ra=None):
        self.c.register('staging',pa.table({'source_id':ids,'ra_deg':ra or [1.]*len(ids),'dec_deg':[2.]*len(ids)}))

    def test_overlap_and_catalogue_separation(self):
        self.stage(['9007199254740993','2']);add_objects(self.c,'staging','gaia-dr4','bright',2017.5)
        self.stage(['9007199254740993','3']);add_objects(self.c,'staging','gaia-dr4','model',2017.5)
        add_objects(self.c,'staging','hipparcos-1997','main',1991.25)
        self.assertEqual(self.c.execute('SELECT count(*) FROM source_objects').fetchone()[0],5)
        self.assertEqual(self.c.execute("SELECT count(*) FROM objects WHERE catalogue_id='gaia-dr4'").fetchone()[0],3)

    def test_conflicting_native_position_is_rejected(self):
        self.stage(['1']);add_objects(self.c,'staging','gaia-dr4','first',2017.5)
        self.stage(['1'],[2.])
        with self.assertRaisesRegex(ValueError,'conflicting native positions'):
            add_objects(self.c,'staging','gaia-dr4','second',2017.5)
        self.assertEqual(self.c.execute('SELECT ra_deg FROM source_objects').fetchone()[0],1.)

    def test_multiple_measurements_cannot_duplicate_object_identity(self):
        self.stage(['1']);add_objects(self.c,'staging','gaia-dr4','first',2017.5)
        self.c.execute("INSERT INTO classifications VALUES ('gaia-dr4','1','native-a','K','K','1','a'),('gaia-dr4','1','native-b','G','G','2','b')")
        self.assertEqual(self.c.execute('SELECT count(*) FROM objects').fetchone()[0],1)
        self.assertEqual(self.c.execute('SELECT count(*) FROM classifications').fetchone()[0],2)

    def test_duplicates_inside_product_are_rejected(self):
        self.stage(['1','1'])
        with self.assertRaisesRegex(ValueError,'Duplicate source identity'):
            add_objects(self.c,'staging','gaia-dr4','bad',2017.5)

    def test_host_links_require_release_specific_identifier(self):
        self.assertEqual(exact_host_id('Gaia DR4 9007199254740993','gaia-dr4'),'9007199254740993')
        self.assertIsNone(exact_host_id('Gaia DR3 9007199254740993','gaia-dr4'))
        self.assertIsNone(exact_host_id('9007199254740993.0','gaia-dr4'))
        self.assertEqual(exact_host_id('HIP 27989','hipparcos-1997'),'27989')
        self.assertIsNone(exact_host_id('Betelgeuse','hipparcos-1997'))

    def test_sealed_archive_overlap_is_one_object_and_types_are_native(self):
        with tempfile.TemporaryDirectory() as d:
            root=Path(d);db=root/'test.duckdb';c=duckdb.connect(str(db));schema(c)
            c.execute("INSERT INTO source_objects VALUES ('gaia-dr4','9007199254740993',1,2,2017.5,'reviewed')")
            c.execute("INSERT INTO source_objects VALUES ('hipparcos-1997','9007199254740993',10,20,1991.25,'main')")
            c.close();folder=root/'archive/worker-0/retained';folder.mkdir(parents=True)
            ids=[9007199254740993,9007199254740994]
            tables={'source':pa.table({'source_id':ids,'ra':[1.,3.],'dec':[2.,4.],'ref_epoch':[2017.5]*2}),
                    'ap':pa.table({'source_id':ids,'spectraltype_espels':['K',None],'flags_espels_spectraltype':[1,None]})}
            for kind,table in tables.items():
                path=folder/(kind+'.parquet');pq.write_table(table,path)
                path.with_suffix('.json').write_text(json.dumps({'status':'verified','all_native_rows_retained':True,
                    'entry':{'product':kind},'file':path.name,'sha256':file_sha256(path),'rows':2,'id_min':ids[0],'id_max':ids[-1]}))
            # Unsealed partials are never globbed into a queryable native view.
            (folder/'unverified.parquet.part').write_bytes(b'incomplete')
            report=refresh_archive(db,root/'archive')
            self.assertEqual(report['catalogue_counts'],{'gaia-dr4':2,'hipparcos-1997':1})
            c=duckdb.connect(str(db),read_only=True)
            rows=c.execute("SELECT source_id,native_spectral_type FROM objects WHERE catalogue_id='gaia-dr4' ORDER BY source_id").fetchall()
            self.assertEqual(rows,[('9007199254740993','K'),('9007199254740994',None)])
            self.assertEqual(c.execute("SELECT native_spectral_type FROM objects WHERE catalogue_id='hipparcos-1997'").fetchone()[0],None)
            c.close()
