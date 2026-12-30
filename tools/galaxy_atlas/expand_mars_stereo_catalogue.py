"""Survey real stereo observations, prioritising route gaps and nearby drives.

Run: .venv/bin/python -m tools.galaxy_atlas.expand_mars_stereo_catalogue
Only listings, raw-image metadata and bounded PDS labels are fetched here.
Full XYZ/image products are prepared by the existing bounded terrain loader.
"""
from collections import defaultdict
from concurrent.futures import ThreadPoolExecutor
import json
import re

import requests
from . import mars_pds_stereo as pds
from .build_mars_surface_index import nearest
from .build_mars_stereo_corridor import small, API, BASE, REV

ROOT=pds.ROOT/'datasets/mars_demo'
OUT=ROOT/'stereo_corridor'
RAW=OUT/'sources'


def mer_counter(value):
    value=value.upper()
    if value.isdigit():return int(value)
    return 100+(ord(value[0])-ord('A'))*36+int(value[1],36)


def label(url):
    with requests.get(url,stream=True,timeout=(10,35),headers={'Range':'bytes=0-65535'}) as r:
        r.raise_for_status()
        raw=r.raw.read(65536)
    return pds.header(raw)


def station(mission,sol,names,source_url):
    groups=defaultdict(list)
    for name in sorted(names):
        if mission['id']=='curiosity':
            match=re.fullmatch(r'NL[AB]_\d+XYZLF(\d{3})(\d{4})NCAM\d+M1.IMG',name)
            if not match:continue
            rmc=tuple(map(int,match.groups()));photo=name.replace('XYZLF','RASLF')
        else:
            match=re.fullmatch(r'[12]n\d+xyl(.{2})(.{2})p\d+l0m1.img',name)
            if not match:continue
            rmc=tuple(mer_counter(v) for v in match.groups());photo=name.replace('xyl','rsl')
            if photo not in names:photo=name.replace('xyl','ffl')
        if photo in names:groups[rmc].append((name,photo))
    results=[]
    for rmc,pairs in groups.items():
        if len(pairs)<2:continue
        if mission['id']=='curiosity':
            waypoint=next((w for w in mission['waypoints'] if (w['site'],w['drive'])==rmc),None)
            if not waypoint:continue
            lonlat=waypoint['coordinates'][:2];route=nearest(mission,lonlat,sol)
        else:
            matches=[(i,s) for i,s in enumerate(mission['segments']) if (s['site'],s['drive'])==rmc]
            if not matches:continue
            i,s=matches[-1];lonlat=s['coordinates'][-1][:2]
            route=dict(segment=i,offset_m=s['length_m'],distance_m=s['distance_start_m']+s['length_m'],route_offset_m=0,match='Exact corrected PDS site/drive terminal coordinate')
        if len(pairs)>24:pairs=[pairs[round(i*(len(pairs)-1)/23)] for i in range(24)]
        frames=[dict(xyz=dict(url=source_url+a),image=dict(url=source_url+b)) for a,b in pairs]
        # Verify the original label rather than trusting a raw-image filename.
        try:
            h=label(frames[0]['xyz']['url'])
            if tuple(int(x) for x in pds.numbers(h,'ROVER_MOTION_COUNTER')[:2])!=rmc:continue
            if pds.field(pds.group(h,'GROUP','DERIVED_IMAGE_PARMS'),'REFERENCE_COORD_SYSTEM_NAME')!='SITE_FRAME':continue
            label(frames[0]['image']['url'])
        except (requests.RequestException,ValueError):continue
        results.append(dict(id=f'{mission["id"]}-sol{sol:04d}-s{rmc[0]}d{rmc[1]}',mission=mission['id'],provider='pds_navcam_xyz',revision=pds.REVISION,sol=sol,waypoint_sol=sol,rmc=f'{rmc[0]}_{rmc[1]}',rmc_values=list(rmc),lon_lat=lonlat,route=route,source_radius_m=24,frames=frames,source_url=source_url,connection='unregistered_gap',frame_count=len(frames),acquisition_policy='Original PDS station label verified; image/XYZ checksums pinned on acquisition. Observed terrain only.'))
    return results


def survey_sol(item):
    mission,sol=item;mid=mission['id']
    try:
        if mid=='curiosity':
            path=RAW/f'curiosity-sol{sol}-raw-navigation.json'
            if not path.exists():
                r=requests.get(f'https://mars.nasa.gov/rss/api/?feed=raw_images&category=msl&feedtype=json&sol={sol}&num=2000&page=0',timeout=(10,35));r.raise_for_status()
                if len(r.content)>8_000_000:raise ValueError('Raw observation list exceeds budget')
                path.write_bytes(r.content)
            images=json.loads(path.read_text()).get('images',[]);names=set()
            for im in images:
                name=im['imageid']
                if not re.fullmatch(r'NL[AB]_\d+EDR_F\d{7}NCAM\d+M_',name):continue
                name=name.replace('EDR_F','XYZLF')[:-1]+'1.IMG';names.update([name,name.replace('XYZLF','RASLF')])
            url=pds.BASE+f'msl/MSLNAV_1XXX/{"DATA_V1" if sol<=1869 else "DATA"}/SOL{sol:05d}/'
        else:
            num=2 if mid=='spirit' else 1;url=pds.BASE+f'mer/{mid}/mer{num}no_0xxx/data/sol{sol:04d}/rdr/'
            path=RAW/f'{mid}-sol{sol}-pds-list.json'
            if not path.exists():
                r=requests.get(url+'?output=json',timeout=(10,40));r.raise_for_status()
                if len(r.content)>5_000_000:raise ValueError('PDS listing exceeds budget')
                path.write_bytes(r.content)
            names={e['name'] for e in json.loads(path.read_text()).get('leaves',[])}
        result=station(mission,sol,names,url);print(mid,sol,len(result),'stereo stations',flush=True);return result
    except Exception as exc:
        print(mid,sol,'unavailable:',str(exc)[:100],flush=True);return []


def candidate_sols(mission,existing,limit=28):
    rows={}
    for s in mission['segments']:
        for sol,d in [(s['sol'],s['distance_start_m']),(s.get('end_sol'),s['distance_start_m']+s['length_m'])]:
            if sol is not None:rows[int(sol)]=float(d)
    used={s['sol'] for s in existing};chosen=[];last=-100
    # Consecutive drives near the early patches make genuinely denser corridors.
    for sol,d in sorted(rows.items(),key=lambda x:x[1]):
        if sol not in used and 10<d<2000 and d-last>15:
            chosen.append(sol);used.add(sol);last=d
            if len(chosen)>=14:break
    anchors=[0,mission['length_m']]+[s['route']['distance_m'] for s in existing]+[rows[s] for s in chosen]
    for _ in range(limit-len(chosen)):
        anchors.sort();lo,hi=max(zip(anchors,anchors[1:]),key=lambda x:x[1]-x[0]);at=(lo+hi)/2
        candidates=[(sol,d) for sol,d in rows.items() if sol not in used and lo<d<hi]
        if not candidates:anchors.append(at);continue
        sol,d=min(candidates,key=lambda x:abs(x[1]-at));chosen.append(sol);used.add(sol);anchors.append(d)
    return chosen


def expand_perseverance(mission):
    path=OUT/'index.json';old=json.loads(path.read_text());by_rmc={s['rmc']:s for s in old['sites']};waypoints={w['rmc']:w for w in mission['waypoints']}
    roots=small(API+REV+'?recursive=false&limit=1000',RAW/'rpp-root.json')
    def candidate(root):
        name=root['path']
        if not re.fullmatch(r'Sol\d+(?:_S\d+D\d+)?(?:_Z\d+)?',name):return None
        try:
            record=small(BASE+name+'/record/station.json',RAW/(name+'-station.json'));rmc=f'{record["site"]}_{record["drive"]}'
            if rmc in by_rmc or rmc not in waypoints:return None
            tree=small(API+REV+'/'+name+'?recursive=true&limit=1000',RAW/(name+'-tree.json'));ods=small(BASE+name+'/record/ods.json',RAW/(name+'-ods.json'))
            assets={}
            for short,section in [(name+'_station_mesh.glb','viewer'),(name+'_360_3DTD.jpg','viewer'),('station.json','record'),('ods.json','record'),('tone_levels.json','record')]:
                key=f'{name}/{section}/{short}';e=next((e for e in tree if e['path']==key),None)
                if not e or e['size']>70_000_000:return None
                digest=e.get('lfs',{}).get('oid')
                if not digest:
                    import hashlib
                    p=RAW/(name+'-'+short);small(BASE+key,p);digest=hashlib.sha256(p.read_bytes()).hexdigest()
                assets[short]=dict(path=key,size=e['size'],sha256=digest)
            w=waypoints[rmc];route=nearest(mission,w['coordinates'][:2],w['sol'])
            return dict(id=name,mission='perseverance',sol=int(record['sols'][0]),rmc=rmc,waypoint_sol=w['sol'],lon_lat=w['coordinates'][:2],heading_deg=w['heading_deg'],route=route,source_radius_m=min(20,ods['station_mesh']['radius_m']),assets=assets,frame_count=record['n_images'],colour='Mastcam-Z RGB' if '_Z' in name else 'Navcam source RGB mosaic')
        except Exception as exc:
            print('RPP',name,'unavailable',str(exc)[:80],flush=True);return None
    with ThreadPoolExecutor(max_workers=4) as pool:
        for s in pool.map(candidate,roots):
            if s and (s['rmc'] not in by_rmc or '_Z' in s['id']):by_rmc[s['rmc']]=s
    sites=sorted(by_rmc.values(),key=lambda s:s['route']['distance_m'])
    for i,s in enumerate(sites):
        nxt=sites[i+1] if i+1<len(sites) else None;s['next_id']=nxt['id'] if nxt else None;s['next_station_distance_m']=nxt['route']['distance_m']-s['route']['distance_m'] if nxt else None;s['connection']='unregistered_gap' if nxt else 'end_of_index'
    old['sites']=sites;old['policy']='Continuous recorded-route playback over measured patches; labelled orbital gaps, no scheduled stops.';path.write_text(json.dumps(old,indent=2)+'\n');print('perseverance total',len(sites),flush=True)


def main():
    missions=json.loads((ROOT/'journeys/journeys.json').read_text())['missions'];index_path=OUT/'archive-index.json';index=json.loads(index_path.read_text())
    expand_perseverance(next(m for m in missions if m['id']=='perseverance'))
    for mission in [m for m in missions if m['id'] in ['curiosity','spirit','opportunity']]:
        existing=[s for s in index['sites'] if s['mission']==mission['id']];sols=candidate_sols(mission,existing)
        entries={s['id']:s for s in index['sites']}
        with ThreadPoolExecutor(max_workers=4)as pool:
            for batch in pool.map(survey_sol,[(mission,sol) for sol in sols]):
                for s in batch:
                    if not any(e['mission']==s['mission'] and e['rmc']==s['rmc'] for e in entries.values()):entries[s['id']]=s
                index['sites']=sorted(entries.values(),key=lambda s:(s['mission'],s['route']['distance_m']));temp=index_path.with_suffix('.tmp');temp.write_text(json.dumps(index,indent=2)+'\n');temp.replace(index_path)
        print(mission['id'],'total',sum(s['mission']==mission['id'] for s in entries.values()),flush=True)


if __name__=='__main__':main()
