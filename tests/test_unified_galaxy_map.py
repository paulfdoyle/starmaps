"""Read-only-source publisher checks: .venv/bin/python -m unittest tests.test_unified_galaxy_map"""
import importlib.util
import json
from pathlib import Path
import tempfile
import unittest

import numpy as np
import pyarrow as pa
import pyarrow.ipc as ipc

ROOT = Path(__file__).resolve().parents[1]
spec = importlib.util.spec_from_file_location('unified_builder', ROOT / 'scripts/build_unified_galaxy_map.py')
builder = importlib.util.module_from_spec(spec)
spec.loader.exec_module(builder)


def row(name, **kwargs):
    value = dict(native_id=name, native_name='', native_aliases='', ra_deg=10., dec_deg=40.,
                 distance_mpc=10., error_mpc=.2, flags=3, method=2, native_method='Redshift', kind=0,
                 native_type='G', lower_mpc=None, upper_mpc=None)
    value.update(kwargs)
    return value


def fixture(directory, populations):
    collections = []
    for source in ['hecate', 'ned', 'glade', 'sga']:
        rows = populations.get(source, [])
        if not rows:
            rows = [row('sky-only', distance_mpc=None, flags=1)]
        schema = pa.schema([(k, pa.string() if k.startswith('native_') else
            pa.uint16() if k == 'flags' else pa.uint8() if k in ['method', 'kind'] else pa.float64()) for k in rows[0]])
        path = directory / f'{source}.arrow'
        with ipc.new_file(str(path), schema) as writer:
            writer.write_table(pa.Table.from_pylist(rows, schema=schema), max_chunksize=257)
        collections.append(dict(source=source, records=len(rows), galaxy_records=sum(r['kind'] == 0 for r in rows),
            parts=[dict(path=str(path), sha256=builder.digest(path), bytes=path.stat().st_size, rows=len(rows))]))
    index = directory / 'sources.json'
    index.write_text(json.dumps(dict(collections=collections)))
    atlas = directory / 'atlas.json'
    atlas.write_text(json.dumps(dict(galaxies=[dict(pgc=1, display_name='Test A', semi_major_arcmin=2.,
        ra_deg=10., dec_deg=40., details=dict(aliases=['A']))])))
    return index, atlas


class UnifiedMapTests(unittest.TestCase):
    def test_overlap_distance_fallback_nearest_and_count_conservation(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            index, atlas = fixture(root, dict(
                hecate=[row('1', native_name='NGC0001', native_aliases='PGC 1|A', method=0, native_method='N')],
                ned=[row('A', ra_deg=10.0001, distance_mpc=12.), row('C', ra_deg=20., distance_mpc=20.),
                     row('bad near', distance_mpc=.0002, error_mpc=.04),
                     row('star', native_type='*', kind=3)],
                glade=[row('gA', native_aliases='PGC 1', distance_mpc=15.),
                       row('gC', native_name='C', ra_deg=20., distance_mpc=22.),
                       row('photo', ra_deg=30., method=3, distance_mpc=5.)],
                sga=[row('9', native_aliases='PGC 1', distance_mpc=None, flags=1)]))
            before = {p: builder.digest(p) for p in root.glob('*.arrow')}
            output = root / 'cache'
            m = builder.publish(index, output, hecate=root/'absent', atlas=atlas)
            self.assertEqual(m['totals'], [0, 1, 2, 2, 3, 3, 3, 3])
            self.assertEqual(m['nearest_counts'][7], 2)
            generation = output / m['generation']
            data = np.fromfile(generation/'leaves.bin', dtype=builder.RECORD)
            for mask, expected in enumerate(m['totals']):
                enabled = data[(data['masks'] & (1 << mask)) != 0]
                self.assertEqual(len(enabled), expected)
                self.assertEqual(len(np.unique(enabled['id'])), expected)
            named = json.loads((generation/'named.json').read_text())[0]
            distances = {r['source']: np.linalg.norm(r['xyz']) for r in named['variants']}
            self.assertAlmostEqual(distances[1], 10., places=5)
            self.assertAlmostEqual(distances[2], 12., places=5)
            self.assertAlmostEqual(distances[4], 15., places=5)
            self.assertEqual(before, {p: builder.digest(p) for p in before})
            # A missing derived file is repairable from the unchanged sources.
            (generation/'nodes.bin').unlink()
            repaired = builder.publish(index, output, hecate=root/'absent', atlas=atlas)
            self.assertEqual(repaired['totals'], m['totals'])
            self.assertGreater((generation/'nodes.bin').stat().st_size, 0)
            # A damaged replacement cannot overwrite the last valid publication.
            old = (output/'index.json').read_bytes()
            index_data = json.loads(index.read_text())
            index_data['collections'][0]['parts'][0]['sha256'] = 'bad'
            index.write_text(json.dumps(index_data))
            with self.assertRaises(ValueError):
                builder.publish(index, output, hecate=root/'absent', atlas=atlas)
            self.assertEqual((output/'index.json').read_bytes(), old)

    def test_unmatched_and_ambiguous_identifiers_do_not_merge_by_position(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            index, atlas = fixture(root, dict(
                hecate=[row('1', native_aliases='PGC 1|A')],
                ned=[row('not A'), row('A', ra_deg=11.)],
                glade=[row('g1', native_aliases='PGC 1'), row('g2', native_aliases='PGC 1')]))
            m = builder.publish(index, root/'cache', hecate=root/'absent', atlas=atlas)
            self.assertEqual(m['totals'][7], 5)

    def test_spatial_hierarchy_retains_clustered_and_isolated_centres(self):
        rng = np.random.default_rng(42)
        points = np.zeros(200_000, dtype=builder.RECORD)
        points['xyz'][:180_000] = rng.normal(0, .1, (180_000, 3))
        points['xyz'][180_000:] = rng.normal(50, 20, (20_000, 3))
        points['id'] = np.arange(len(points))
        points['masks'] = sum(1 << m for m in range(1, 8))
        points['method'] = 2
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            nodes = builder.write_tree(points, root)
            self.assertEqual(int(nodes[0][2][7].sum()), 200_000)
            leaves = np.fromfile(root/'leaves.bin', dtype=builder.RECORD)
            self.assertEqual(set(leaves['id']), set(points['id']))
            self.assertGreater(len(nodes), 100)
            self.assertLess(max(n[4] for n in nodes), 1025)


if __name__ == '__main__':
    unittest.main()
