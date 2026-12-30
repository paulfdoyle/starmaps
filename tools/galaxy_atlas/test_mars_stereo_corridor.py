"""Verify real source association, sparse coverage and the bounded loader."""
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

import numpy as np
from tools.galaxy_atlas import mars_stereo_assets as cache
from tools.galaxy_atlas.test_mars_stereo import mesh

ROOT=Path(__file__).resolve().parents[2]/'datasets/mars_demo'


class CorridorTests(unittest.TestCase):
    def test_exact_station_associations_and_explicit_gaps(self):
        index=json.loads((ROOT/'stereo_corridor/index.json').read_text())
        mission=json.loads((ROOT/'journeys/journeys.json').read_text())['missions'][0]
        waypoints={w['rmc']:w for w in mission['waypoints']}
        self.assertGreaterEqual(len(index['sites']),10)
        self.assertGreater(index['sites'][-1]['route']['distance_m'],12500)
        self.assertEqual(len({s['rmc'] for s in index['sites']}),len(index['sites']))
        for i,s in enumerate(index['sites']):
            self.assertEqual(s['lon_lat'],waypoints[s['rmc']]['coordinates'][:2])
            self.assertIn(s['source_radius_m'],[10,20])
            for a in s['assets'].values():
                self.assertEqual(len(a['sha256']),64)
                self.assertLess(a['size'],70_000_000)
                self.assertTrue(a['path'].startswith(s['id']+'/'))
            self.assertEqual(s['connection'],'unregistered_gap' if i<len(index['sites'])-1 else 'end_of_index')

    def test_new_reconstructions_preserve_sparse_measured_ground(self):
        for name in ['Sol0052_S003D2046','Sol0072_S003D2346']:
            folder=ROOT/'stereo_corridor/sites'/name
            if not (folder/'manifest.json').exists():
                continue  # These are bounded, evictable on-demand cache entries.
            m=cache.cached(folder)
            self.assertIsNotNone(m)
            self.assertEqual(m['source_item'],name)
            self.assertTrue(m['corridor_site'])
            self.assertEqual(m['station_association']['id'],name)
            self.assertNotIn('rock_drive_demo',m)
            self.assertGreater(m['terrain_cleanup']['retained_faces'],200000)
            self.assertGreater(m['terrain_cleanup']['removed_faces'],0)
            v,f=mesh(folder/m['mesh']['path'])
            self.assertTrue(np.all(v[f,2]<-1))
            mask=np.fromfile(folder/'coverage.u8','u1').reshape(m['grid_shape'])
            self.assertGreater(mask.mean(),.2)
            self.assertLess(mask.mean(),.55)
            self.assertEqual(int(mask[0,0]),0)
            self.assertGreater(m['provenance']['collision_surface_m2'],500)

    def test_unknown_station_cannot_trigger_acquisition(self):
        with patch.object(cache.POOL,'submit') as submit:
            for name in ['../../stereo','https://example.com/mesh.glb','Sol9999_S999D9999']:
                with self.assertRaises(KeyError):
                    cache.request_site(ROOT/'stereo_corridor',name)
            submit.assert_not_called()

    def test_cache_trims_old_sites_and_preserves_selected(self):
        with tempfile.TemporaryDirectory() as temp:
            root=Path(temp)
            for name in ['old','new','selected']:
                p=root/name;p.mkdir();(p/'terrain.mesh').write_bytes(b'x'*100)
            total=cache.trim(root,{'selected'},budget=100)
            self.assertEqual(total,100)
            self.assertEqual([p.name for p in root.iterdir()],['selected'])

    def test_busy_loader_does_not_queue_an_entire_route(self):
        class Pending:
            def done(self):return False
        with patch.object(cache,'JOB',('previous',Pending())),patch.object(cache,'cached',return_value=None),patch.object(cache.POOL,'submit') as submit:
            result=cache.request_site(ROOT/'stereo_corridor','Sol0052_S003D2046')
            self.assertTrue(result['loading']);self.assertEqual(result['active_id'],'previous')
            submit.assert_not_called()


if __name__=='__main__':unittest.main()
