"""Survey-sample membership, disk guards, preservation and extendable acquisition."""
import json
from pathlib import Path
import re
import tempfile
import unittest
from unittest.mock import patch

import numpy as np
import pyarrow.parquet as pq
from astropy import units as u
from astropy.io.votable import from_table, writeto
from astropy.io.votable.tree import Info
from astropy.table import Table, MaskedColumn

from starmaps import gaia_galaxy as g


def fixture():
    table = Table(masked=True)
    supplied = {'source_id': [9007199254740993+i for i in range(6)],
                'random_index': list(range(6)), 'ref_epoch': [2017.5]*6,
                'ra': [0., 60., 120., 180., 240., 300.], 'dec': [-60., -30., 0., 30., 60., 0.],
                'parallax': [None, -1., 0., 1., 10., 100.]}
    for name, (kind, unit) in g.FIELDS.items():
        values = supplied.get(name, [False]*6 if kind == 'boolean' else
                              ['native']*6 if kind == 'string' else [1]*6)
        dtype = {'integer': np.int64, 'float': np.float64, 'boolean': bool, 'string': 'U32'}[kind]
        table[name] = MaskedColumn([v if v is not None else 0 for v in values],
            dtype=dtype, mask=[v is None for v in values], unit=unit, description='Native '+name)
    return table


class FakeTap:
    def __init__(self):
        self.table = fixture()
        self.calls = 0

    def sync(self, adql, path, **kwargs):
        self.calls += 1
        if 'TOP 0' in adql:
            table = self.table[:0]
        else:
            lo, hi = map(int, re.findall(r'random_index (?:>=|<) (\d+)', adql))
            table = self.table[lo:hi]
            if 'COUNT(*)' in adql:
                table = Table({'n': [len(table)]})
        vot = from_table(table)
        vot.resources[0].infos.append(Info(name='QUERY_STATUS', value='OK'))
        writeto(vot, str(path))
        return {'sha256': g.file_sha256(path), 'bytes': Path(path).stat().st_size}


class GalaxyTests(unittest.TestCase):
    def test_exact_membership_units_and_unknown_distances_preserved(self):
        table = fixture()
        g.validate(table, 0, 6)
        arrow = g.native_arrow(table, {'query': 'test'})
        self.assertEqual(arrow['source_id'][0].as_py(), 9007199254740993)
        self.assertIsNone(arrow['parallax'][0].as_py())
        self.assertEqual(arrow['parallax'][1].as_py(), -1.)
        self.assertEqual(arrow.schema.field('distance_gspphot').metadata[b'unit'], b'pc')

    def test_truncation_duplicate_random_or_source_id_is_rejected(self):
        table = fixture()
        with self.assertRaisesRegex(ValueError, 'Incomplete'):
            g.validate(table[:-1], 0, 6)
        for field in ('source_id', 'random_index'):
            wrong = table.copy(); wrong[field][1] = wrong[field][0]
            with self.assertRaises(ValueError):
                g.validate(wrong, 0, 6)

    def test_wrong_unit_scale_and_epoch_rejected(self):
        table = fixture(); table['parallax'].unit = u.arcsec
        with self.assertRaisesRegex(ValueError, 'unit scale'):
            g.validate(table, 0, 6)
        table = fixture(); table['ref_epoch'][0] = 2000.
        with self.assertRaisesRegex(ValueError, 'epoch'):
            g.validate(table, 0, 6)

    def test_disk_cap_and_reserve_include_pending_work(self):
        with tempfile.TemporaryDirectory() as d:
            work = Path(d)/'work'; out = Path(d)/'out'; work.mkdir(); out.mkdir()
            (work/'file').write_bytes(b'12345')
            with self.assertRaisesRegex(OSError, 'byte cap'):
                g.disk_guard(work, out, 6, max_bytes=10, reserve=0, free=100)
            with self.assertRaisesRegex(OSError, 'reserve'):
                g.disk_guard(work, out, 6, max_bytes=100, reserve=95, free=100)

    def test_full_acquisition_resume_and_extension_keep_old_snapshot(self):
        with tempfile.TemporaryDirectory() as d, patch.object(g, 'PART_ROWS', 2):
            work = Path(d)/'work'; output = Path(d)/'out'; client = FakeTap()
            args = dict(work=work, output=output, client=client, reserve=0, progress=lambda *a, **k: None)
            first = g.acquire(4, **args)
            manifest_hash = g.file_sha256(first/'manifest.json')
            calls = client.calls
            self.assertEqual(g.acquire(4, **args), first)
            self.assertEqual(client.calls, calls)
            final = g.acquire(6, **args)
            self.assertNotEqual(first, final)
            self.assertEqual(g.file_sha256(first/'manifest.json'), manifest_hash)
            manifest = json.loads((final/'manifest.json').read_text())
            self.assertEqual(manifest['rows'], 6)
            self.assertEqual(sum(p['rows'] for p in manifest['partitions']), 6)
            table = pq.read_table(final/manifest['partitions'][0]['typed'])
            self.assertIsNone(table['parallax'][0].as_py())
            self.assertEqual(table['source_id'][0].as_py(), 9007199254740993)
            (work/manifest['partitions'][0]['native']).write_text('corrupt')
            with self.assertRaisesRegex(ValueError, 'checkpoint'):
                g.acquire(6, **args)

    def test_trailing_tap_error_never_publishes_partial_data(self):
        class ErrorTap(FakeTap):
            def sync(self, adql, path, **kwargs):
                result = super().sync(adql, path, **kwargs)
                if 'TOP 0' not in adql and 'COUNT(*)' not in adql:
                    text = Path(path).read_text().replace('</RESOURCE>',
                        '<INFO name="QUERY_STATUS" value="ERROR">Maximum execution time reached</INFO></RESOURCE>', 1)
                    Path(path).write_text(text)
                    result['sha256'] = g.file_sha256(path)
                return result
        with tempfile.TemporaryDirectory() as d, patch.object(g, 'PART_ROWS', 2):
            work = Path(d)/'work'; output = Path(d)/'out'
            with self.assertRaisesRegex(ValueError, 'query status'):
                g.acquire(4, work=work, output=output, client=ErrorTap(), reserve=0)
            self.assertEqual(list(output.iterdir()), [])
            self.assertEqual(json.loads((work/'state.json').read_text())['partitions'], [])


if __name__ == '__main__':
    unittest.main()
