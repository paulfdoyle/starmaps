"""Verify dwarf identities, real imagery, and parent-centred Horizons orbits."""
import hashlib
import json
import math
import unittest
from pathlib import Path
ROOT=Path(__file__).resolve().parents[2]/'datasets/galaxy_atlas'
class DwarfPlanetTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):cls.bodies=json.loads((ROOT/'solar-system.json').read_text())['star']['planetary_system'][8:]
    def test_exact_targets_and_charon_parent(self):
        expected={'Pluto':('999',1188.3),'Ceres':('1;',469.7),'Eris':('136199;',1163),'Haumea':('136108;',(1061*844*514)**(1/3)),'Makemake':('136472;',714)}
        self.assertEqual(len(self.bodies),5)
        for p in self.bodies:
            command,radius=expected[p['name']];self.assertEqual(p['state_source']['target_designation'],command);self.assertEqual(p['state_source']['center_id'],10);self.assertAlmostEqual(p['radius_earth']['value']*6378.1,radius);self.assertEqual(p['solar_orbit']['epoch_days'],9855.5)
            raw=json.loads((ROOT/p['state_source']['raw_file']).read_text())['result'];self.assertIn(p['name'],raw.split('Target body name:')[1].splitlines()[0])
            # Radius always lies between perihelion and aphelion; Ceres is not Mercury's barycentre.
            a,e=p['solar_orbit']['elements'][:2];distance=math.hypot(*p['states'][0][1:4]);self.assertTrue(a*(1-e)<=distance<=a*(1+e))
        charon=self.bodies[0]['moons'][0];self.assertEqual(charon['name'],'Charon');self.assertEqual(charon['state_source']['center_id'],999);self.assertAlmostEqual(charon['radius_earth']['value']*6378.1,606);self.assertTrue(19000<math.hypot(*charon['states'][0][1:4])*149597870.7<20000)
    def test_observations_are_not_fabricated_surface_maps(self):
        for p in self.bodies+[self.bodies[0]['moons'][0]]:
            if p['name'] in ['Pluto','Charon','Ceres']:self.assertIn('texture',p);image=p['texture']
            else:self.assertNotIn('texture',p);image=p['observation'];self.assertIn('unresolved',image['note'])
            self.assertEqual(hashlib.sha256((ROOT/image['path']).read_bytes()).hexdigest(),image['sha256']);self.assertTrue(image['source_page'].startswith('https://'));self.assertTrue(image['credit'])
if __name__=='__main__':unittest.main()
