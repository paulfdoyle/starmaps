#!/usr/bin/env python3
"""Add mission-specific models directly from official NASA hosted resources."""
import io,json,struct,urllib.parse
from pathlib import Path
import trimesh
from acquire_spacecraft import ROOT,RAW,fetch,digest
from build_spacecraft_models import convert
EXTRAS={
 'newhorizons':dict(url='https://assets.science.nasa.gov/content/dam/science/psd/solar/2023/09/n/New_Horizons.glb',page='https://science.nasa.gov/resource/new-horizons-3d-model/',pattern=r'New Horizons'),
 'curiosity':dict(url='https://assets.science.nasa.gov/content/dam/science/psd/mars/resources/gltf_files/24584_Curiosity_static.glb',page='https://science.nasa.gov/resource/curiosity-rover-3d-model/',pattern=r'(Curiosity|Mars Science Laboratory|MSL)'),
}
EYES={'danuri':r'(Danuri|KPLO)','euclid':r'Euclid','europa-clipper':r'Europa Clipper','juice':r'JUICE','lucy':r'Lucy','psyche':r'Psyche','mars-express':r'Mars Express','mars-odyssey':r'(Mars Odyssey|2001 MARS ODYSSEY)','maven':r'MAVEN','trace-gas-orbiter':r'(Trace Gas Orbiter|ExoMars TGO|TGO)','philae':r'Philae','phoenix-edl':r'Phoenix','near-shoemaker':r'(NEAR Shoemaker|NEAR)','imap':r'IMAP','biosentinel':r'BioSentinel','capstone':r'CAPSTONE'}
def main():
    p=ROOT/'spacecraft-models.json';d=json.loads(p.read_text());index_path=RAW/'nasa-eyes-discovery.json'
    if not index_path.exists():fetch('https://raw.githubusercontent.com/matthewgiarra/spacecraft-models/main/spacecraft.json',index_path)
    index={r['Name']:r for r in json.loads(index_path.read_text())['Spacecraft']}
    specs=dict(EXTRAS)
    for key,pattern in EYES.items():
        if key in index:specs[key]=dict(url=index[key]['GLTF'],page=index[key]['URL']if index[key]['URL'].startswith('https:')else'https://eyes.nasa.gov/apps/solar-system/',pattern=pattern)
    for key,spec in specs.items():
        try:
            if key in d['models']:continue
            if spec['url'].endswith('.gltf'):
                directory=RAW/('eyes-'+key);directory.mkdir(exist_ok=True);gltf=fetch(spec['url'],directory/'model.gltf');document=json.loads(gltf)
                if 'KHR_draco_mesh_compression'in document.get('extensionsRequired',[]):import DracoPy
                for item in document.get('buffers',[])+document.get('images',[]):
                    uri=item.get('uri','')
                    if not uri or uri.startswith('data:'):continue
                    parsed=urllib.parse.urlsplit(uri)
                    if parsed.scheme or '..'in Path(uri).parts:raise ValueError('Unsafe external model dependency')
                    fetch(urllib.parse.urljoin(spec['url'],uri),directory/urllib.parse.unquote(uri))
                scene=trimesh.load(directory/'model.gltf',force='scene',process=False);blob=trimesh.exchange.gltf.export_glb(scene)
                rawpath=RAW/(key+'.glb');rawpath.write_bytes(blob)
            else:rawpath=RAW/(key+'.glb');blob=fetch(spec['url'],rawpath)
            binary,meta=convert(blob);path=ROOT/'spacecraft_models'/(key+'.smesh');path.write_bytes(binary)
            d['models'][key]=dict(key=key,path='spacecraft_models/'+path.name,sha256=digest(binary),source_url=spec['page'],download_url=spec['url'],source_glb='spacecraft_sources/'+rawpath.name,source_sha256=digest(blob),credit='NASA/JPL-Caltech visualization resource; original mission contributors',licence_url='https://www.nasa.gov/nasa-brand-center/images-and-media/',match_pattern=spec['pattern'],units='Normalized artist visualization units',note='Official NASA visualization, normalized and optionally simplified for inspection. Current attitude, scale and hardware configuration are not inferred.',**meta)
            print(key,'available',meta['triangles'],flush=True)
        except Exception as exc:d.setdefault('unavailable',[]).append(dict(key=key,error=str(exc)));print(key,exc,flush=True)
    p.write_text(json.dumps(d,indent=2)+'\n')
if __name__=='__main__':main()
