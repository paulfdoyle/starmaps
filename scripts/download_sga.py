#!/usr/bin/env python3
"""Lossless SGA-2020 catalogue and checkpointed, observed grz mosaics.

Native FITS measurements are immutable. Display JPEGs are only WCS resamplings
of checksum-verified observations, never model or residual products.
"""
import argparse
import csv
import fcntl
import gzip
import hashlib
import importlib.util
import io
import json
import math
import os
from pathlib import Path
import re
import sqlite3
import sys
import time

import duckdb
import numpy as np
import pyarrow as pa
import pyarrow.parquet as pq
import requests
from astropy.io import fits
from astropy.table import Table
from astropy.wcs import WCS
from PIL import Image
from scipy.ndimage import map_coordinates

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'src'))
from starmaps.galactic_acquisition import guard, array_native, literal
from starmaps.gaia_async import durable_json
from starmaps.hipparcos_download import file_sha256
from starmaps.starhorse_download import native_equal

WORK = ROOT / 'datasets/sga-2020'
STORE = Path('/Volumes/STARMAP/starmaps-data/catalogues/sga-2020')
URL = 'https://portal.nersc.gov/project/cosmo/data/sga/2020/SGA-2020.fits'
BASE = 'https://portal.nersc.gov/project/cosmo/data/sga/2020/data/'
DOC = 'https://www.legacysurvey.org/sga/sga2020/'
TAG = 1 << 62  # Internal renderer namespace, NEVER a PGC or a source identifier.


def native_array(column):
    """Fixed-width FITS vectors retain element widths and element null masks."""
    if column.ndim == 1:
        return array_native(column)
    values = np.asarray(column)
    if values.dtype.byteorder not in ('=', '|'):
        values = values.astype(values.dtype.newbyteorder('='))
    result = pa.array(values.reshape(-1), mask=np.ma.getmaskarray(column).reshape(-1))
    for width in reversed(column.shape[1:]):
        result = pa.FixedSizeListArray.from_arrays(result, type=pa.list_(pa.field('element',result.type),width))
    return result


def exact_table(left, right):
    if not left.schema.equals(right.schema,check_metadata=True) or left.num_rows!=right.num_rows:
        return False
    def equal(a,b):
        a,b=a.combine_chunks(),b.combine_chunks()
        if a.equals(b):return True
        if not a.is_null().equals(b.is_null()) or a.type!=b.type:return False
        if pa.types.is_fixed_size_list(a.type):
            return equal(pa.chunked_array([a.values]),pa.chunked_array([b.values]))
        if pa.types.is_floating(a.type):
            return np.array_equal(a.to_numpy(zero_copy_only=False),b.to_numpy(zero_copy_only=False),equal_nan=True)
        return False
    return all(equal(a,b) for a,b in zip(left.columns,right.columns))


def verify_product(source,index,path,digest,headers):
    """Revalidate an existing publication too; existence is not verification."""
    table=Table.read(source,hdu=index,memmap=True);parquet=pq.ParquetFile(path)
    schema=parquet.schema_arrow
    if parquet.metadata.num_rows!=len(table) or schema.names!=table.colnames:
        raise ValueError('SGA native product inventory changed')
    expected={'native_headers_json':json.dumps(headers),'native_sha256':digest,
        'source_url':URL,'source_documentation':DOC,'native_hdu':['','ELLIPSE','TRACTOR'][index],
        'catalogue_id':'sga-2020'}
    if schema.metadata!={k.encode():v.encode() for k,v in expected.items()}:
        raise ValueError('SGA source/header provenance changed')
    for field in schema:
        unit=str(table[field.name].unit) if table[field.name].unit is not None else None
        meta={'native_unit_json':json.dumps(unit),'native_description':table[field.name].description or ''}
        if field.metadata!={k.encode():v.encode() for k,v in meta.items()}:
            raise ValueError('SGA native field units/descriptions changed')
    for j,batch in enumerate(parquet.iter_batches(batch_size=8192)):
        ready();chunk=table[j*8192:j*8192+batch.num_rows]
        arrays=[native_array(chunk[n]) for n in table.colnames]
        if any(a.type!=f.type for a,f in zip(arrays,schema)):
            raise ValueError('SGA native scalar/vector widths changed')
        original=pa.Table.from_arrays(arrays,schema=schema)
        if not exact_table(original,pa.Table.from_batches([batch])):
            raise ValueError('SGA measurements/types/units/masks changed')


def now():
    from datetime import datetime, timezone
    return datetime.now(timezone.utc).isoformat()


def ready(pending=16 * 2**20):
    if (WORK / 'STOP').exists() or (WORK / 'scientific-review-blocker.json').exists():
        raise InterruptedError('SGA STOP/scientific blocker present')
    guard(WORK, 4 * 2**20)
    guard(STORE, pending)


def native():
    ready(3 * 715896000)
    WORK.mkdir(parents=True, exist_ok=True)
    STORE.mkdir(parents=True, exist_ok=True)
    if not (WORK / 'native-plan.json').exists():
        r = requests.head(URL, timeout=(15, 60)); r.raise_for_status()
        if int(r.headers.get('Content-Length', 0)) != 715896000 or not r.headers.get('ETag'):
            raise ValueError('Unreviewed SGA release inventory')
        durable_json(WORK / 'native-plan.json', {'key': 'sga-2020', 'url': URL,
            'name': 'SGA-2020.fits', 'bytes': 715896000,
            'last_modified': r.headers['Last-Modified'], 'etag': r.headers['ETag'],
            'catalogue_id': 'sga-2020', 'expected_rows': 383620,
            'source_documentation': DOC, 'publisher_checksum': None})
    # Reuse the already exercised byte-range downloader and source receipts.
    spec = importlib.util.spec_from_file_location('sga_native_transfer', ROOT/'scripts/download_extragalactic.py')
    transfer = importlib.util.module_from_spec(spec); spec.loader.exec_module(transfer)
    transfer.WORK, transfer.STORE, transfer.ready = WORK, STORE, ready
    job = json.loads((WORK/'native-plan.json').read_text())
    source, receipt = transfer.download(job)
    digest = file_sha256(source)
    if digest != receipt['sha256']:
        raise ValueError('SGA native source checksum changed')
    products = []
    with fits.open(source, memmap=True) as hdus:
        if len(hdus) != 3 or [h.name for h in hdus[1:]] != ['ELLIPSE', 'TRACTOR']:
            raise ValueError('Unreviewed native HDU inventory')
        headers = [h.header.tostring(sep='\n', padding=False) for h in hdus]
        for i, hdu in enumerate(hdus[1:], 1):
            if len(hdu.data) != 383620:
                raise ValueError('Incomplete native HDU')
            target = STORE / (hdu.name.lower()+'.parquet')
            if not target.exists():
                table = Table.read(source, hdu=i, memmap=True)
                # FITS undefined logical bytes must never silently become False.
                raw = np.memmap(source, mode='r', dtype=np.uint8,
                    offset=hdu._data_offset, shape=(len(table), hdu.header['NAXIS1']))
                for col in hdu.columns:
                    if col.format == 'L':
                        offset = hdu.data.dtype.fields[col.name][1]
                        if not np.isin(raw[:, offset], [ord('T'), ord('F')]).all():
                            raise ValueError('Undefined logical mask requires review')
                del raw
                schema = None
                temp = target.with_suffix('.parquet.part')
                writer = None
                try:
                    for start in range(0, len(table), 8192):
                        ready(); chunk = table[start:start+8192]
                        arrays = [native_array(chunk[n]) for n in table.colnames]
                        if schema is None:
                            schema = pa.schema([pa.field(n, a.type, metadata={
                                'native_unit_json': json.dumps(str(table[n].unit) if table[n].unit is not None else None),
                                'native_description': table[n].description or ''}) for n,a in zip(table.colnames,arrays)],
                                metadata={'native_headers_json': json.dumps(headers), 'native_sha256': digest,
                                          'source_url': URL, 'source_documentation': DOC,
                                          'native_hdu': hdu.name, 'catalogue_id': 'sga-2020'})
                            writer = pq.ParquetWriter(temp, schema, compression='zstd')
                        writer.write_table(pa.Table.from_arrays(arrays, schema=schema))
                finally:
                    if writer: writer.close()
                parquet = pq.ParquetFile(temp)
                if parquet.metadata.num_rows != len(table) or not parquet.schema_arrow.equals(schema, check_metadata=True):
                    raise ValueError('SGA schema/row loss')
                temp.replace(target)
            verify_product(source,i,target,digest,headers)
            products.append({'hdu': hdu.name, 'path': str(target), 'sha256': file_sha256(target),
                'rows': len(hdu.data), 'fields': len(hdu.columns), 'all_values_verified': True})
    db = duckdb.connect(str(STORE/'catalogue.duckdb'))
    for product in products:
        db.execute(f'CREATE OR REPLACE VIEW native_{product["hdu"].lower()} AS SELECT * FROM read_parquet({literal(product["path"])})')
    count, unique = db.execute('SELECT count(*),count(DISTINCT SGA_ID) FROM native_ellipse').fetchone()
    if count != 383620 or unique != count:
        raise ValueError('SGA identity completeness failure')
    # Both HDUs carry the native SGA_ID. Do not join by row order.
    tractor = set(pq.read_schema(STORE/'tractor.parquet').names)
    if 'SGA_ID' in tractor:
        missing = db.execute('SELECT count(*) FROM native_ellipse e ANTI JOIN native_tractor t ON e.SGA_ID=t.SGA_ID').fetchone()[0]
        if missing: raise ValueError('SGA/Tractor native identity links incomplete')
    duplicates = db.execute('SELECT PGC,count(*) n FROM native_ellipse WHERE PGC>0 GROUP BY PGC HAVING count(*)>1').fetchall()
    db.execute("CREATE OR REPLACE VIEW catalogue_objects AS SELECT 'sga-2020' catalogue_id,CAST(SGA_ID AS VARCHAR) native_id,* FROM native_ellipse")
    db.close()
    result = {'format': 'starmaps.sga-native.v1', 'status': 'verified_native',
        'catalogue_id': 'sga-2020', 'rows': count, 'unique_sga_ids': unique,
        'duplicate_positive_pgcs': duplicates, 'native_sha256': digest, 'products': products,
        'source_url': URL, 'documentation': DOC, 'verified_utc': now(), 'current_default': 'legacy',
        'distance_policy': 'No radial distances or radial errors supplied by SGA. Z_LEDA is heliocentric redshift, D25_LEDA/D26 are angular diameters, never distances. No cosmology inferred.',
        'known_issues': 'Native group ellipse-file COG_* quantities have published bugs. They are not imported or used for display; corrected main catalogue is preserved unchanged.'}
    durable_json(WORK/'native-manifest.json', result)
    return result


def value(v):
    if isinstance(v, np.ndarray): return [value(x) for x in v]
    if isinstance(v, (np.integer, np.bool_)): return v.item()
    if isinstance(v, (float, np.floating)): return float(v) if math.isfinite(v) else None
    if isinstance(v, bytes): return v.decode('ascii').rstrip()
    return v


def separation(a, b, c, d):
    a,b,c,d = np.radians([a,b,c,d])
    return float(2*np.arcsin(np.sqrt(np.clip(np.sin((b-d)/2)**2+np.cos(b)*np.cos(d)*np.sin((a-c)/2)**2,0,1)))*180/np.pi*3600)


def prepare():
    ready()
    manifest = json.loads((WORK/'native-manifest.json').read_text())
    if manifest['status'] != 'verified_native': raise ValueError('Unverified SGA catalogue')
    hpath = ROOT/'datasets/galaxy_atlas/raw/HECATE_v1.1.csv'
    if file_sha256(hpath) != '5fdac28e04939c815ce3ddca2307ab26546255dd7526ec34a902908e9556fa7f':
        raise ValueError('Previously verified HECATE changed')
    hecate = {int(r['PGC']):r for r in csv.DictReader(hpath.open())}
    db = sqlite3.connect(WORK/'queue.sqlite3'); db.execute('PRAGMA journal_mode=WAL')
    db.execute('CREATE TABLE IF NOT EXISTS jobs(sga_id INTEGER PRIMARY KEY,pgc INTEGER,native TEXT,state TEXT,attempts INTEGER DEFAULT 0,retry_after REAL DEFAULT 0,error TEXT DEFAULT \'\')')
    duplicates = {r[0] for r in manifest['duplicate_positive_pgcs']}
    counts = {'linked_hecate':0,'unresolved_pgc':0,'sky_only':0}
    target=STORE/'objects.json.gz';temp=target.with_suffix('.gz.part')
    # Rendering subset of measurements points back to complete native tables.
    columns = ['SGA_ID','SGA_GALAXY','GALAXY','PGC','RA','DEC','RA_LEDA','DEC_LEDA','D26','D26_REF','D25_LEDA','BA','PA','Z_LEDA','GROUP_ID','GROUP_NAME','GROUP_RA','GROUP_DEC','GROUP_DIAMETER','ELLIPSEBIT']
    columns = [n for n in columns if n in pq.read_schema(STORE/'ellipse.parquet').names]
    with gzip.open(temp,'wt',encoding='utf-8') as stream:
        stream.write('{"objects":['); first=True
        for batch in pq.ParquetFile(STORE/'ellipse.parquet').iter_batches(batch_size=8192,columns=columns):
            ready()
            for row in batch.to_pylist():
                # Render metadata uses JSON null for non-finite selectors; the
                # original NaN/null distinction stays exact in native Parquet.
                row={k:value(v) for k,v in row.items()}
                sid, pgc = row['SGA_ID'], row['PGC']
                if not 0 <= sid < TAG: raise ValueError('SGA native ID outside renderer namespace')
                h = hecate.get(pgc) if pgc>0 and pgc not in duplicates else None
                linked = None
                if h:
                    sep = separation(row['RA'],row['DEC'],float(h['RA']),float(h['DEC']))
                    # Explicit, unique PGC identity plus conservative positional consistency.
                    # Larger offsets remain unresolved, not nearest-neighbour guesses.
                    if sep <= 30:
                        linked = {'catalogue_id':'hecate-v1.1','source_id':str(pgc),'separation_arcsec':sep,
                            'native_measurements':{k:h[k] for k in ['RA','DEC','D','E_D','D_LO68','D_HI68','D_LO95','D_HI95','DMETHOD','D_FLAG'] if k in h},
                            'native_path':str(hpath),'native_sha256':'5fdac28e04939c815ce3ddca2307ab26546255dd7526ec34a902908e9556fa7f',
                            'policy':'Exact unique positive PGC, <=30 arcsec; not a new SGA measurement.'}
                        counts['linked_hecate']+=1
                    else: counts['unresolved_pgc']+=1
                def positive(key):
                    try:
                        v=float(h[key]) if linked else float('nan')
                        return v if math.isfinite(v) and v>0 else None
                    except (ValueError,TypeError,KeyError):return None
                distance=positive('D')
                if distance is None: counts['sky_only']+=1
                measurements=dict(row)
                measurements['_linked_distance']=linked
                obj={'catalogue_id':'sga-2020','source_id':str(sid),'name':row['GALAXY'],'kind':'galaxy',
                    'ra_deg':row['RA'],'dec_deg':row['DEC'],'distance_pc':distance*1e6 if distance else None,
                    'lower_pc':positive('D_LO68')*1e6 if positive('D_LO68') else None,
                    'upper_pc':positive('D_HI68')*1e6 if positive('D_HI68') else None,
                    'distance_method':'Linked HECATE measurement (exact PGC); not an SGA distance' if distance else 'Unknown radial distance; sky only',
                    'aliases':[row['SGA_GALAXY']]+([f'PGC {pgc}'] if pgc>0 else []),
                    'summary':['SGA-2020 observed grz imaging; projected depth unknown. Native SGA direction retained.'],
                    'native_path':str(STORE/'ellipse.parquet'),'frame':'ICRS / J2000','epoch':'J2000',
                    'coordinate_source':'SGA-2020 Tractor RA/DEC','measurements':measurements,
                    'population':'SGA-2020 galaxies','quality_eligible':True}
                if not first: stream.write(',')
                stream.write(json.dumps(obj,separators=(',',':'),allow_nan=False));first=False
                db.execute('INSERT OR IGNORE INTO jobs(sga_id,pgc,native,state) VALUES(?,?,?,?)',
                    (sid,pgc,json.dumps(row,separators=(',',':')),'queued'))
        stream.write(']}')
    temp.replace(target);db.commit();db.close()
    durable_json(WORK/'objects-manifest.json',{'format':'starmaps.sga-render-objects.v1','path':str(target),
        'sha256':file_sha256(target),'rows':383620,'native_sha256':manifest['native_sha256'],
        'counts':counts,'current_default':'legacy','native_measurements_path':str(STORE/'ellipse.parquet')})
    plan={'format':'starmaps.sga-imaging-plan.v1','catalogue_id':'sga-2020','rows':383620,
        'store':str(STORE),'native_sha256':manifest['native_sha256'],'writer_reserve_gib':20,'physical_free_floor_gib':10,
        'image_products':'Only GROUP_NAME-largegalaxy-image-grz.jpg and image-r.fits.fz. Never model/resid products.',
        'verification':'Publisher per-group SHA256 files; complete JPEG and r-band FITS match. FITS WCS and dimensions checked before display-only TAN resampling. Native products unchanged.',
        'per_product_cap_bytes':64*2**20,'oversize_policy':'Held explicitly for later review; no unlimited archive mirroring.',
        'deduplication':'One queue entry per SGA_ID; group originals shared. Exact unique PGC links only; active SGA images suppress matching HECATE representation.',
        'minimum_request_interval_seconds':1,'current_default':'legacy'}
    if not (WORK/'plan.json').exists():durable_json(WORK/'plan.json',plan)
    return counts


_last_request=0.
def fetch(url, path, cap=64*2**20, expected=None):
    global _last_request
    if path.exists():
        if expected and file_sha256(path)!=expected: raise ValueError('Corrupt cached publisher product')
        return path.read_bytes()
    ready(cap);path.parent.mkdir(parents=True,exist_ok=True)
    time.sleep(max(0,1-(time.monotonic()-_last_request)));_last_request=time.monotonic()
    with requests.get(url,headers={'Accept-Encoding':'identity'},stream=True,timeout=(15,90)) as r:
        r.raise_for_status()
        declared=int(r.headers.get('Content-Length',0))
        if declared>cap:raise OverflowError('Native image product exceeds reviewed 64 MiB bound')
        data=bytearray()
        for block in r.iter_content(2**20):
            ready(len(block));data.extend(block)
            if len(data)>cap: raise OverflowError('Native product exceeds bound')
        if declared and len(data)!=declared:raise OSError('Truncated source image')
        if expected and hashlib.sha256(data).hexdigest()!=expected:raise ValueError('Publisher SHA256 mismatch')
        tmp=path.with_name(path.name+'.part');tmp.write_bytes(data);tmp.replace(path)
        durable_json(path.with_name(path.name+'.http.json'),{'url':url,'headers':dict(r.headers),
            'sha256':hashlib.sha256(data).hexdigest(),'publisher_sha256':expected,'retrieved_utc':now()})
        return bytes(data)


def observed(row):
    group=row['GROUP_NAME']
    if not re.fullmatch(r'[A-Za-z0-9_.+\-]+',group):raise ValueError('Unsafe native group name')
    raslice=f'{int(row["GROUP_RA"]*1000):06d}'[:3]
    directory=STORE/'groups'/raslice/group;base=BASE+raslice+'/'+group+'/'
    sums=fetch(base+f'sga_2020_data_{raslice}_{group}.sha256sum',directory/'publisher.sha256sum',2**20)
    checks={}
    for line in sums.decode('ascii').splitlines():
        sha,name=line.split(maxsplit=1);name=name.lstrip('*')
        if not re.fullmatch('[a-f0-9]{64}',sha):raise ValueError('Invalid publisher checksum')
        checks[name]=sha
    jpg=group+'-largegalaxy-image-grz.jpg';fit=group+'-largegalaxy-image-r.fits.fz'
    if jpg not in checks or fit not in checks:raise ValueError('Publisher image/WCS checksum missing')
    original=fetch(base+jpg,directory/jpg,expected=checks[jpg])
    fetch(base+fit,directory/fit,expected=checks[fit])
    with Image.open(io.BytesIO(original)) as image:
        if image.width*image.height>16_000_000:raise OverflowError('Native mosaic exceeds reviewed 16-million-pixel display-processing bound')
        image.load()
        if image.format!='JPEG':raise ValueError('Native observation is not JPEG')
        rgb=np.asarray(image.convert('RGB'))
    with fits.open(directory/fit) as hdus:
        hdu=hdus[1] if isinstance(hdus[1],fits.CompImageHDU) else hdus[0]
        header=hdu.header.copy()
        if hdu.shape!=rgb.shape[:2]:raise ValueError('JPEG/FITS dimensions disagree')
        if header.get('IMTYPE')!='image' or header.get('CTYPE1')!='RA---TAN' or header.get('CTYPE2')!='DEC--TAN':
            raise ValueError('Unsupported native observation WCS/type')
    native=WCS(header).celestial
    diameter=row['D26'] if row['D26'] and row['D26']>0 else row['D25_LEDA']
    if not diameter or diameter<=0:raise ValueError('No supplied angular diameter')
    # Fit inside the actual observed footprint; no extrapolated sky pixels.
    fov=max(.001,diameter*1.25/60)
    w=WCS(naxis=2);w.wcs.ctype=['RA---TAN','DEC--TAN'];w.wcs.crval=[row['RA'],row['DEC']]
    w.wcs.crpix=[256.5,256.5];w.wcs.cd=np.array([[-fov/512,0],[0,fov/512]])
    yy,xx=np.mgrid[:512,:512];ra,dec=w.all_pix2world(xx,511-yy,0)
    x,y=native.all_world2pix(ra,dec,0);y=rgb.shape[0]-1-y
    valid=(x>=0)&(x<=rgb.shape[1]-1)&(y>=0)&(y<=rgb.shape[0]-1)&np.isfinite(x)&np.isfinite(y)
    if valid.mean()<.98:raise ValueError('Object framing extends beyond observed group footprint')
    transformed=np.stack([map_coordinates(rgb[:,:,i].astype(float),[y,x],order=1,mode='constant',cval=0) for i in range(3)],axis=-1)
    out=io.BytesIO();Image.fromarray(np.uint8(np.clip(np.rint(transformed),0,255))).save(out,format='JPEG',quality=95)
    data=out.getvalue()
    spec=importlib.util.spec_from_file_location('sga_qa',ROOT/'scripts/download_galaxy_images.py')
    qa=importlib.util.module_from_spec(spec);spec.loader.exec_module(qa)
    quality=qa.inspect_image(data)
    # Test the source->output->source astrometric round trip at real pixels.
    testx=np.array([255.5,100.,400.]);testy=np.array([255.5,100.,400.])
    a,d=w.all_pix2world(testx,testy,0);nx,ny=native.all_world2pix(a,d,0)
    a2,d2=native.all_pix2world(nx,ny,0);rx,ry=w.all_world2pix(a2,d2,0)
    error=float(np.max(np.hypot(rx-testx,ry-testy)))
    if error>1e-5:raise ValueError('Image WCS round-trip failure')
    sid=row['SGA_ID'];key=TAG+sid;sha=hashlib.sha256(data).hexdigest()
    relative=Path('images')/str(key//1024)/f'{key}-{sha}.jpg';path=STORE/relative
    ready(len(data));path.parent.mkdir(parents=True,exist_ok=True)
    if not path.exists():path.write_bytes(data)
    manifest=json.loads((WORK/'native-manifest.json').read_text())
    receipt={'format':'starmaps.galaxy-observation.v1','catalogue_id':'sga-2020','source_id':str(sid),
        'pgc':key,'native_pgc':row['PGC'],'render_key_policy':'2^62 + SGA_ID is internal only; not a PGC.',
        'ra_deg':row['RA'],'dec_deg':row['DEC'],'distance_mpc':None,'fov_deg':fov,
        'projection':'TAN','north_up_east_left':True,'image_path':str(relative),'image_sha256':sha,'bytes':len(data),
        'credit':'Siena Galaxy Atlas 2020 / DESI Legacy Imaging Surveys / Moustakas, Lang et al. (2023)',
        'policy_url':DOC+'#acknowledgments','license_url':'https://www.legacysurvey.org/acknowledgment/',
        'url':base+jpg,'band':'SGA-2020 observed DR9 grz colour composite','provider':'sga',
        'processing':'Display-only 512px TAN bilinear resampling of publisher-verified observed JPEG using publisher-verified r-band FITS WCS; JPEG vertical flip; no generated depth/detail.',
        'qa':dict(quality,wcs_roundtrip_error_pixels=error,valid_source_fraction=float(valid.mean())),
        'native_row':row,'native_catalogue_sha256':manifest['native_sha256'],'native_catalogue_path':str(STORE/'SGA-2020.fits'),
        'original_image_path':str(directory/jpg),'original_image_sha256':checks[jpg],
        'wcs_fits_path':str(directory/fit),'wcs_fits_sha256':checks[fit],
        'original_wcs_header':header.tostring(sep='\n',padding=False),'display_wcs_header':w.to_header().tostring(sep='\n',padding=False),
        'retrieved_utc':now()}
    dest=STORE/'verified'/str(key//1024)/f'{key}.json';dest.parent.mkdir(parents=True,exist_ok=True);durable_json(dest,receipt)
    return receipt


def status(db,phase,error=''):
    rows=dict(db.execute('SELECT state,count(*) FROM jobs GROUP BY state').fetchall())
    ids=[TAG+r[0] for r in db.execute("SELECT sga_id FROM jobs WHERE state='verified' ORDER BY sga_id")]
    result={'format':'starmaps.galaxy-imaging.v1','catalogue_id':'sga-2020','store':str(STORE),
        'phase':phase,'updated_utc':now(),'pid':os.getpid(),'counts':rows,'available_pgcs':ids,
        'verified_images':len(ids),'error':error,'current_default':'legacy','physical_free_floor_gib':10,
        'native_sha256':json.loads((WORK/'native-manifest.json').read_text())['native_sha256']}
    durable_json(WORK/'index.json',result)
    durable_json(WORK/'status.json',{k:v for k,v in result.items() if k!='available_pgcs'})
    return result


def run(limit=None):
    ready()
    with (WORK/'.runner.lock').open('a+') as lock:
        fcntl.flock(lock,fcntl.LOCK_EX|fcntl.LOCK_NB)
        db=sqlite3.connect(WORK/'queue.sqlite3');done=0
        while limit is None or done<limit:
            ready();status(db,'downloading')
            # Deterministic complete native-ID queue. Group originals are shared
            # between members; retries do not prevent new objects progressing.
            job=db.execute("SELECT sga_id,native FROM jobs WHERE state IN ('queued','retry') AND retry_after<=? ORDER BY attempts,sga_id LIMIT 1",(time.time(),)).fetchone()
            if not job:
                if db.execute("SELECT count(*) FROM jobs WHERE state='retry'").fetchone()[0]:
                    status(db,'provider_backoff');time.sleep(30);continue
                status(db,'queue_finished');return
            sid,native_row=job
            receipt=STORE/'verified'/str((TAG+sid)//1024)/f'{TAG+sid}.json'
            try:
                if receipt.exists():
                    r=json.loads(receipt.read_text())
                    if file_sha256(STORE/r['image_path'])!=r['image_sha256']:raise ValueError('Sealed SGA image corrupted')
                else:observed(json.loads(native_row))
                db.execute("UPDATE jobs SET state='verified',error='' WHERE sga_id=?",(sid,));done+=1
            except (requests.RequestException,OSError) as exc:
                # Storage STOP errors are handled by the supervisor, never marked
                # as bad scientific records. HTTP failures get bounded retries.
                ready();db.execute("UPDATE jobs SET state='retry',attempts=attempts+1,retry_after=?,error=? WHERE sga_id=?",(time.time()+1800,str(exc)[:500],sid))
                status(db,'provider_backoff',str(exc));time.sleep(10)
            except OverflowError as exc:
                db.execute("UPDATE jobs SET state='oversize_held',error=? WHERE sga_id=?",(str(exc),sid))
            except ValueError as exc:
                if any(s in str(exc) for s in ['checksum','corrupt','SHA256']):raise
                db.execute("UPDATE jobs SET state='quality_held',error=? WHERE sga_id=?",(str(exc),sid))
            db.commit();status(db,'downloading')
        status(db,'bounded_verification_complete')


if __name__=='__main__':
    p=argparse.ArgumentParser(description=__doc__);p.add_argument('command',choices=['native','prepare','run','status']);p.add_argument('--limit',type=int);a=p.parse_args()
    try:
        if a.command=='native': print(json.dumps(native(),indent=2))
        elif a.command=='prepare':print(json.dumps(prepare(),indent=2))
        elif a.command=='run':run(a.limit)
        else:print(json.dumps(status(sqlite3.connect(WORK/'queue.sqlite3'),'inspected'),indent=2))
    except ValueError as exc:
        durable_json(WORK/'scientific-review-blocker.json',{'stage':a.command,'error':str(exc),'updated_utc':now(),'native_data_retained':True})
        raise
