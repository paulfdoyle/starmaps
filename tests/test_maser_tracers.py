"""Offline native-table completeness, scientific nulls and download safety checks."""
from collections import Counter
import json
from pathlib import Path
import tempfile
from types import SimpleNamespace
import unittest
from unittest.mock import patch

import pyarrow.parquet as pq

from starmaps import maser_tracers as m
from starmaps.hipparcos_download import file_sha256

ROOT=Path(__file__).resolve().parents[1]


class DistanceTests(unittest.TestCase):
    def test_milliarcseconds_to_parsecs_and_asymmetric_error_limits(self):
        d,lo,hi,snr=m.distance(.1,.02)
        self.assertEqual(d,10000.)
        self.assertAlmostEqual(lo,8333.333333333334)
        self.assertEqual((hi,snr),(12500.,5.))

    def test_missing_nonfinite_and_nonpositive_measurements_never_get_a_distance(self):
        for p,e in [(None,.1),(.1,None),(-1,.1),(0,.1),(1,0),(1,-1),
                    (float('nan'),1),(1,float('inf'))]:
            with self.subTest(p=p,e=e):
                self.assertEqual(m.distance(p,e),(None,)*4)

    def test_low_snr_retains_point_and_unbounded_upper_limit(self):
        self.assertEqual(m.distance(.1,.1),(10000.,5000.,None,1.))
        d,lo,hi,snr=m.distance(.1,.2)
        self.assertEqual((d,hi,snr),(10000.,None,.5))
        self.assertAlmostEqual(lo,1000/.3)

    def test_native_math_signs_missing_values_and_no_numeric_guessing(self):
        self.assertEqual(m.number('|$−$|12.3'),-12.3)
        self.assertEqual(m.clean('$^{a}$'), 'a')
        self.assertEqual(m.clean('−00:04:59.4'),'-00:04:59.4')
        for value in ['—','---','--','']:
            self.assertIsNone(m.number(value))
        for value in ['bad','12 ± 3','nan','1e500']:
            with self.assertRaises(AssertionError):m.number(value)


class DownloadGuards(unittest.TestCase):
    def test_reserve_accounts_for_pending_bytes(self):
        with patch.object(m.shutil,'disk_usage',return_value=SimpleNamespace(free=m.RESERVE+1024)):
            m.guard(ROOT,1024)
            with self.assertRaises(AssertionError):m.guard(ROOT,1025)

    def test_unmounted_external_volume_never_creates_a_directory_or_requests_data(self):
        with patch.object(m.os.path,'ismount',return_value=False),patch.object(m.requests,'get') as request:
            with self.assertRaises(AssertionError):
                m.fetch('https://example.invalid/table',ROOT/'datasets/missing-source',
                        Path('/Volumes/starmaps-unit-test-unmounted/cache'))
            request.assert_not_called()

    def test_corrupt_cached_download_is_rejected_without_using_network(self):
        with tempfile.TemporaryDirectory(dir=ROOT/'datasets') as directory:
            root=Path(directory);raw=root/'raw';stage=root/'stage';raw.mkdir();stage.mkdir()
            (stage/'source').write_bytes(b'tampered')
            (stage/'source.http.json').write_text(json.dumps({'url':'https://example.invalid/source','sha256':'0'*64}))
            with patch.object(m.requests,'get') as request,self.assertRaises(AssertionError):
                m.fetch('https://example.invalid/source',raw/'source',stage)
            request.assert_not_called()
            self.assertFalse((raw/'source').exists())

    def test_oversized_source_is_not_promoted_or_published(self):
        class Response:
            headers={};url='https://example.invalid/oversized';status_code=200
            def __enter__(self):return self
            def __exit__(self,*args):return False
            def raise_for_status(self):pass
            def iter_content(self,*args):yield from [b'x'*2**20]*5
        with tempfile.TemporaryDirectory(dir=ROOT/'datasets') as directory:
            root=Path(directory);raw=root/'raw';raw.mkdir();stage=root/'stage'
            with patch.object(m.requests,'get',return_value=Response()),self.assertRaises(AssertionError):
                m.fetch(Response.url,raw/'source',stage)
            self.assertFalse((stage/'source').exists())
            self.assertFalse((stage/'source.http.json').exists())
            self.assertFalse((raw/'source').exists())


@unittest.skipUnless((m.WORK/'raw/reid2019-mrt.txt').exists(),'Run download_maser_tracers.py for pinned native fixtures')
class PublishedCompletenessTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.reid=m.parse_reid(m.WORK/'raw/reid2019-mrt.txt')
        cls.vera=m.parse_vera(m.WORK/'raw/vera2020-publisher.html',m.WORK/'raw/vera2020-arxiv-source.tar.gz')

    def test_complete_native_rows_source_classes_and_units(self):
        self.assertEqual((len(self.reid),len(self.vera)),(199,99))
        self.assertEqual(Counter(self.vera['source_type'].to_pylist()),{'SFR':68,'AGB':29,'RSG':2})
        self.assertEqual(self.reid.schema.field('plx').metadata[b'unit'],b'mas')
        self.assertEqual(self.vera.schema.field('pmra_cosdec_masyr').metadata[b'unit'],b'mas/yr')
        self.assertEqual(self.vera.schema.field('vlsr_kms').metadata[b'unit'],b'km/s')

    def test_unknown_parallaxes_and_reference_metadata_survive_normalization(self):
        rows=m.entries('vera2020',self.vera)
        unknown=[r for r in rows if r['distance_pc'] is None]
        self.assertEqual({r['name'].replace(' ','') for r in unknown},{'G007.47+00.06','G021.88+00.02'})
        self.assertTrue(all(r['position_icrs_pc'] is None and r['parallax_mas'] is None for r in unknown))
        self.assertTrue(all(r['coordinate_epoch'] is None for r in rows))
        self.assertTrue(all(r['reference_codes'] and r['publication_doi']=='10.1093/pasj/psaa018' for r in rows))
        native=self.vera.to_pylist()
        self.assertTrue(all(r['raw_cells'] and r['author_tex_cells'] for r in native))
        self.assertTrue(any(r['reference_hrefs'] for r in native))
        self.assertTrue(any(len(r['raw_cells'])>15 for r in native))

    def test_publications_keep_independent_row_identities_and_no_invented_types_or_arms(self):
        reid=m.entries('reid2019',self.reid);vera=m.entries('vera2020',self.vera)
        self.assertEqual(len({r['id'] for r in reid+vera}),298)
        self.assertTrue(all(r['native_type'] is None for r in reid))
        self.assertTrue(all(r['native_arm'] is None for r in vera))
        self.assertEqual(len([r for r in reid if r['parallax_snr']>=5]),168)
        self.assertEqual(len([r for r in vera if r['native_type']=='SFR' and (r['parallax_snr'] or 0)>=5]),55)

    def test_published_parquet_preserves_every_native_value_and_field_metadata(self):
        manifest=json.loads((m.WORK/'processed/v1/manifest.json').read_text())
        for cat,native in [('reid2019',self.reid),('vera2020',self.vera)]:
            item=manifest['native_files'][cat];path=m.WORK/'processed/v1'/item['file']
            self.assertEqual(file_sha256(path),item['sha256'])
            self.assertTrue(pq.read_table(path).equals(native,check_metadata=True))

    def test_database_has_exact_publication_entries_without_cross_catalogue_deduplication(self):
        import duckdb
        canonical=m.entries('reid2019',self.reid)+m.entries('vera2020',self.vera)
        fields=['id','catalogue','native_row','name','parallax_mas','parallax_error_mas',
                'pmra_cosdec_masyr','pmra_error_masyr','pmdec_masyr','pmdec_error_masyr',
                'vlsr_kms','vlsr_error_kms','native_type','native_arm','position_icrs_pc']
        with duckdb.connect(str(m.WORK/'tracers.duckdb'),read_only=True) as db:
            actual=db.execute('SELECT '+','.join(fields)+' FROM catalogue_entries ORDER BY id').fetchall()
            expected=[tuple(r[f] for f in fields) for r in sorted(canonical,key=lambda r:r['id'])]
            self.assertEqual(actual,expected)
            self.assertEqual(db.execute('SELECT count(*),count(DISTINCT id) FROM catalogue_entries').fetchone(),(298,298))
            for name,count in [('reid2019',199),('vera2020',99)]:
                self.assertEqual(db.execute(f'SELECT count(*) FROM native_{name}').fetchone()[0],count)

    def test_truncated_or_error_document_cannot_pass_native_completeness(self):
        with tempfile.TemporaryDirectory(dir=ROOT/'datasets') as directory:
            path=Path(directory)/'truncated.txt'
            lines=(m.WORK/'raw/reid2019-mrt.txt').read_text().splitlines()
            for i,line in enumerate(lines):
                if line.startswith('G000.'):
                    del lines[i];break
            path.write_text('\n'.join(lines))
            with self.assertRaises(AssertionError):m.parse_reid(path)
            path.write_text('<VOTABLE><INFO name="QUERY_STATUS" value="ERROR">database unreachable</INFO></VOTABLE>')
            with self.assertRaises(Exception):m.parse_reid(path)


if __name__=='__main__':unittest.main()
