"""Verify satellite target identity, reference frames and honest source imagery."""
import hashlib
import json
import math
import unittest
from pathlib import Path
ROOT=Path(__file__).resolve().parents[2]/'datasets/galaxy_atlas'
class MissingMoonTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.extra=json.loads((ROOT/'moon-additions.json').read_text())['additions']
        cls.system=json.loads((ROOT/'solar-system.json').read_text())['star']['planetary_system']
    def test_exact_parent_targets_physical_axes_and_cached_window(self):
        expected={'Hyperion':(607,699,135.),'Styx':(905,999,5.2),'Nix':(902,999,18.),'Kerberos':(904,999,6.),'Hydra':(903,999,18.5)}
        for parent,moons in self.extra.items():
            for m in moons:
                target,center,radius=expected[m['name']];s=m['state_source'];self.assertEqual((s['target_id'],s['center_id']),(target,center));self.assertEqual(m['host_name'],parent);self.assertAlmostEqual(m['radius_earth']['value']*6378.1,radius);self.assertEqual([m['states'][0][0],m['states'][-1][0]],[9855.5,9885.5]);self.assertEqual(len(m['states']),721)
                self.assertEqual(hashlib.sha256((ROOT/s['raw_file']).read_bytes()).hexdigest(),s['sha256']);self.assertFalse(m['tidal_lock']);self.assertGreater(max(m['shape_axes_km'])/min(m['shape_axes_km']),1.4);self.assertNotIn('texture',m);self.assertTrue(m['shape_reference'].startswith('https://'))
                if parent=='Pluto':
                    self.assertEqual(m['orbit_source']['center_id'],9);self.assertEqual(m['orbit_center_source']['center_id'],999);self.assertEqual(m['orbit_center_source']['target_id'],9)
                    self.assertEqual(len(m['orbit_center_states']),721)
                    a,e=m['solar_orbit']['elements'][:2];bary=[v-c for v,c in zip(m['states'][0][1:4],m['orbit_center_states'][0][1:4])]
                    self.assertTrue(a*(1-e)-1e-12<=math.hypot(*bary)<=a*(1+e)+1e-12)
                    self.assertTrue(19<m['period_days']['value']<40)
                image=m['observation'];self.assertEqual(hashlib.sha256((ROOT/image['path']).read_bytes()).hexdigest(),image['sha256'])
    def test_full_pluto_and_eight_saturn_moons_survive_offline_rebuild(self):
        from build_solar_system import build
        self.assertEqual(build()['star']['planetary_system'],self.system)
        parents={p['name']:p for p in self.system}
        self.assertEqual([m['name']for m in parents['Pluto']['moons']],['Charon','Styx','Nix','Kerberos','Hydra'])
        self.assertEqual(len(parents['Saturn']['moons']),17);self.assertEqual(parents['Saturn']['moons'][7]['name'],'Hyperion')
        for p in [parents['Saturn'],parents['Pluto']]:self.assertEqual(len({m['name']for m in p['moons']}),len(p['moons']))
if __name__=='__main__':unittest.main()
