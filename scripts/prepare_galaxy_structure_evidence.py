#!/usr/bin/env python3
"""Publish bounded, source-linked 3D tracers; never infer or sample galaxy depth.

Reuses native MW files; downloads only two small published OGLE tables if absent.
Original files are immutable. Run .venv/bin/python scripts/prepare_galaxy_structure_evidence.py.
"""
from collections import Counter
from datetime import datetime, timezone
import hashlib
import json
import math
from pathlib import Path
import urllib.request

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / 'datasets/galaxy-structure-evidence'
MATRIX = ((-.0548755604162154, -.8734370902348850, -.4838350155487132),
          (.4941094278755837, -.4448296299600112, .7469822444972189),
          (-.8676661490190047, -.1980763734312015, .4559837761750669))

def sha(b): return hashlib.sha256(b).hexdigest()
def read_json(p): return json.loads(p.read_bytes())
def write_json(p, x):
    p.parent.mkdir(parents=True, exist_ok=True)
    temp = p.with_suffix('.tmp')
    temp.write_text(json.dumps(x, separators=(',', ':'), allow_nan=False) + '\n')
    temp.replace(p)

def fetch(name, section, table):
    p = OUT / 'raw' / (name + '.dat')
    receipt = p.with_suffix('.http.json')
    if not p.exists():
        url = f'https://ogle.astrouw.edu.pl/cont/4_main/str/{section}/{table}'
        with urllib.request.urlopen(url, timeout=30) as r:
            data = r.read(8 * 1024**2 + 1)
            if len(data) > 8 * 1024**2: raise ValueError('Table size cap')
            record = dict(url=url, final_url=r.url, bytes=len(data), sha256=sha(data),
                          retrieved_utc=datetime.now(timezone.utc).isoformat(), headers=dict(r.headers))
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_bytes(data); write_json(receipt, record)
    data = p.read_bytes()
    if sha(data) != read_json(receipt)['sha256']: raise ValueError('Original table changed')
    return p, data

def direction(ra, dec):
    a, d = math.radians(ra), math.radians(dec)
    return [math.cos(d)*math.cos(a), math.cos(d)*math.sin(a), math.sin(d)]

def sexa(text, hours=False):
    a, b, c = map(float, text.split(':'))
    return (-1 if text.startswith('-') else 1) * (abs(a)+b/60+c/3600) * (15 if hours else 1)

def ogle(data, source):
    rows = []
    cep = source == 'ogle-cepheids-2016'
    for number, line in enumerate(data.decode('ascii').splitlines(), 1):
        if not line.strip() or line.startswith('#'): continue
        cells = line.split()
        if len(cells) != (19 if cep else 18): raise ValueError(f'Bad table row {number}')
        host, ident = cells[:2]
        if host not in ('LMC','SMC','MBR'): raise ValueError('Unknown native host')
        ai, di = (7,9) if cep else (8,10)
        ra, dec = sexa(cells[ai], True), sexa(cells[ai+1])
        distance, error = float(cells[di]), float(cells[di+1])
        if not (0 <= ra < 360 and -90 <= dec <= 90 and distance > 0 and error > 0):
            raise ValueError('Invalid native position/error')
        rows.append(dict(id=ident, host=host, source=source, method='standard_candle',
                         ra_deg=ra, dec_deg=dec, distance_mpc=distance/1000,
                         error_mpc=error/1000, xyz_mpc=[v*distance/1000 for v in direction(ra,dec)],
                         eligible=error/distance <= .1, native_line=number))
    expected = {'LMC':4222,'SMC':4654,'MBR':9} if cep else {'LMC':19401,'SMC':3458}
    if dict(Counter(r['host'] for r in rows)) != expected: raise ValueError('Incomplete OGLE publication')
    return rows

def main():
    rows, sources = [], []
    for name, section, table, paper in [
        ('ogle-cepheids-2016','3_dim_str','table3.dat','https://arxiv.org/abs/1602.09141'),
        ('ogle-rrlyrae-2017','3_dim_rrl','table2.dat','https://arxiv.org/abs/1611.02709')]:
        p, data = fetch(name,section,table)
        native = ogle(data,name); rows.extend(native)
        sources.append(dict(id=name, file=str(p.relative_to(ROOT)), sha256=sha(data),
                            rows=len(native), paper=paper,
                            page=f'https://ogle.astrouw.edu.pl/cont/4_main/str/{section}/'))
    for relative, source in [('cepheid-tracers/processed/v1','skowron2025'),('maser-tracers/processed/v1','radio-parallax')]:
        folder = ROOT/'datasets'/relative
        manifest = read_json(folder/'manifest.json'); data = (folder/'tracers.json').read_bytes()
        if manifest['status'] != 'verified' or sha(data) != manifest['sha256']: raise ValueError('MW source changed')
        export = json.loads(data)
        if source == 'skowron2025':
            for r in export['rows']:
                gal = direction(r['glon_deg'],r['glat_deg'])
                icrs = [sum(MATRIX[j][i]*gal[j] for j in range(3)) for i in range(3)]
                d, e = r['distance_pc']/1e6, r['reported_distance_error_pc']/1e6
                rows.append(dict(id=r['id'],host='MW',source=source,method='standard_candle',
                    ra_deg=math.degrees(math.atan2(icrs[1],icrs[0]))%360,dec_deg=math.degrees(math.asin(icrs[2])),
                    distance_mpc=d,error_mpc=e,xyz_mpc=[v*d for v in icrs],
                    eligible=r.get('quality_q') is not None and r['quality_q'] < 5 and 0 < d <= .05 and 0 < e/d <= .1))
        else:
            for r in export['entries']:
                if r['distance_pc'] is None: continue
                p, e = r['parallax_mas'],r['parallax_error_mas']
                rows.append(dict(id=r['id'],host='MW',source=r['catalogue'],method='geometric',
                    ra_deg=r['ra_deg'],dec_deg=r['dec_deg'],distance_mpc=r['distance_pc']/1e6,
                    error_mpc=(1000*e/p**2)/1e6,xyz_mpc=[v/1e6 for v in r['position_icrs_pc']],
                    eligible=r['parallax_snr'] >= 5 and (r['catalogue']=='reid2019' or r['native_type']=='SFR')))
        sources.append(dict(id=source,file=str((folder/'tracers.json').relative_to(ROOT)),sha256=sha(data),rows=len(export.get('rows',export.get('entries',[])))))
    if len({r['source']+':'+r['id'] for r in rows}) != len(rows): raise ValueError('Duplicate source identity')
    # Independent Astropy transform of every point: catches RA-hour, sign,
    # kpc/Mpc and Galactic/equatorial frame mistakes before publishing.
    import astropy.units as u
    from astropy.coordinates import SkyCoord
    worst = 0.
    for r in rows:
        c=SkyCoord(ra=r['ra_deg']*u.deg,dec=r['dec_deg']*u.deg,distance=r['distance_mpc']*u.Mpc)
        xyz=c.cartesian.xyz.to_value(u.Mpc)
        worst=max(worst,max(abs(float(xyz[i])-r['xyz_mpc'][i]) for i in range(3)))
    if worst > 1e-10: raise ValueError('Independent coordinate verification failed')
    out=dict(format='starmaps.galaxy-structure-evidence.v1',coordinate_frame='ICRS',units='Mpc',
             notes='Published point estimates, no jitter, centring shifts, depth scaling or synthetic fill. Samples are population-selected and incomplete. Reported errors are not full systematic uncertainty.',sources=sources,rows=rows)
    write_json(OUT/'processed/v1/tracers.json',out)
    totals=Counter(r['source'] for r in rows); admitted=Counter(r['source'] for r in rows if r['eligible'])
    write_json(OUT/'processed/v1/manifest.json',dict(format=out['format'],status='verified',file='tracers.json',
        sha256=sha((OUT/'processed/v1/tracers.json').read_bytes()),rows=len(rows),source_counts=totals,eligible_counts=admitted,
        independent_coordinate_max_error_mpc=worst,sources=sources))
    print(json.dumps(dict(rows=len(rows),sources=totals,eligible=admitted,independent_coordinate_max_error_mpc=worst),indent=2))

if __name__ == '__main__': main()
