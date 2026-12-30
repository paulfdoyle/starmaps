#!/usr/bin/env python3
"""Join dated public spacecraft states, bounded official models and sourced sites.

No network state extrapolation, no generic model matching, no inferred rover
current position. Unknown site coordinates remain null. Cached downloads only.
"""
import concurrent.futures,io,json,math,re,urllib.parse
from pathlib import Path
import numpy as np
import spiceypy as spice
from bs4 import BeautifulSoup
from PIL import Image
from acquire_spacecraft import ROOT,RAW,fetch,digest
APOLLO='https://nssdc.gsfc.nasa.gov/planetary/lunar/lunar_sites.html'
SURVEYOR='https://nssdc.gsfc.nasa.gov/planetary/lunar/surveyor.html'
LUNA='https://nssdc.gsfc.nasa.gov/planetary/lunar/lunarussr.html'
MOON='https://en.wikipedia.org/wiki/List_of_artificial_objects_on_the_Moon'
MARS='https://en.wikipedia.org/wiki/List_of_artificial_objects_on_Mars'
VENUS='https://en.wikipedia.org/wiki/List_of_artificial_objects_on_Venus'
VENERA='https://venus2016.uk/wp-content/uploads/2016/04/basilevsky_venera_synthesis_poster_venus2016.pdf'
SITES=[]
def site(name,body,lat,lon,source,model=None,page=None,note='',quality='approximate',photo=None):
    SITES.append(dict(id='site:'+re.sub(r'[^a-z0-9]+','-',name.lower()).strip('-'),name=name,group=body,kind='landing_site',latitude_deg=lat,longitude_east_deg=None if lon is None else lon%360,source_url=source,model_key=model,photo_page=page,photo_query=photo or name,coordinate_quality=quality,position_note='Landing location, not the current position of a moving rover. '+('Coordinates unverified; not plotted.'if lat is None else 'Source latitude/longitude rendered on a mean-radius globe; terrain elevation is not included.'),note=note,status='Surface mission / historical site; current operation is not inferred',position_km=None,image=None))
for n,lat,lon in [(11,.67416,23.47314),(12,-3.0128,-23.4219),(14,-3.64589,-17.47194),(15,26.13239,3.63330),(16,-8.9734,15.5011),(17,20.1911,30.7723)]:
    site(f'Apollo {n}', 'Moon',lat,lon,APOLLO,'apollo',note='LRO-derived landing coordinates in DE421 Mean Earth / Polar Axis frame (2017). Rendered orientation uses an approximate IAU frame. Only the descent stage remains: the full lunar-module model is historical, not its present configuration.',quality='published LRO coordinates',photo=f'Apollo {n} lunar module')
for n,lat,lon in [(1,-2.45,316.79),(3,-3.01,336.66),(5,1.41,23.18),(6,.49,358.60),(7,-40.86,348.53)]:site(f'Surveyor {n}','Moon',lat,lon,SURVEYOR,note='Older NASA overview coordinates; approximate, not a modern surveyed position.')
for n,lat,lon in [(9,7.08,295.63),(13,18.87,297.95),(16,-.68,56.30),(17,38.28,325),(20,3.57,56.5),(21,25.85,30.45),(24,12.75,62.2)]:site(f'Luna {n}','Moon',lat,lon,LUNA,note='Older NASA overview coordinates. For sample-return missions this marks the landed descent stage; for Luna 17/21 the rover later moved.')
for name,lat,lon in [("Chang'e 3",44.12,-19.51),("Chang'e 4",-45.4561,177.5885),("Chang'e 5",43.0576,-51.9161),("Chang'e 6",-41.6385,-153.9852),('Chandrayaan-3 Vikram',-69.373,32.319),('SLIM',-13.316,25.251),('IM-1 Odysseus',-84.9,12.9),('Blue Ghost 1',18.5623,61.8103),('IM-2 Athena',-84.7906,29.1957)]:
    page={"Chang'e 4":'https://lroc.im-ldi.com/images/1100',"Chang'e 6":'https://lroc.im-ldi.com/images/1374','Blue Ghost 1':'https://lroc.im-ldi.com/images/1407'}.get(name)
    site(name,'Moon',lat,lon,MOON,page=page,note='Rounded published landing location; secondary compilation links to mission/LRO reports. Sample-return markers identify the remaining descent stage.')
# Failed landing missions remain identified, with verified crash locations where known.
for name,lat,lon in [('Beresheet',32.5956,19.3496),('Chandrayaan-2 Vikram',-70.881,22.784),('Luna 25',-57.865,61.36),('Hakuto-R M1',47.581,44.094),('Hakuto-R M2 Resilience',60.4445,-4.588)]:site(name,'Moon',lat,lon,MOON,note='Crash/impact site, not a successful soft landing. Physical remnants are not represented by an intact spacecraft model.')
for name in ['Surveyor 2','Surveyor 4','Luna 4','Luna 5','Luna 7','Luna 8','Luna 15','Luna 18','Luna 23']:
    site(name,'Moon',None,None,SURVEYOR if name.startswith('Surveyor')else LUNA,note='Landing attempt / historical surface mission. Reliable site coordinates have not yet been indexed.')
for name,lat,lon,model,page in [
 ('Viking 1',22.27,312.05,'viking','https://science.nasa.gov/mission/viking/'),('Viking 2',47.64,134.29,'viking','https://science.nasa.gov/mission/viking/'),
 ('Mars Pathfinder',19.33,-33.55,None,'https://nssdc.gsfc.nasa.gov/planetary/mesur.html'),('Spirit',-14.5692,175.4729,'opportunity','https://science.nasa.gov/mission/mer-spirit/'),
 ('Opportunity',-1.9462,354.4734,'opportunity','https://science.nasa.gov/mission/mer-opportunity/'),('Phoenix',68.22,-125.7,'phoenix-edl','https://science.nasa.gov/mission/phoenix/'),
 ('Curiosity',-4.5895,137.4417,'curiosity','https://science.nasa.gov/mission/msl-curiosity/'),('InSight',4.5024,135.6234,'insight','https://science.nasa.gov/mission/insight/'),
 ('Perseverance',18.4457,77.4508,'perseverance','https://science.nasa.gov/mission/mars-2020-perseverance/'),('Tianwen-1 lander / Zhurong',25.1,109.9,None,None),('Beagle 2',11.5265,90.4295,None,None),('Schiaparelli',-2.05,-6.21,None,None)]:
    source=page if name in ['Viking 1','Viking 2','Spirit','Mars Pathfinder']else MARS
    site(name,'Mars',lat,lon,source,model,page,note='Landing-site marker. Rovers may now be kilometres away; the map does not substitute landing coordinates for their latest telemetry. '+('Model shows a mission-family or historical configuration.'if model else''))
for name in ['Mars 2','Mars 3','Mars 6','Mars Polar Lander','Deep Space 2 Amundsen','Deep Space 2 Scott']:
    site(name,'Mars',None,None,MARS,note='Uncertain landing/impact location. Approximate regional estimates are not treated as verified point positions.')
for name,lat,lon,source in [('Venera 7',-5,351,VENUS),('Venera 8',-10.7,335.25,VENUS),('Venera 9',31.01,291.64,VENUS),('Venera 10',15.42,291.51,'https://nssdc.gsfc.nasa.gov/imgcat/html/object_page/mgn_c115n283_1.html'),('Venera 11',-14,299,VENERA),('Venera 12',-7,294,VENERA),('Venera 13',-7.5,303,VENERA),('Venera 14',-13.25,310,VENERA),('Vega 1',7.2,177.8,VENERA),('Vega 2',-7.14,177.67,VENERA)]:
    site(name,'Venus',lat,lon,source,note='Estimated historical landing region; site may be uncertain by roughly 100–150 km. Published estimates differ. No exact lander position or detailed local terrain is implied.',quality='estimated region (~100–150 km)',photo=name+' Venus')
site('Huygens','Titan',-10.25,360-192.32,'https://science.nasa.gov/mission/cassini-huygens/','huygens',note='Older NASA published estimate: 10.25° S, 192.32° WEST, converted to east longitude. Not a current surveyed coordinate.',photo='Huygens Titan surface')
for name,body,model,source in [('Philae','67P/Churyumov–Gerasimenko','philae','https://www.esa.int/Science_Exploration/Space_Science/Rosetta'),('MINERVA-II1A','Ryugu',None,'https://www.hayabusa2.jaxa.jp/en/'),('MINERVA-II1B','Ryugu',None,'https://www.hayabusa2.jaxa.jp/en/'),('MASCOT','Ryugu',None,'https://www.dlr.de/en/research-and-transfer/projects-and-missions/hayabusa2'),('Hayabusa touchdown','Itokawa',None,'https://global.jaxa.jp/projects/sat/muses_c/'),('OSIRIS-REx sampling site','Bennu','osiris','https://science.nasa.gov/mission/osiris-rex/'),('NEAR Shoemaker landing','Eros','near-shoemaker','https://science.nasa.gov/mission/near-shoemaker/')]:
    site(name,body,None,None,source,model,note='Surface contact / landed probe. Body-fixed coordinates and shape-frame registration have not yet been verified; retained unplaced. Sampling spacecraft did not remain on the surface.')

def picture(spec):
    """Use agency imagery only; source credit and image type survive offline."""
    key=spec['id'].split(':')[-1];page=spec.get('photo_page');url=None;credit='NASA';kind='Mission image (photograph, map or artist illustration; see original source)'
    try:
        if page:
            soup=BeautifulSoup(fetch(page,RAW/(key+'-page.html')),'html.parser');tag=soup.find('meta',property='og:image')
            if tag:url=tag.get('content')
            if 'lroc.im-ldi.com'in page:
                main=soup.find('article')or soup
                candidates=[i.get('src')for i in main.find_all('img')if any(w in(i.get('src')or'').lower()for w in ['upload','asset','image'])]
                if candidates:url=urllib.parse.urljoin(page,candidates[0])
                credit='NASA/GSFC/Arizona State University';kind='LRO observation / terrain product'
        if not url or 'nasa-logo'in url.lower():
            q=urllib.parse.urlencode(dict(q=spec['photo_query'],media_type='image',page_size=12));search='https://images-api.nasa.gov/search?'+q
            rows=json.loads(fetch(search,RAW/(key+'-image-search.json')))['collection']['items']
            tokens=[v for v in re.findall(r'[a-z0-9]+',spec['photo_query'].lower())if v not in ['lunar','module','surface','venus']]
            row=next((r for r in rows if all(t in r.get('data',[{}])[0].get('title','').lower()for t in tokens)),None)
            if not row:return None
            info=row['data'][0];url=next(x['href']for x in row.get('links',[])if x.get('render')=='image');page='https://images.nasa.gov/details/'+info['nasa_id'];credit=info.get('photographer')or info.get('center','NASA');kind='Mission image: '+info.get('title','')
        if not url.startswith('https://'):return None
        blob=fetch(url,RAW/(key+'-picture'));im=Image.open(io.BytesIO(blob)).convert('RGB');im.thumbnail((1024,768));out=ROOT/'spacecraft_images'/(key+'-mission.jpg');im.save(out,quality=88)
        return dict(path='spacecraft_images/'+out.name,sha256=digest(out.read_bytes()),credit=credit,source_url=page,url=url,kind=kind,licence_url='https://www.nasa.gov/nasa-brand-center/images-and-media/')
    except Exception as e:print('Image gap',spec['name'],str(e)[:90],flush=True);return None

def build():
    data=json.loads((ROOT/'spacecraft.json').read_text());models=json.loads((ROOT/'spacecraft-models.json').read_text())['models'];solar=json.loads((ROOT/'solar-system.json').read_text())
    bodies=data['bodies'];textures={b['name']:b.get('texture')for p in solar['star']['planetary_system']for b in[p]+p.get('moons',[])}
    for key in ['pck00011.tpc','naif0012.tls']:
        url='https://naif.jpl.nasa.gov/pub/naif/generic_kernels/'+('pck/'if key.endswith('tpc')else'lsk/')+key
        fetch(url,RAW/key);spice.furnsh(str(RAW/key))
    et=spice.utc2et(data['epoch_utc'])
    for name,b in bodies.items():
        if textures.get(name):b['texture']=textures[name]
        try:b['basis_icrf']=np.array(spice.pxform('IAU_'+name.upper(),'J2000',et)).tolist()
        except spice.utils.exceptions.SpiceyError:pass
    data['orientation_source']=dict(url='https://naif.jpl.nasa.gov/pub/naif/generic_kernels/pck/pck00011.tpc',sha256=digest((RAW/'pck00011.tpc').read_bytes()),note='IAU body-fixed to J2000 at snapshot via SPICE; low-precision generic orientation, not a local survey frame transform.')
    records=[];history=[]
    for r in data['records']:
        if r.get('horizons_catalogue_line'):
            line=r['horizons_catalogue_line'];name=re.sub(r'^-\d+\s+','',line);m=re.search(r'\b\d{4}-\d{3}[A-Z0-9]+',name)
            if m:name=name[:m.start()]
            name=re.sub(r'\s*\(spacec.*','',name).strip();r['horizons_name']=name
            if r['id'].startswith('horizons:'):r['name']=name or ('Unidentified JPL target '+str(r['horizons_id'])+' / '+r.get('designator',''))
        names=r['name']+' '+r.get('horizons_name','');r['aliases']=[r['horizons_name']]if r.get('horizons_name')and r['horizons_name']!=r['name']else[]
        for key,m in models.items():
            if key=='iss' and not (r.get('norad_id')==25544 or r['name']=='International Space Station'):continue
            if key=='ace' and not any(n.upper() in ['ACE','ADVANCED COMPOSITION EXPLORER']for n in [r['name'],r.get('horizons_name','')]):continue
            if key=='terra' and r['name'].upper()!='TERRA':continue
            if key=='wind' and r['name'].upper()!='WIND':continue
            if key=='osiris' and 'SRC' in names:continue
            if re.search(r'(?<![A-Za-z0-9])(?:'+m['match_pattern']+r')(?![A-Za-z0-9])',names,re.I):r['model_key']=key;break
        if r.get('model_key'):r['image']=models[r['model_key']].get('image')
        # A predictive planning trajectory, booster, or simulation is not an
        # operational satellite. Keep these records in the source registry only.
        if r['id'].startswith('horizons:'):
            r['kind']='trajectory_candidate';r['status']='Launch / present mission status unverified'
            if re.search(r'(simulation|Centaur|Upper Stage|Booster|fragment|Falcon|Starship|dummy)',names,re.I):history.append(r);continue
            # These are known historical missions, not current orbiting assets.
            if not r.get('position_km'):r['kind']='historical_spacecraft'
        if r.get('status')in ['+','P','B','S','X','-','?','D']:
            code=r['status'];r['status_code']=code;r['status']={'+':'Operational (source catalogue)','P':'Partially operational (source catalogue)','B':'Backup / standby (source catalogue)','S':'Spare (source catalogue)','X':'Extended mission (source catalogue)','-':'Non-operational (source catalogue)','?':'Unknown','D':'Decayed / reentered (source catalogue)'}[code]
        records.append(r)
    unique={'iss','jwst','hubble','lro','mro','curiosity','opportunity','insight','imap','sdo'}
    for key in unique:
        matches=[r for r in records if r.get('model_key')==key and r['kind']!='historical_spacecraft']
        public=next((r for r in matches if r['id'].startswith('norad:')),None)
        if public:
            for duplicate in matches:
                if duplicate is public or not duplicate['id'].startswith('horizons:'):continue
                public.setdefault('aliases',[]).append(duplicate['name'])
                if not public.get('position_km') and duplicate.get('position_km'):
                    for field in ['position_km','position_note','position_source','horizons_source','relative_position_km','group']:public[field]=duplicate.get(field)
                records.remove(duplicate)
    with concurrent.futures.ThreadPoolExecutor(4)as pool:
        images=list(pool.map(picture,SITES))
    site_aliases={'Mars Pathfinder':['Sojourner','Carl Sagan Memorial Station'],'Luna 17':['Lunokhod 1'],'Luna 21':['Lunokhod 2'],"Chang'e 3":['Yutu'],"Chang'e 4":['Yutu-2'],"Chang'e 6":['Jinchan'],'Chandrayaan-3 Vikram':['Pragyan'],'SLIM':['LEV-1','LEV-2'],'Hakuto-R M1':['Rashid']}
    for r,image in zip(SITES,images):
        r['aliases']=site_aliases.get(r['name'],[])
        if r.get('model_key')not in models:r['model_key']=None
        r['image']=image;r['photo_source_available']=image is not None
        if image is None:
            # A global body map is explicitly context, never a site photograph.
            texture=textures.get(r['group'])
            if texture:r['image']=dict({k:v for k,v in texture.items()if k!='source_page'},source_url=texture.get('source_page',''),kind='Global body-map context; no verified site photograph cached')
        b=bodies.get(r['group']);lat=r['latitude_deg'];lon=r['longitude_east_deg']
        if b and lat is not None and b.get('basis_icrf'):
            a,c=math.radians(lat),math.radians(lon);v=np.array([math.cos(a)*math.cos(c),math.cos(a)*math.sin(c),math.sin(a)])*b['radius_km'];relative=np.array(b['basis_icrf'])@v;r['relative_position_km']=relative.tolist();r['position_km']=(np.array(b['position_km'])+relative).tolist();r['position_note']+=' Coordinate quality: '+r['coordinate_quality']+'.'
        r.pop('photo_page',None);r.pop('photo_query',None)
        records.append(r)
    traverses=[]
    for mission in ['M20','MSL']:
        url=f'https://mars.nasa.gov/mmgis-maps/{mission}/Layers/json/{mission}_traverse.json'
        blob=fetch(url,RAW/(mission+'-traverse.json'));geo=json.loads(blob);segments=[]
        for feature in geo['features']:
            geometry=feature['geometry'];lines=geometry['coordinates']if geometry['type']=='MultiLineString'else[geometry['coordinates']]
            for line in lines:
                stride=max(1,len(line)//12);points=line[::stride]
                if points[-1]!=line[-1]:points.append(line[-1])
                segments.append(dict(sol=feature['properties'].get('sol'),coordinates_lon_lat=[c[:2]for c in points]))
        traverses.append(dict(mission=mission,body='Mars',name=geo.get('name',''),source_url=url,sha256=digest(blob),segments=segments,note='Published drive segments, thinned for display. Heights omitted from the mean-radius globe; source elevations retained in the cached GeoJSON. MSL segment chronology is not inferred.'))
        if mission=='M20':
            last=max(geo['features'],key=lambda f:f['properties'].get('SCLK_END',0));lon,lat=last['geometry']['coordinates'][-1][:2];r=dict(next(r for r in SITES if r['name']=='Perseverance'));r.update(id='rover:perseverance-published-traverse',name='Perseverance — published traverse endpoint',kind='rover',source_url=url,latitude_deg=lat,longitude_east_deg=lon,position_note=f'Published drive endpoint, sol {last["properties"]["sol"]}. Downloaded with the snapshot; not live telemetry. The landing site remains a separate record.',note='Endpoint chosen by greatest published end spacecraft-clock value, not array order. Globe uses mean radius; route source contains elevations.');a,c=map(math.radians,[lat,lon]);v=np.array([math.cos(a)*math.cos(c),math.cos(a)*math.sin(c),math.sin(a)])*bodies['Mars']['radius_km'];relative=np.array(bodies['Mars']['basis_icrf'])@v;r['relative_position_km']=relative.tolist();r['position_km']=(np.array(bodies['Mars']['position_km'])+relative).tolist();records.append(r)
    data['traverses']=traverses
    data.update(format='starmaps.space-exploration.v1',records=records,excluded_trajectory_records=len(history),coverage_note='Dated public payload catalogue plus a sourced landing-site index. Not a claim to list all secret, historical or newly launched spacecraft. Earth elements cover the acquired active set; objects lacking valid positions stay searchable. JPL-only trajectory candidates are labelled unverified, never operational by inference. Surface markers denote landing locations, not moving rover current positions. Models and photos have separate provenance; missing assets are explicit.')
    data['statistics'].update(records=len(records),placed=sum(r['position_km']is not None for r in records),matched_models=sum(bool(r.get('model_key'))for r in records),model_assets=len(models),landing_sites=len(SITES),placed_sites=sum(r['position_km']is not None for r in SITES),site_images=sum(r['photo_source_available']for r in SITES))
    (ROOT/'landing-sites.json').write_text(json.dumps(dict(format='starmaps.landing-sites.v1',records=SITES),indent=2)+'\n')
    (ROOT/'space-exploration.json').write_text(json.dumps(data,separators=(',',':'))+'\n');print(json.dumps(data['statistics']),flush=True)
if __name__=='__main__':build()
