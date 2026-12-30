"""Offline source, deterministic completeness, resume and parallel-budget checks."""
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch
from urllib.parse import parse_qs, urlsplit
import xml.etree.ElementTree as ET

from astropy.io.votable import from_table, writeto
from astropy.io.votable.tree import Info
import numpy as np
import pyarrow.parquet as pq

from starmaps import starhorse_download as sh, acquisition_budget as ab
from starmaps.hipparcos_download import file_sha256

FIXTURE = sh.allocation.ROOT/'data/raw/fixtures/starhorse-apogee/native.vot'


def write_asu(table, path, *, overflow=False, matches=None):
    table = table.copy(); table.meta.clear()
    votable = from_table(table); native = votable.get_first_table(); native.name = sh.CATALOGUE
    votable.infos.append(Info(name='service_protocol', value='ASU'))
    resource = votable.resources[0]
    resource.infos.append(Info(name='ivoid', value=sh.IVOID))
    resource.infos.append(Info(name='matches', value=str(len(table) if matches is None else matches)))
    if overflow: resource.infos.append(Info(name='QUERY_STATUS', value='OVERFLOW'))
    writeto(votable, str(path))


class FakeAsu:
    def __init__(self):
        self.table, _ = sh.read_asu(FIXTURE)
        self.requests = []
        self.fail_batch = False
        self.change_after = False
        self.missing_batch = False

    def download(self, url, path, *, max_bytes):
        p = parse_qs(urlsplit(url).query)
        self.requests.append(p)
        table = self.table
        if 'recno' in p:
            if self.fail_batch:
                self.fail_batch = False
                raise OSError('TAP transport failed: injected socket failure')
            ids = list(map(int, p['recno'][0].split(',')))
            table = table[np.isin(table['recno'], ids)]
            if self.missing_batch: table = table[:-1]
        elif Path(path).stem == 'index-after' and self.change_after:
            table = table.copy(); table['Dist50'][0] += .1
        table = table[p['-out'][0].split(',')]
        write_asu(table, path)
        return {'sha256': file_sha256(path), 'bytes': Path(path).stat().st_size, 'url': url}


class StarHorseTests(unittest.TestCase):
    def test_native_units_all_percentiles_flags_masks_and_exact_large_ids(self):
        t, fields = sh.read_asu(FIXTURE); sh.validate_schema(t)
        self.assertEqual(len(t.colnames), 37)
        self.assertEqual(int(t['GaiaEDR3'][1]), 2781538541648822272)
        self.assertEqual(int(t['GaiaEDR3'][2]), 0)
        self.assertTrue(np.ma.getmaskarray(t['Age50'])[:2].all())
        self.assertEqual(t['OutputFlag'][1], 'NUMMODELS_LOW_WARN')
        self.assertEqual(str(t['Dist05'].unit), 'kpc')
        self.assertIsNone(t['Met50'].unit)
        native = sh.native_arrow(t, fields, {'source': 'fixture'})
        self.assertEqual(native.schema.metadata[b'frame'], b'Galactic')
        self.assertIn(b'unspecified', native.schema.metadata[b'reference_epoch'])
        with tempfile.TemporaryDirectory() as d:
            p = Path(d)/'n.parquet'; pq.write_table(native, p, compression='zstd')
            self.assertTrue(native.equals(pq.read_table(p), check_metadata=True))

    def test_overflow_error_wrong_source_matches_and_truncation_are_rejected(self):
        t, _ = sh.read_asu(FIXTURE)
        with tempfile.TemporaryDirectory() as d:
            p = Path(d)/'response.vot'
            write_asu(t, p, overflow=True)
            with self.assertRaisesRegex(ValueError, 'overflow'): sh.read_asu(p)
            write_asu(t, p, matches=4)
            with self.assertRaisesRegex(ValueError, 'count differs'): sh.read_asu(p)
            write_asu(t, p)
            content = p.read_text(); p.write_text(content.replace(sh.CATALOGUE, 'I/239/hip_main'))
            with self.assertRaisesRegex(ValueError, 'identity'): sh.read_asu(p)
            p.write_text(content[:-20])
            with self.assertRaisesRegex(ValueError, 'truncated'): sh.read_asu(p)

    def test_wrong_units_id_types_and_duplicate_row_locators_fail(self):
        for mutation in ('distance unit', 'direction unit', 'float ID', 'duplicate', 'missing column'):
            t, _ = sh.read_asu(FIXTURE)
            if mutation == 'distance unit': t['Dist16'].unit = 'pc'
            if mutation == 'direction unit': t['GLON'].unit = 'rad'
            if mutation == 'float ID': t.replace_column('GaiaEDR3', t['GaiaEDR3'].astype(float))
            if mutation == 'duplicate': t['recno'][1] = t['recno'][0]
            if mutation == 'missing column': t.remove_column('Dist95')
            with self.subTest(mutation=mutation), self.assertRaises(ValueError): sh.validate_schema(t)

    def test_grid_boundaries_unknowns_quota_and_selection_are_order_independent(self):
        t, _ = sh.read_asu(FIXTURE); t = t[list(sh.INDEX_FIELDS)]
        t['GLON'][:] = [0, 360, 15]; t['GLAT'][:] = [-90, 90, 0]
        t['Dist50'][:] = [.3, 50, -1]
        chosen = sh.choose_sample(t, 1)
        self.assertEqual(chosen, sh.choose_sample(t[::-1], 1))
        self.assertEqual({r['shell'] for r in chosen['records']}, {1, 8, 9})
        self.assertEqual(len(chosen['records']), 3)
        self.assertEqual(sum(r['population_rows'] for r in chosen['populated_strata']), 3)
        t['GLON'][:] = 1; t['GLAT'][:] = 1; t['Dist50'][:] = 1
        chosen = sh.choose_sample(t, 1)
        self.assertEqual((len(chosen['records']), chosen['populated_strata'][0]['population_weight']), (1, 3))

    def test_unknown_and_bad_intervals_remain_measurements_and_are_held(self):
        t, _ = sh.read_asu(FIXTURE); t['Dist16'][0] = 100
        t['Dist95'].mask[1] = True
        report = sh.interval_report(t)
        self.assertEqual(report['held_distance_interval_rows'], 2)
        self.assertEqual(t['Dist16'][0], 100)
        self.assertEqual(report['missing_or_nonpositive_gaia_edr3_id'], 1)

    def test_native_nan_stays_distinct_from_null_and_incomplete_selection_is_rejected(self):
        t, fields = sh.read_asu(FIXTURE)
        t['Dist05'][0] = np.nan
        native = sh.native_arrow(t, fields, {})
        with tempfile.TemporaryDirectory() as d:
            p = Path(d)/'n.parquet'; pq.write_table(native, p)
            restored = pq.read_table(p)
            self.assertTrue(sh.native_equal(native, restored))
            self.assertEqual(restored['Dist05'].null_count, 0)
            self.assertTrue(np.isnan(restored['Dist05'][0].as_py()))
        t['GLON'][0] = np.nan
        chosen = sh.choose_sample(t[list(sh.INDEX_FIELDS)], 1)
        self.assertIn(-1, [r['cell'] for r in chosen['records']])
        json.dumps(chosen, allow_nan=False)
        expected = sh.choose_sample(t[list(sh.INDEX_FIELDS)], 8)['records']
        with self.assertRaisesRegex(ValueError, 'membership'): sh.validate_membership(t[:-1], expected)
        wrong = t.copy(); wrong['GaiaEDR3'][1] += 1
        with self.assertRaisesRegex(ValueError, 'differs from index'): sh.validate_membership(wrong, expected)

    def acquire(self, root, client):
        return sh.acquire(1, work=root/'work', output=root/'out', reserve=0, client=client,
                          coordinate_gaia=False, progress=lambda *a, **k: None)

    def test_full_mock_acquisition_verification_resume_and_native_fidelity(self):
        with tempfile.TemporaryDirectory() as d, patch.object(sh, 'EXPECTED_ROWS', 3):
            root = Path(d); client = FakeAsu(); result = self.acquire(root, client)
            report = sh.verify(result)
            self.assertEqual(report['sample_rows'], 3)
            self.assertTrue(report['index_before_after_identical'])
            before = len(client.requests)
            self.assertEqual(self.acquire(root, client), result)
            self.assertEqual(len(client.requests), before)
            p = result/'native-0000.parquet'; p.write_bytes(b'changed')
            with self.assertRaisesRegex(ValueError, 'Changed StarHorse snapshot file'): sh.verify(result)

    def test_interruption_reuses_completed_index_and_refetches_only_missing_get(self):
        with tempfile.TemporaryDirectory() as d, patch.object(sh, 'EXPECTED_ROWS', 3):
            root = Path(d); client = FakeAsu(); client.fail_batch = True
            with self.assertRaises(OSError): self.acquire(root, client)
            result = self.acquire(root, client)
            self.assertEqual(sh.verify(result)['sample_rows'], 3)
            self.assertEqual(sum('recno' not in p for p in client.requests), 2)  # Before + after, never a repeated before.

    def test_truncated_sample_or_changed_parent_cannot_publish(self):
        for field in ('missing_batch', 'change_after'):
            with self.subTest(field=field), tempfile.TemporaryDirectory() as d, patch.object(sh, 'EXPECTED_ROWS', 3):
                root = Path(d); client = FakeAsu(); setattr(client, field, True)
                with self.assertRaises((ValueError, AssertionError)): self.acquire(root, client)
                self.assertFalse(list((root/'out').glob('starhorse-*')))

    def test_parent_count_corrupt_checkpoint_and_disk_reserve_refuse_download(self):
        with tempfile.TemporaryDirectory() as d, patch.object(sh, 'EXPECTED_ROWS', 4):
            client = FakeAsu()
            with self.assertRaisesRegex(ValueError, 'Incomplete StarHorse parent'): self.acquire(Path(d), client)
        with tempfile.TemporaryDirectory() as d, patch.object(sh, 'EXPECTED_ROWS', 3):
            root = Path(d); client = FakeAsu(); client.fail_batch = True
            with self.assertRaises(OSError): self.acquire(root, client)
            (root/'work/index-before.vot').write_bytes(b'corrupt')
            requests = len(client.requests)
            with self.assertRaisesRegex(ValueError, 'Changed StarHorse export'): self.acquire(root, client)
            self.assertEqual(requests, len(client.requests))
        with tempfile.TemporaryDirectory() as d:
            client = FakeAsu(); work = Path(d)/'work'; output = Path(d)/'out'
            with self.assertRaises(OSError): sh.acquire(work=work, output=output, reserve=10**30, client=client, coordinate_gaia=False)
            self.assertFalse(client.requests)

    def test_parallel_allocation_clamps_gaia_and_requires_running_worker_to_pick_it_up(self):
        with tempfile.TemporaryDirectory() as d:
            root = Path(d); work = root/'gaia'; work.mkdir(); state = work/'state.json'
            with patch.object(ab, 'ALLOCATION', root/'allocation.json'), patch.object(ab, 'GAIA_WORK', work), patch.object(ab, 'GAIA_OUTPUT', root/'out'):
                self.assertEqual(ab.gaia_limits(work, root/'out', 8*sh.GIB, 100*sh.GIB), (8*sh.GIB, 100*sh.GIB))
                ab.activate()
                self.assertEqual(ab.gaia_limits(work, root/'out', 8*sh.GIB, 100*sh.GIB), (7*sh.GIB, 101*sh.GIB))
                state.write_text(json.dumps({'disk': {'max_workspace_and_candidate_bytes': 8*sh.GIB, 'reserve_bytes': 100*sh.GIB}}))
                with self.assertRaisesRegex(OSError, 'Restart the Gaia'): ab.require_gaia_allocation()
                state.write_text(json.dumps({'disk': {'max_workspace_and_candidate_bytes': 7*sh.GIB, 'reserve_bytes': 101*sh.GIB}}))
                ab.require_gaia_allocation()
                self.assertEqual(7*sh.GIB+sh.GIB, 8*sh.GIB)

    def test_resume_plan_counts_existing_bytes_toward_total_instead_of_adding_a_second_plan(self):
        with tempfile.TemporaryDirectory() as d:
            work, output = Path(d)/'work', Path(d)/'out'; work.mkdir(); output.mkdir()
            with (work/'retained-index').open('wb') as stream: stream.truncate(300*sh.MIB)
            p = sh.plan(work=work, output=output, reserve=0)
            self.assertEqual(p['estimated_additional_bytes']+p['disk']['retained_bytes'], p['estimated_maximum_retained_bytes'])
            self.assertLess(p['estimated_maximum_retained_bytes'], sh.GIB)

    def test_authorized_budget_expansion_keeps_ten_gib_floor_and_old_policy_backup(self):
        from types import SimpleNamespace
        with tempfile.TemporaryDirectory() as d:
            root=Path(d);work=root/'gaia';work.mkdir()
            with patch.object(ab,'ALLOCATION',root/'allocation.json'),patch.object(ab,'GAIA_WORK',work),patch.object(ab,'GAIA_OUTPUT',root/'out'),patch.object(ab,'STARHORSE_WORK',root/'sh'),patch.object(ab,'STARHORSE_OUTPUT',root/'sh-out'),patch.object(ab.shutil,'disk_usage',return_value=SimpleNamespace(free=172*sh.GIB)):
                original=ab.activate();value=ab.expand(10)
                self.assertEqual(value['reserve_bytes'],10*sh.GIB)
                self.assertEqual(value['gaia']['reserve_bytes'],13*sh.GIB)
                self.assertEqual(value['gaia']['cap_bytes']+value['starhorse']['cap_bytes'],value['combined_cap_bytes'])
                self.assertLessEqual(value['combined_cap_bytes'],172*sh.GIB-10*sh.GIB-value['preview_cap_bytes']-2*sh.GIB)
                self.assertEqual(ab.activate(),value)
                self.assertEqual(ab.gaia_limits(work,root/'out',None,None),(value['gaia']['cap_bytes'],13*sh.GIB))
                self.assertEqual(json.loads((root/'parallel_catalogue_budget.before-expansion.json').read_text()),original)
                with self.assertRaises(ValueError):ab.expand(9)


if __name__ == '__main__': unittest.main()
