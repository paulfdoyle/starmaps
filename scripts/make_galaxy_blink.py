#!/usr/bin/env python3
"""Sequence the matched galaxy previews without changing any frame pixels.

.venv/bin/python scripts/make_galaxy_blink.py
Writes a lossless animated PNG and a self-contained HTML blink viewer. Never
launches or controls Starmaps, and never reads or changes its installed bundle.
"""
import argparse
import base64
import hashlib
import json
from pathlib import Path

from PIL import Image

ROOT = Path(__file__).resolve().parents[1]
DEFAULT = ROOT / 'datasets/performance/unified-galaxies/region-previews'


def build(directory, duration, readable=False, common_distance=False):
    readable = readable or common_distance
    frames, records, sources = [], [], []
    fixed = None
    for key, label in [('hecate', 'HECATE'), ('ned', 'NED-LVS'), ('glade', 'GLADE+')]:
        suffix = ('common-distance-readable' if common_distance else
                  'readable-comparison' if readable else 'fixed-brightness-monochrome')
        stem = directory / f'great-attractor-{key}-{suffix}'
        metadata = json.loads(stem.with_suffix('.json').read_text())
        view, brightness = metadata['map'], metadata['brightness']
        controls = {k: view[k] for k in ['camera_rows', 'target_mpc', 'view_scale_mpc',
                                       'plot_rect', 'generation', 'local_volume']}
        controls['brightness'] = {k: brightness[k] for k in
                                 ['mode', 'reference_galaxies_per_pixel', 'opacity', 'transfer', 'colours']}
        controls['marker_pixels'] = brightness.get('marker_pixels', 1)
        if common_distance:
            controls['distance_policy'] = metadata['distance_policy']
        if fixed is None:
            fixed = controls
        assert controls == fixed, f'Comparison settings differ: {label}'
        assert brightness['colours']['mode'] == 'single_colour'
        path = stem.with_suffix('.png')
        raw = path.read_bytes()
        with Image.open(path) as image:
            frames.append(image.convert('RGBA').copy())
        records.append(dict(dataset=label, path=str(path), sha256=hashlib.sha256(raw).hexdigest(),
                            entries=view['scene']['represented_entries']))
        sources.append(dict(label=label, entries=view['scene']['represented_entries'],
                            image='data:image/png;base64,'+base64.b64encode(raw).decode('ascii')))
    assert len({im.size for im in frames}) == 1
    basename = ('great-attractor-blink-common-distance' if common_distance else
                'great-attractor-blink-readable' if readable else 'great-attractor-blink')
    animation = directory / f'{basename}.png'
    frames[0].save(animation, format='PNG', save_all=True, append_images=frames[1:],
                   duration=duration, loop=0, disposal=0, blend=0, optimize=False)
    with Image.open(animation) as result:
        assert result.n_frames == len(frames)
        for i, original in enumerate(frames):
            result.seek(i)
            assert result.convert('RGBA').tobytes() == original.tobytes(), f'Frame pixels changed: {i}'
            assert result.info['duration'] == duration
    report = dict(format='starmaps.galaxy-blink.v1', frame_order=[r['dataset'] for r in records],
                  duration_ms=duration, loop='forever', frame_pixels='Exact RGBA match to all input PNGs',
                  fixed_settings=fixed, sources=records,
                  scope='Lossless sequencing of existing offscreen renders; installed app untouched')
    (directory / f'{basename}.json').write_text(json.dumps(report, indent=2)+'\n')
    note = ('Bright, enlarged 3-pixel markers for visibility; these are display markers, not physical galaxy sizes.'
            if readable else 'Original frame pixels preserved.')
    distance_note = ('Explicitly linked galaxies use one fixed position and distance chosen from the combined data, '
                     'before applying the region boundary. Only catalogue membership changes. '
                     'Unmatched entries retain their available distance; some may be unrecognised duplicates. '
                     'A catalogue can be represented using a linked distance from another catalogue.'
                     if common_distance else 'Each catalogue retains its own distance measurements.')
    html = (HTML.replace('__SOURCES__', json.dumps(sources)).replace('__DURATION__', str(duration))
            .replace('__VISIBILITY__', note).replace('__DISTANCE__', distance_note))
    (directory / f'{basename}.html').write_text(html)
    print(json.dumps(dict(animation=str(animation), viewer=str(directory/f'{basename}.html'),
                          duration_ms=duration, verified_frames=len(frames)), indent=2))


HTML = '''<!doctype html>
<html lang="en"><meta charset="utf-8"><meta name="viewport" content="width=device-width, initial-scale=1">
<title>Great Attractor · blink comparison</title>
<style>
body{margin:0;background:#060a10;color:#d9e0e9;font:16px system-ui,sans-serif}
main{max-width:1600px;margin:auto;padding:16px}h1{font-size:22px;margin:0 0 6px}
p{color:#aab8ca;margin:6px 0 12px}.controls{display:flex;align-items:center;gap:10px;flex-wrap:wrap;margin:12px 0}
button{background:#1b2b3c;color:inherit;border:1px solid #53677e;border-radius:5px;padding:8px 14px;cursor:pointer}
button[aria-pressed=true]{background:#20576b;border-color:#76d3e6}label{display:flex;gap:8px;align-items:center}
#name{font-size:22px;min-width:240px;font-weight:600}#stage{display:grid;background:#060a10}
#stage img{grid-area:1/1;width:100%;height:auto;visibility:hidden}#stage img.active{visibility:visible}
</style>
<main><h1>Great Attractor · catalogue blink comparison</h1>
<p>Fixed camera, centre, 32 Mpc view radius, viewport, colour and brightness scale across all datasets. __VISIBILITY__</p>
<div class="controls"><button id="previous" aria-label="Previous dataset">←</button><button id="play" aria-pressed="true">Pause</button><button id="next" aria-label="Next dataset">→</button>
<label>Seconds per view <input id="speed" type="range" min="0.25" max="3" step="0.25"><output id="seconds"></output></label></div>
<div class="controls" id="datasets"></div><div class="controls"><span id="name"></span><span id="count"></span></div>
<div id="stage" aria-label="Blinking dataset comparison"></div>
<p>__DISTANCE__ Brightness represents counts per pixel, using the same reference of 3 entries per pixel. Space pauses; arrow keys step between views.</p>
</main><script>
const sources=__SOURCES__;let delay=__DURATION__,current=0,playing=true,timer;
const stage=document.getElementById('stage'),tabs=document.getElementById('datasets');
const images=sources.map((s,i)=>{const image=new Image();image.src=s.image;image.alt=s.label+' Great Attractor view';stage.appendChild(image);const button=document.createElement('button');button.textContent=s.label;button.onclick=()=>{playing=false;show(i)};tabs.appendChild(button);return image});
function schedule(){clearTimeout(timer);if(playing&&!document.hidden)timer=setTimeout(()=>show(current+1),delay)}
function show(index){current=(index+sources.length)%sources.length;images.forEach((im,i)=>im.classList.toggle('active',i===current));[...tabs.children].forEach((b,i)=>b.setAttribute('aria-pressed',String(i===current)));document.getElementById('name').textContent=sources[current].label;document.getElementById('count').textContent=sources[current].entries.toLocaleString()+' entries in view';const p=document.getElementById('play');p.textContent=playing?'Pause':'Play';p.setAttribute('aria-pressed',String(playing));schedule()}
document.getElementById('play').onclick=()=>{playing=!playing;show(current)};
function step(delta){playing=false;show(current+delta)}document.getElementById('previous').onclick=()=>step(-1);document.getElementById('next').onclick=()=>step(1);
const speed=document.getElementById('speed');speed.value=delay/1000;function updateSpeed(){delay=Number(speed.value)*1000;document.getElementById('seconds').textContent=speed.value+' s';schedule()}speed.oninput=updateSpeed;
document.addEventListener('keydown',e=>{if(e.target instanceof HTMLInputElement)return;if(e.code==='Space'){e.preventDefault();playing=!playing;show(current)}if(e.code==='ArrowLeft')step(-1);if(e.code==='ArrowRight')step(1)});
document.addEventListener('visibilitychange',schedule);Promise.all(images.map(im=>im.decode())).then(()=>{updateSpeed();show(0)});
</script></html>'''


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--directory', type=Path, default=DEFAULT)
    parser.add_argument('--duration-ms', type=int, default=1000)
    parser.add_argument('--readable', action='store_true', help='Use the brighter, shared three-pixel marker renders')
    parser.add_argument('--common-distance', action='store_true', help='Use the shared-distance coverage renders (implies --readable)')
    args = parser.parse_args()
    if not 100 <= args.duration_ms <= 10_000:
        parser.error('duration must be between 100 and 10000 milliseconds')
    build(args.directory.resolve(), args.duration_ms, args.readable, args.common_distance)
