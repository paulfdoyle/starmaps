#!/usr/bin/env python3
"""Exercise native GPU auto-refresh and rejection/retry using an isolated tiny fixture."""
import json
import argparse
from pathlib import Path
import queue
import subprocess
import sys
import tempfile
import threading
import time

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT), str(ROOT/'src'), str(ROOT/'tests')]
from test_structure_import import fixture
from starmaps.gaia_download import save_json
from starmaps.hipparcos_download import file_sha256


def main():
    parser=argparse.ArgumentParser(description=__doc__);parser.add_argument('--with-nearby-core',action='store_true');parser.add_argument('--density',action='store_true');parser.add_argument('--overlay',action='store_true');args=parser.parse_args()
    output = ROOT/'data/processed/galaxy_preview_verification'/('autorefresh-overlay' if args.overlay else 'autorefresh-density' if args.density else 'autorefresh-combined' if args.with_nearby_core else 'autorefresh')
    output.mkdir(parents=True, exist_ok=True)
    fixtures = ROOT/'data/raw/fixtures'; fixtures.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(dir=fixtures, prefix='auto-refresh-') as d:
        root = Path(d); work = root/'work'; full = fixture(work, root/'raw', holds=False)
        initial = {**full, 'partitions':full['partitions'][:1], 'completed_rows':2, 'completed_strata':1}
        save_json(work/'state.json', initial)
        selected = '9007199254740993'
        extra=[];core_file=None;parked_core=None
        core_rows=0
        if args.with_nearby_core:
            from test_galaxy_core_layer import make_core_collection, CORE_ID
            collection=make_core_collection(root/'core-source');extra=['--collection',str(collection),'--include-nearby-core']
            selected=str(CORE_ID);core_rows=1
            registry=json.loads(collection.read_text());core_file=Path(registry['sources']['gaia-dr4']['cache'])/'stars.arrow'
            parked_core=core_file.with_suffix('.temporarily-unavailable')
        initial_rows=2+core_rows;final_rows=4+core_rows
        changed = work/(full['partitions'][1]['id']+'-ap.parquet')
        original = changed.read_bytes()
        protected = {str(p.relative_to(root)):file_sha256(p) for p in root.rglob('*')
                     if p.is_file() and p != work/'state.json'}
        image = output/'automatic-update.png'
        command = [str(ROOT/'target/release/starmaps-app'),'--catalogue','galaxy-preview',*extra,*([] if args.with_nearby_core else ['--no-nearby-core']),
                   *(['--galaxy-mode','density-map'] if args.density else []),*(['--density-overlay'] if args.overlay else []),'--structure-work-dir',str(work),'--radius','50000','--inspect-id',selected,
                   '--download-progress','--smoke-screenshot',str(image),'--smoke-wait-for-rows',str(final_rows)]
        process = subprocess.Popen(command, cwd=ROOT, stdin=subprocess.DEVNULL,
                                   stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True)
        lines = queue.Queue()
        def read_output():
            for line in process.stdout: lines.put(line)
        reader = threading.Thread(target=read_output, daemon=True); reader.start()
        log = []; published = False; rejected = False; deadline = time.monotonic()+100
        try:
            while process.poll() is None and time.monotonic() < deadline:
                try: line = lines.get(timeout=.5)
                except queue.Empty: continue
                log.append(line); print(line.rstrip(), flush=True)
                if f'Loaded galaxy-preview: {initial_rows} sources' in line and not published:
                    # Reject the new version first; the old verified scene must survive.
                    if core_file: core_file.rename(parked_core) # Refresh must reuse the already verified Arc.
                    changed.write_bytes(b'intentionally corrupt isolated test fixture')
                    save_json(work/'state.json', full); published = True
                if 'Load failed, retaining galaxy-preview' in line and not rejected:
                    changed.write_bytes(original); rejected = True
            process.wait(timeout=3)
            if process.returncode: raise RuntimeError('Native viewer failed: '+''.join(log))
            assert published and rejected, 'Did not exercise both growth and rejected import'
            report = json.loads(image.with_suffix('.json').read_text())
            assert report['automatic_refreshes'] == 1 and report['automatic_refresh_failures'] == 1
            if core_file: parked_core.rename(core_file)
            assert report['retained_rows_on_error'] == initial_rows
            assert report['catalogue'] == 'galaxy-preview' and report['scene_records'] == final_rows
            assert report['radius_pc'] == 50000 and report['selected_id'] == selected
            assert report['download_progress']['rows'] == 4 and len(report['download_progress']['strata']) == 2
            assert report['download_grid_open'] and report['download_progress_error'] == ''
            if args.density:
                assert report['galaxy_density']['map']['input_records']==4
                assert report['galaxy_density']['map']['accounted_strata']==2
                assert report['galaxy_density']['map']['fingerprint']==report['galaxy']['input_sha256']
            if args.overlay:
                layer=report['density_overlay']
                assert layer['enabled'] and layer['ready'] and layer['stars_drawn_above']
                assert layer['map']['input_records']==4
                assert layer['map']['fingerprint']==report['galaxy']['input_sha256']
                assert report['on_screen_glyphs']>0
            assert protected == {str(p.relative_to(root)):file_sha256(p) for p in root.rglob('*')
                                 if p.is_file() and p != work/'state.json'}, 'Refresh wrote native data or cache copies'
            result = {'status':'verified_native_automatic_update_and_rejection_recovery',
                      'fixture':'isolated synthetic model checkpoint grows 2 to 4; optional one-source nearby core; no remote queries',
                      'core_reused_while_original_file_unavailable':args.with_nearby_core,
                      'density_mode':args.density,'overlay_mode':args.overlay,
                      'automatic_refreshes':report['automatic_refreshes'],
                      'rejected_imports_retaining_previous_scene':report['automatic_refresh_failures'],
                      'selected_star_and_50000pc_radius_preserved':True,
                      'checkpoint_progress_and_grid_verified':True,
                      'extra_cache_or_native_writes':0, 'frame':str(image)}
            (output/'report.json').write_text(json.dumps(result, indent=2)+'\n')
            (output/'viewer.log').write_text(''.join(log))
            print(json.dumps(result, indent=2))
        finally:
            if parked_core and parked_core.exists(): parked_core.rename(core_file)
            if process.poll() is None:
                process.terminate(); process.wait(timeout=5)


if __name__ == '__main__': main()
