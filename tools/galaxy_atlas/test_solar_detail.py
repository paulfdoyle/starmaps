import csv
import hashlib
import io
import json
import math
import unittest
from pathlib import Path
ROOT=Path(__file__).resolve().parents[2]/'datasets/galaxy_atlas'
class SolarDetailTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):cls.data=json.loads((ROOT/'solar-system.json').read_text())
    def test_exact_horizons_id_centres_and_dated_state_endpoints(self):
        d=self.data;self.assertEqual(d['epoch_days'],9855.5);self.assertEqual(d['valid_days'],[9855.5,9885.5]);self.assertEqual(len(d['spacecraft']),11)
        bodies=[p for p in d['star']['planetary_system']]+[m for p in d['star']['planetary_system'] for m in p['moons']]
        for p in bodies:
            source=p['state_source'];raw=(ROOT/source['raw_file']).read_bytes();self.assertEqual(hashlib.sha256(raw).hexdigest(),source['sha256']);text=json.loads(raw)['result'];rows=list(csv.reader(io.StringIO(text.split('$$SOE')[1].split('$$EOE')[0].strip())))
            for i in [0,len(rows)//2,len(rows)-1]:self.assertEqual(p['states'][i],[float(rows[i][0])-2451545]+list(map(float,rows[i][2:8])))
            if p['host_name']!='Sun':self.assertEqual(source['center_id'],next(v['state_source']['target_id'] for v in bodies if v['name']==p['host_name']))
    def test_moon_maps_shapes_and_no_fabricated_radii(self):
        planets=self.data['star']['planetary_system'];moons=[m for p in planets for m in p['moons']];self.assertEqual(len(moons),35)
        for body in planets+moons:
            image=body.get('texture') or body['observation'];self.assertEqual(hashlib.sha256((ROOT/image['path']).read_bytes()).hexdigest(),image['sha256']);self.assertTrue(all(v>0 for v in body['shape_axes_km']));self.assertIn(body['radius_earth']['origin'],('published','shape_derived'))
        phobos=next(m for m in moons if m['name']=='Phobos');self.assertEqual(phobos['shape_axes_km'],[13,11.4,9.1]);self.assertGreater(phobos['shape_axes_km'][0]/phobos['shape_axes_km'][2],1.4)
        titan=next(m for m in moons if m['name']=='Titan');self.assertIn('near-infrared',titan['texture']['note']);self.assertEqual(len(titan['texture']['uv_rect']),4)
    def test_spacecraft_and_ring_belt_limits(self):
        craft={c['name']:c for c in self.data['spacecraft']};self.assertTrue(170<math.hypot(*craft['Voyager 1']['states'][0][1:4])<180);self.assertTrue(140<math.hypot(*craft['Voyager 2']['states'][0][1:4])<150)
        self.assertIn('Mars Odyssey',[p['name'] for p in self.data['unavailable_spacecraft']]);self.assertTrue(all('not live telemetry' in c['note'] for c in craft.values()))
        bands=self.data['rings']['bands_km'];self.assertFalse(any(a<=120000<=b for a,b,_ in bands));self.assertEqual([(b['inner_au'],b['outer_au'])for b in self.data['belts']],[(2.2,3.2),(30,50)]);self.assertIn('not individual',self.data['belt_note'])
if __name__=='__main__':unittest.main()
