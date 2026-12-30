#!/usr/bin/env python3
"""Index pinned RPP reconstructions by exact NASA site/drive, without stitching.

Only small metadata files are indexed. Heavy meshes are acquired individually by
mars_stereo_assets, never downloaded for the entire route.
"""
import concurrent.futures
import hashlib
import json
from pathlib import Path
import re

import requests
try:
    from .build_mars_stereo_site import REV, ROOT
    from .build_mars_surface_index import nearest
except ImportError:
    from build_mars_stereo_site import REV, ROOT
    from build_mars_surface_index import nearest

OUT = ROOT / 'datasets/mars_demo/stereo_corridor'
API = 'https://huggingface.co/api/datasets/ctate7163/rpp-rpv/tree/'
BASE = f'https://huggingface.co/datasets/ctate7163/rpp-rpv/resolve/{REV}/'


def small(url, path):
    if not path.exists():
        r = requests.get(url, timeout=40)
        r.raise_for_status()
        if len(r.content) > 2_000_000:
            raise ValueError('Metadata exceeds budget')
        path.write_bytes(r.content)
    return json.loads(path.read_text())


def build():
    raw = OUT / 'sources'
    raw.mkdir(parents=True, exist_ok=True)
    roots = small(API + REV + '?recursive=false&limit=1000', raw / 'rpp-root.json')
    candidates = {}
    for entry in roots:
        name = entry['path']
        match = re.fullmatch(r'Sol(\d+)_S(\d+)D(\d+)(?:_Z\d+)?', name)
        if not match:
            continue
        sol, site, drive = map(int, match.groups())
        key = (site, drive)
        # One reconstruction per physical station; prefer the colour Mastcam-Z.
        if key not in candidates or '_Z' in name:
            candidates[key] = (name, sol)
    missions = json.loads((OUT.parent / 'journeys/journeys.json').read_text())
    mission = next(m for m in missions['missions'] if m['id'] == 'perseverance')
    waypoints = {w['rmc']: w for w in mission['waypoints']}

    def station(item):
        (site, drive), (name, sol) = item
        rmc = f'{site}_{drive}'
        waypoint = waypoints.get(rmc)
        if waypoint is None:
            return None  # Do not silently substitute a nearby sol or station.
        tree = small(API + REV + '/' + name + '?recursive=true&limit=1000', raw / (name + '-tree.json'))
        record = small(BASE + name + '/record/station.json', raw / (name + '-station.json'))
        ods = small(BASE + name + '/record/ods.json', raw / (name + '-ods.json'))
        if (record['site'], record['drive']) != (site, drive):
            raise ValueError('Station identity mismatch: ' + name)
        assets = {}
        for short, section in [(name + '_station_mesh.glb', 'viewer'), (name + '_360_3DTD.jpg', 'viewer'), ('station.json', 'record'), ('ods.json', 'record'), ('tone_levels.json', 'record')]:
            path = f'{name}/{section}/{short}'
            entry = next((e for e in tree if e['path'] == path), None)
            if entry is None:
                return None
            asset = dict(path=path, size=entry['size'], sha256=entry.get('lfs', {}).get('oid'))
            if not asset['sha256']:
                # Git blobs have a different hash algorithm; pin the actual bytes.
                p = raw / (name + '-' + short)
                small(BASE + path, p)
                asset['sha256'] = hashlib.sha256(p.read_bytes()).hexdigest()
            assets[short] = asset
        route = nearest(mission, waypoint['coordinates'][:2], waypoint['sol'])
        return dict(id=name, sol=sol, rmc=rmc, waypoint_sol=waypoint['sol'],
                    lon_lat=waypoint['coordinates'][:2], heading_deg=waypoint['heading_deg'],
                    route=route, source_radius_m=ods['station_mesh']['radius_m'],
                    colour='Mastcam-Z RGB' if '_Z' in name else 'Navcam source RGB mosaic',
                    assets=assets, frame_count=record['n_images'])

    with concurrent.futures.ThreadPoolExecutor(max_workers=4) as pool:
        sites = [s for s in pool.map(station, candidates.items()) if s]
    sites.sort(key=lambda s: (s['route']['distance_m'], s['sol']))
    for i, site in enumerate(sites):
        nxt = sites[i + 1] if i + 1 < len(sites) else None
        site['next_id'] = nxt['id'] if nxt else None
        site['next_station_distance_m'] = max(0, nxt['route']['distance_m'] - site['route']['distance_m']) if nxt else None
        site['connection'] = 'unregistered_gap' if nxt else 'end_of_index'
    result = dict(format='starmaps.mars-stereo-corridor.v1', revision=REV,
                  mission='perseverance', sites=sites,
                  source_url='https://huggingface.co/datasets/ctate7163/rpp-rpv',
                  route_source=mission['source'],
                  registration='Exact NASA waypoint RMC association only. Local ENU meshes are not jointly registered; no cross-site collision or seamless handover is inferred.',
                  policy='Drive only on retained stereo triangles. Holes, occlusions and intervals between stations are gaps. Stop at unsupported ground; moving to another station is an explicit transfer, not a simulated drive.',
                  cache_budget_bytes=512_000_000,
                  credit='Images NASA/JPL-Caltech/MSSS/ASU; reconstruction Christian Tate / RPP, CC BY 4.0')
    (OUT / 'index.json').write_text(json.dumps(result, indent=2) + '\n')
    print(json.dumps(dict(sites=len(sites), first=sites[0]['id'], last=sites[-1]['id'], route_span_m=sites[-1]['route']['distance_m']-sites[0]['route']['distance_m'])))
    return result


if __name__ == '__main__':
    build()
