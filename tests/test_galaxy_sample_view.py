"""Native viewer default, balanced prefixes and zoom/selection regression checks."""
import json
from pathlib import Path
import shutil
import subprocess
import tempfile
import unittest
from unittest.mock import patch

from starmaps import gaia_structure as s
from starmaps.hipparcos_download import file_sha256
from test_structure_import import HoldsTap

ROOT = Path(__file__).resolve().parents[1]


def make_model(root):
    parts = [dict(id=f'cell-{i:02d}-shell-{5+i:02d}',cell=i,healpix_nested_level=2,
        source_id_lo=i*2**55,source_id_hi=(i+1)*2**55,
        distance_lo_pc=10000 if i==0 else 16000,distance_hi_pc=16000 if i==0 else 25000) for i in range(2)]
    with patch.object(s,'strata',lambda:iter(parts)):
        s.acquire(3,work=root/'work',output=root/'raw',reserve=0,client=HoldsTap(False),progress=lambda *a,**k:None)
    state_path=root/'work/state.json'
    state=json.loads(state_path.read_text());state.update(strata_count=1728,maximum_rows=1728*3)
    state_path.write_text(json.dumps(state))
    return root/'work'


@unittest.skipUnless(shutil.which('cargo'),'Rust toolchain required')
class GalaxySampleViewTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        subprocess.run(['cargo','build','--offline','--locked','-q','-p','starmaps-app'],cwd=ROOT,check=True)

    def run_view(self,root,work,scale,extra=()):
        dest=root/'audit.jsonaudit'
        result=subprocess.run([str(ROOT/'target/debug/starmaps-app'),'--catalogue','galaxy-preview',
            '--structure-work-dir',str(work),'--collection',str(root/'no-nearby-core-collection.json'),
            '--view-scale',str(scale),'--audit',str(dest),*extra],cwd=ROOT,capture_output=True,text=True)
        self.assertEqual(result.returncode,0,result.stderr)
        return json.loads(dest.read_text())

    def test_default_is_sample_only_and_has_no_nearby_catalogue_dependency(self):
        with tempfile.TemporaryDirectory() as d:
            root=Path(d);work=make_model(root)
            report=self.run_view(root,work,30000)
            self.assertIsNone(report['galaxy_layers'])
            self.assertEqual(report['galaxy_display']['selected_core_rows'],0)
            from starmaps.acquisition_budget import policy
            self.assertEqual(report['galaxy_display']['per_stratum_cap'],policy().get('viewer_sample_per_stratum',8))
            self.assertEqual(report['galaxy_display']['selected_model_rows'],6)
            self.assertEqual(report['requested_scene']['rows'],6)

    def test_balanced_selection_is_constant_across_galactic_centre_zoom_and_preserves_sources(self):
        with tempfile.TemporaryDirectory() as d:
            root=Path(d);work=make_model(root)
            before={str(p.relative_to(work)):file_sha256(p) for p in work.rglob('*') if p.is_file()}
            first=self.run_view(root,work,30000,['--sample-per-stratum','1'])
            self.assertEqual(first['requested_scene']['rows'],2)
            self.assertEqual(first['galaxy_display']['represented_model_strata'],2)
            for entry in first['galaxy_display']['strata']:
                self.assertEqual((entry['selected_rows'],entry['acquired_rows']),(1,3))
                self.assertEqual(entry['native_population_weight'],1)
                self.assertEqual(entry['display_population_weight'],3)
            for scale in [8201,8200,8199,100,2,1,.01]:
                v=self.run_view(root,work,scale,['--sample-per-stratum','1'])
                self.assertEqual(v['requested_scene']['ids'],first['requested_scene']['ids'])
                self.assertEqual(v['view_scale_pc'],scale)
                self.assertEqual(v['orbit_pivot_icrs_pc'],first['orbit_pivot_icrs_pc'])
            self.assertEqual(before,{str(p.relative_to(work)):file_sha256(p) for p in work.rglob('*') if p.is_file()})

    def test_density_overlay_is_opt_in_preserves_stars_and_old_density_command_aliases_it(self):
        with tempfile.TemporaryDirectory() as d:
            root=Path(d);work=make_model(root)
            plain=self.run_view(root,work,30000)
            self.assertEqual(plain['galaxy_mode'],'stars')
            self.assertFalse(plain['density_overlay']['enabled'])
            overlay=self.run_view(root,work,30000,['--density-overlay'])
            alias=self.run_view(root,work,30000,['--galaxy-mode','density'])
            for value in [overlay,alias]:
                self.assertEqual(value['galaxy_mode'],'stars')
                self.assertEqual(value['requested_scene']['ids'],plain['requested_scene']['ids'])
                layer=value['density_overlay']
                self.assertTrue(layer['enabled'] and layer['stars_drawn_above'])
                self.assertFalse(layer['coverage_overlay'])
                self.assertEqual(layer['opacity'],.12)
                self.assertEqual(layer['projection'],'star_camera_perspective')
                self.assertEqual(layer['map']['input_records'],6)
            bad=subprocess.run([str(ROOT/'target/debug/starmaps-app'),'--density-opacity','1'],
                               cwd=ROOT,capture_output=True,text=True)
            self.assertNotEqual(bad.returncode,0)
            self.assertIn('0.02..0.25',bad.stderr)


if __name__=='__main__':unittest.main()
