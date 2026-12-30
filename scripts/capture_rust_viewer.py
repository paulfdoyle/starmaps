#!/usr/bin/env python3
"""Capture the real Metal/wgpu window for each catalogue/view combination."""
import json
from pathlib import Path
import subprocess
import sys

ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT/'src'))
from starmaps.hipparcos_download import file_sha256


def main():
    output=ROOT/'assets/images/generated/rust-viewer'
    output.mkdir(parents=True,exist_ok=True)
    protected=[ROOT/'data/processed/updated_merged_star_exo_data.json',ROOT/'data/processed/catalogue_sources.json',ROOT/'data/raw/heasarc_bsc5p.tdat.gz']
    before={str(p.relative_to(ROOT)):file_sha256(p) for p in protected}
    frames=[]
    for source,sky_count,external_count in [('legacy',8390,3441),('hipparcos-1997',8870,16806),('gaia-dr4',11848,190782)]:
        for view,expected in [('sky',sky_count),('external',external_count)]:
            path=output/f'{source}-{view}.png'
            subprocess.run([str(ROOT/'target/release/starmaps-app'),'--catalogue',source,'--view',view,'--no-vbs',
                            '--radius','100','--smoke-screenshot',str(path)],check=True,cwd=ROOT,timeout=60)
            report=json.loads(path.with_suffix('.json').read_text())
            assert report['scene_records']==report['eligible']==expected
            assert report['on_screen_glyphs']>0
            assert len([n for n in report['colour_histogram'] if n>0])==7
            frames.append({**report,'image':str(path.relative_to(ROOT))})
    assert before=={str(p.relative_to(ROOT)):file_sha256(p) for p in protected}
    (output/'report.json').write_text(json.dumps({'status':'captured_six_real_rust_gpu_windows',
        'frames':frames,'unchanged_inputs':before,'limits':'Separate native invocations; does not automate every interactive gesture.'},indent=2)+'\n')
    print(output/'report.json')


if __name__=='__main__':main()
