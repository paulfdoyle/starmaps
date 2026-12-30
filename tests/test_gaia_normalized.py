"""Small complete two-sample Gaia fixtures, including Rust semantic rejection."""

import gzip
import json
from pathlib import Path
import tempfile
import unittest
import subprocess

import numpy as np
import pyarrow as pa
import pyarrow.parquet as pq
from astropy.table import Table, MaskedColumn

from test_gaia_download import FakeTap, write_votable
from starmaps import gaia_download as gaia
from starmaps.gaia_normalized import normalize_gaia, EXTRA
from starmaps.gaia_quality import POLICY, arrow_columns, quality_checks
from starmaps.hipparcos_download import file_sha256


def fixture(root):
    client = FakeTap()
    t = client.table
    t['ref_epoch'][:] = 2017.5
    t['astrometric_params'][:] = 95
    t['unreliable_astrometry'] = MaskedColumn([False, False, True])
    t['astrometry_origin'] = MaskedColumn(['all_source_astrometry']*3)
    t['winning_source_id_astro'] = t['source_id'].copy()
    t['parallax_error'][1] = .01
    t['parallax_over_error'][1] = float(t['parallax'][1]/t['parallax_error'][1])
    t['ruwe'][:] = 1.1
    work = gaia.create_work(gaia.GaiaConfig(partition_axis='source_id', reserve_bytes=0),
        tap_url=client.base_url, work_parent=root/'work')
    gaia.plan_download(work, client)
    snapshot, _ = gaia.fetch_download(work, client, output_dir=root/'snapshots', sleep=lambda _: None)
    diagnostics = root/'diagnostics'
    diagnostics.mkdir()
    extra = t[1:2].copy()
    values = [.1, .1, 0., 0., 0., 1., -.02, 30, .1, 0]
    for name,value in zip(EXTRA,values):
        unit = 'mas' if name in ('ra_error','dec_error','tentative_parallax_bias','astrometric_sigma5d_max') else None
        extra[name] = MaskedColumn([value], unit=unit)
    extra.write(diagnostics/'core.ecsv', format='ascii.ecsv')
    write_votable(extra, diagnostics/'core.vot')
    dm = {'status':'verified_frozen_candidate_diagnostics', 'requested_rows':1,
          'parts':[{'raw':'core.vot','typed':'core.ecsv','rows':1,
                    'http':{'sha256':file_sha256(diagnostics/'core.vot')},
                    'typed_sha256':file_sha256(diagnostics/'core.ecsv')}]}
    (diagnostics/'manifest.json').write_text(json.dumps(dm))
    review = root/'review'
    review.mkdir()
    nearby = t[1:]
    raw = pa.table({name: gaia_table_array(nearby[name]) for name in gaia.FIELDS})
    c = arrow_columns(raw)
    d = {name:np.array([value, np.nan],dtype=float) for name,value in zip(EXTRA,values)}
    checks = quality_checks(c,d)
    pending = np.ones(2,dtype=bool); reasons = np.zeros(2,dtype=np.uint32)
    disposition = np.full(2,'core_static_3d',dtype='U64')
    for bit,(name,passed) in enumerate(checks.items()):
        disposition[pending & ~passed]=name;pending &= passed;reasons[~passed]|=1<<bit
    p = float(t['parallax'][1])+.02;e=float(t['parallax_error'][1])
    decisions = pa.table({'source_id':raw['source_id'], 'eligible_static_3d':pa.array([True,False]),
        'disposition':pa.array(disposition),'reason_mask':pa.array(reasons),
        'tentative_bias_corrected_distance_pc':pa.array([1000/p,None]),
        'formal_distance_sigma_pc':pa.array([float(np.float32(1000)*np.float32(e))/p**2,None])})
    pq.write_table(decisions,review/'nearby_decisions.parquet')
    with gzip.open(review/'core_source_ids.txt.gz','wt') as f:f.write(str(int(t['source_id'][1]))+'\n')
    files = {f.name:{'sha256':file_sha256(f)} for f in review.iterdir()}
    report={'status':'reviewed_candidate_policy_only_no_activation','policy':POLICY,'files':files,
        'source_manifest_sha256':file_sha256(snapshot/'manifest.json'),
        'supplement_manifest_sha256':file_sha256(diagnostics/'manifest.json'),
        'eligible_nearby_rows':1,'runtime_files':{}}
    (review/'report.json').write_text(json.dumps(report))
    return snapshot,review,diagnostics


def gaia_table_array(column):
    values=np.asarray(column)
    return pa.array(values.tolist() if values.dtype.kind in 'US' else values,mask=np.ma.getmaskarray(column))


class GaiaNormalizedTests(unittest.TestCase):
    def test_complete_union_preserves_unknown_distance_native_fields_and_both_memberships(self):
        with tempfile.TemporaryDirectory() as d:
            root=Path(d);inputs=fixture(root)
            destination,report=normalize_gaia(*inputs,output_dir=root/'normalized')
            self.assertEqual(report['checks']['rows'],3)
            self.assertEqual(report['checks']['core'],1)
            records=pq.read_table(destination/'records.parquet')
            self.assertEqual(records['source_numeric_id'][0].as_py(),9007199254740993)
            self.assertEqual(records['source_id_text'][0].as_py(),'9007199254740993')
            self.assertEqual(records['distance_pc'].null_count,2)
            self.assertIsNone(records['parallax'][0].as_py())
            self.assertEqual(records['in_sky_sample'].to_pylist(),[True,True,False])
            self.assertEqual(records['in_nearby_sample'].to_pylist(),[False,True,True])
            self.assertEqual(records['external_core_eligible'].to_pylist(),[False,True,False])
            self.assertEqual(records.schema.field('parallax').metadata[b'unit'],b'mas')
            self.assertEqual(records.schema.metadata[b'epoch_scale'],b'TCB')
            self.assertEqual(len(pq.read_table(destination/'memberships.parquet')),4)
            self.assertNotIn('v_mag',records.column_names)
            self.assertTrue(set(gaia.FIELDS).issubset(records.column_names))
            self.assertTrue(set(EXTRA).issubset(records.column_names))
            self.assertNotEqual(records['linearized_error_pc'][1].as_py(),records['review_linearized_error_pc'][1].as_py())
            self.assertFalse(list((root/'normalized').glob('.staging-*')))


    def test_corrupted_review_is_rejected_without_publishing(self):
        with tempfile.TemporaryDirectory() as d:
            root=Path(d);inputs=fixture(root)
            with (inputs[1]/'core_source_ids.txt.gz').open('ab') as stream:stream.write(b'bad')
            with self.assertRaisesRegex(ValueError,'checksum/path'):
                normalize_gaia(*inputs,output_dir=root/'normalized')
            self.assertFalse(list((root/'normalized').glob('gaia-*')))
            self.assertFalse(list((root/'normalized').glob('.staging-*')))


@unittest.skipUnless((Path(__file__).resolve().parents[1]/'target/debug/starmaps-catalog').is_file(), 'Build the Rust importer first')
class GaiaRustTests(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory();self.addCleanup(self.tmp.cleanup)
        self.root=Path(self.tmp.name)
        self.normalized,_=normalize_gaia(*fixture(self.root),output_dir=self.root/'normalized')
        self.binary=Path(__file__).resolve().parents[1]/'target/debug/starmaps-catalog'
        self.output=self.root/'imported'

    def run_import(self):
        return subprocess.run([str(self.binary),'import','--input',str(self.normalized),'--output',str(self.output)],
            capture_output=True,text=True,timeout=60)

    def change_records(self, transform):
        path=self.normalized/'records.parquet';table=transform(pq.read_table(path));pq.write_table(table,path,compression='snappy')
        m=json.loads((self.normalized/'manifest.json').read_text());m['files']['records.parquet'].update(bytes=path.stat().st_size,sha256=file_sha256(path))
        (self.normalized/'manifest.json').write_text(json.dumps(m))

    def rejected(self,message):
        r=self.run_import();self.assertEqual(r.returncode,1,r.stdout+r.stderr);self.assertIn(message,r.stderr)
        self.assertFalse(self.output.exists());self.assertFalse(list(self.root.glob('.staging-*')))

    def test_import_preserves_unknown_distances_and_exact_ids(self):
        r=self.run_import();self.assertEqual(r.returncode,0,r.stderr)
        import pyarrow.ipc as ipc
        with ipc.open_file(self.output/'stars.arrow') as f:t=f.read_all()
        self.assertEqual(t['source_numeric_id'][0].as_py(),9007199254740993)
        self.assertEqual(t['external_eligible'].to_pylist(),[False,True,False])
        self.assertEqual(t['sky_eligible'].to_pylist(),[True,True,False])
        self.assertEqual(t['position_x_pc'].null_count,2)
        self.assertEqual(t['parallax'].null_count,1)
        from starmaps.gaia_import_verification import verify_gaia
        report=verify_gaia(self.normalized,self.output)
        self.assertEqual(report['rows_compared'],3)
        self.assertEqual(report['external_eligible_rows'],1)

    def test_selectable_catalogue_collection_keeps_default_and_checks_integrity(self):
        self.assertEqual(self.run_import().returncode,0)
        from starmaps.gaia_import_verification import verify_gaia
        from starmaps.catalogue_sources import register_catalogue,select_catalogue,iter_star_batches,load_collection
        verification=self.root/'python-verification.json'
        verification.write_text(json.dumps(verify_gaia(self.normalized,self.output)))
        collection=self.root/'catalogues.json'
        register_catalogue('gaia-test',self.normalized,self.output,verification,collection)
        self.assertEqual(load_collection(collection)['active_app_default'],'legacy')
        self.assertEqual(select_catalogue('gaia-test',collection)['rows'],3)
        self.assertEqual(sum(b.num_rows for b in iter_star_batches('gaia-test',collection)),3)
        with self.assertRaises(FileExistsError):register_catalogue('gaia-test',self.normalized,self.output,verification,collection)
        with (self.output/'stars.arrow').open('ab') as stream:stream.write(b'corrupt')
        with self.assertRaisesRegex(ValueError,'integrity'):select_catalogue('gaia-test',collection)

    def test_wrong_unit_is_rejected_after_checksum_rewrite(self):
        def change(t):
            i=t.schema.get_field_index('parallax');f=t.schema.field(i);meta=dict(f.metadata);meta[b'unit']=b'arcsec'
            return t.set_column(i,f.with_metadata(meta),t.column(i))
        self.change_records(change);self.rejected('Wrong unit for parallax')

    def test_core_distance_is_independently_recomputed(self):
        def change(t):
            i=t.schema.get_field_index('distance_pc');v=t['distance_pc'].to_pylist();v[1]*=2
            return t.set_column(i,t.schema.field(i),pa.array(v,type=pa.float64()))
        self.change_records(change);self.rejected('distance policy mismatch')

    def test_flagged_source_cannot_be_promoted(self):
        def change(t):
            i=t.schema.get_field_index('external_core_eligible')
            return t.set_column(i,t.schema.field(i),pa.array([False,True,True]))
        self.change_records(change);self.rejected('eligibility mismatch')

    def test_missing_source_and_memberships_are_rejected(self):
        self.change_records(lambda t:t.slice(1));self.rejected('Missing/incorrect sample membership')



if __name__=='__main__':unittest.main()
