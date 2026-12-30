#!/usr/bin/env python3
"""Register and build a bounded real PDS Navcam stereo site for an older rover.

Run with the repository .venv: -m tools.galaxy_atlas.build_mars_archive_stereo
    curiosity 22  /  spirit 16  /  opportunity 24
An explicit sol is required. At most twenty-four original stereo frames are acquired.
"""
import argparse
from collections import defaultdict
import json
from pathlib import Path
import re

import requests
from . import mars_pds_stereo as pds
from .build_mars_surface_index import nearest

ROOT = pds.ROOT/'datasets/mars_demo'


def build(mission, sol, index_only=False, product_index=None):
    if mission == 'curiosity':
        relative = f'msl/MSLNAV_1XXX/{"DATA_V1" if sol <= 1869 else "DATA"}/SOL{sol:05d}/'
    else:
        number = 2 if mission == 'spirit' else 1
        relative = f'mer/{mission}/mer{number}no_0xxx/data/sol{sol:04d}/rdr/'
    url = pds.BASE+relative
    cache = ROOT/'stereo_corridor/sources'/f'{mission}-sol{sol}-pds-list.json'
    if product_index:
        # A published product-ID list can locate observations when the large
        # NASA directory listing times out. All geometry/images still come
        # directly from NASA, with host, RMC and projection checked below.
        response=requests.get(product_index,timeout=(15,30));response.raise_for_status()
        if len(response.content)>1_000_000:raise ValueError('Oversized product-ID list')
        catalogue=response.json()
        if mission!='curiosity' or catalogue['sol']!=sol:raise ValueError('Wrong mission/sol product list')
        names=set()
        for frame in catalogue['frames']:
            name=frame['id']+'.IMG'
            if not re.fullmatch(r'NL[AB]_\d+RASLF\d{7}NCAM\d+M1.IMG',name):continue
            names.update((name,name.replace('RASLF','XYZLF')))
    elif not cache.exists():
        response=requests.get(url+'?output=json', timeout=(15,90));response.raise_for_status()
        if len(response.content)>5_000_000:raise ValueError('Oversized source listing')
        cache.write_bytes(response.content)
    if not product_index:
        listing=json.loads(cache.read_text())
        names={x['name'] for x in listing['leaves']}
    groups=defaultdict(list)
    for name in sorted(names):
        if mission=='curiosity':
            match=re.fullmatch(r'NL[AB]_\d+XYZLF(\d{7})NCAM\d+M1.IMG',name)
            photo=name.replace('XYZLF','RASLF')
        else:
            match=re.fullmatch(r'[12]n\d+xyl(.{4})p\d+l0m1.img',name)
            photo=name.replace('xyl','ffl')
            if photo not in names:photo=name.replace('xyl','rsl')
        if match and photo in names:groups[match[1]].append((name,photo))
    if not groups:raise ValueError('No matching linearized Navcam XYZ/photograph pairs')
    pairs=max(groups.values(),key=len)
    if len(pairs)>24:
        pairs=[pairs[round(i*(len(pairs)-1)/23)] for i in range(24)]
    frames=[dict(xyz=dict(url=url+a),image=dict(url=url+b)) for a,b in pairs]
    raw=pds.download(frames[0]['xyz']);label=pds.header(raw)
    rmc=[int(x) for x in pds.numbers(label,'ROVER_MOTION_COUNTER')[:2]]
    journeys=json.loads((ROOT/'journeys/journeys.json').read_text())
    m=next(m for m in journeys['missions'] if m['id']==mission)
    if mission=='curiosity':
        waypoint=next((w for w in m['waypoints'] if [w['site'],w['drive']]==rmc),None)
        if not waypoint:raise ValueError('Stereo RMC not found in the recorded waypoint catalogue')
        lonlat=waypoint['coordinates'][:2];route=nearest(m,lonlat,sol)
    else:
        # The PDS corrected traverse contains a record at this exact RMC. Its
        # terminal coordinate is the published station location, not a nearby sol.
        matches=[(i,s) for i,s in enumerate(m['segments']) if [s['site'],s['drive']]==rmc]
        if not matches:raise ValueError('Stereo RMC not found in the corrected PDS traverse')
        i,s=matches[-1];lonlat=s['coordinates'][-1][:2]
        route=dict(segment=i,offset_m=s['length_m'],distance_m=s['distance_start_m']+s['length_m'],route_offset_m=0,match='Exact site/drive in PDS corrected traverse; terminal station position')
    entry=dict(id=f'{mission}-sol{sol:04d}-s{rmc[0]}d{rmc[1]}',mission=mission,provider='pds_navcam_xyz',revision=pds.REVISION,sol=sol,waypoint_sol=sol,rmc=f'{rmc[0]}_{rmc[1]}',rmc_values=rmc,lon_lat=lonlat,route=route,source_radius_m=19,frames=frames,source_url=url,connection='unregistered_gap',frame_count=len(frames))
    if product_index:entry['product_id_discovery_url']=product_index
    folder=ROOT/'stereo_corridor/sites'/entry['id']
    # Avoid downloading the first measurement twice; it has already been checked.
    original=pds.download
    def download(asset):
        return raw if asset is frames[0]['xyz'] else original(asset)
    if not index_only:
        from .mars_stereo_assets import trim
        trim(ROOT/'stereo_corridor/sites', {entry['id']}, 312_000_000)
        pds.download=download
        try:manifest=pds.build(folder,entry)
        finally:pds.download=original
        manifest['corridor_processing_version']=1
        manifest['station_association']={k:entry[k] for k in ('id','rmc','route','waypoint_sol','connection')}
        temp=folder/'manifest.tmp';temp.write_text(json.dumps(manifest,indent=2)+'\n');temp.replace(folder/'manifest.json')
        for obsolete in ('terrain.mesh','terrain-render.mesh','sky.jpg'):
            if obsolete not in {manifest[k]['path'] for k in ('mesh','render_mesh','sky')}:(folder/obsolete).unlink(missing_ok=True)
        trim(ROOT/'stereo_corridor/sites', {entry['id']})
    entry['acquisition_policy']='Registered PDS image pairs; source hashes verified when pinned, otherwise recorded on first acquisition. Derived assets are checksum verified.'
    index_path=ROOT/'stereo_corridor/archive-index.json'
    index=json.loads(index_path.read_text()) if index_path.exists() else dict(format='starmaps.mars-stereo-corridor.v1',sites=[],coverage_policy='Sparse measured Navcam stereo patches. Labelled orbital terrain between patches; no automatic stops.')
    index['sites']=[s for s in index['sites'] if s['id']!=entry['id']]+[entry]
    index['sites'].sort(key=lambda s:(s['mission'],s['route']['distance_m']))
    temp=index_path.with_suffix('.tmp');temp.write_text(json.dumps(index,indent=2)+'\n');temp.replace(index_path)
    print('Registered',entry['id'],len(frames),'frames', 'for on-demand preparation' if index_only else str((folder/manifest['mesh']['path']).stat().st_size/1e6)+' MB mesh',flush=True)
    return entry


if __name__=='__main__':
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('mission',choices=['curiosity','spirit','opportunity']);parser.add_argument('sol',type=int)
    parser.add_argument('--index-only',action='store_true',help='Register the real stereo products and exact RMC; prepare the mesh on demand')
    parser.add_argument('--product-index',help='Published MSL observation-ID JSON; fetch original NASA XYZ/images, never its reconstructed or filled terrain')
    args=parser.parse_args();build(args.mission,args.sol,args.index_only,args.product_index)
