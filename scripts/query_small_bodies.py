#!/usr/bin/env python3
"""Read-only, bounded selections from the verified local JPL SBDB database."""
import argparse
import json
from pathlib import Path
import sys

import duckdb

ROOT=Path(__file__).resolve().parents[1]


def select(search='',orbit_class='',neo=False,limit=25,offset=0):
    work=ROOT/'datasets/jpl-sbdb'
    m=json.loads((work/'manifest.json').read_text())
    if m.get('status')!='verified_complete' or not m.get('identity_census_exact'):
        raise ValueError('JPL database is not yet completeness-verified')
    if not 1<=limit<=100 or offset<0:raise ValueError('Bounded query limit must be 1..100 and offset >=0')
    plan=json.loads((work/'plan.json').read_text())
    where=[];params=[]
    if search:
        where.append('(contains(lower(full_name),lower(?)) OR contains(pdes,?) OR spkid=?)');params.extend([search,search,search])
    if orbit_class:where.append('class=?');params.append(orbit_class)
    if neo:where.append("neo='Y'")
    clause=' WHERE '+' AND '.join(where) if where else ''
    database = Path(m['database'])
    old_root = Path('/Volumes/Samsung_T5/starmaps')
    if database.is_relative_to(old_root):
        database = (ROOT / 'datasets').resolve().parent / 'catalogues' / database.relative_to(old_root)
    with duckdb.connect(str(database), read_only=True) as db:
        # The transferred database stores absolute Parquet paths in its view.
        # Shadow it only for this connection, using the sealed product list.
        if database != Path(m['database']):
            products = [str(database.parent / Path(name).relative_to(Path(m['database']).parent))
                        for name in m['products']]
            db.register('relocated_scalars', db.read_parquet(products))
            columns = []
            for field in plan['fields']:
                name = '"' + field.replace('"', '""') + '"'
                columns.append(f"json_extract_string({name}, '$') AS {name}")
            db.execute("CREATE TEMP VIEW native_measurements AS SELECT "
                       + ','.join(columns) + " FROM relocated_scalars")
        total=db.execute('SELECT count(*) FROM native_measurements'+clause,params).fetchone()[0]
        cursor=db.execute('SELECT * FROM native_measurements'+clause+' ORDER BY CAST(spkid AS BIGINT) LIMIT ? OFFSET ?',params+[limit,offset])
        names=[column[0] for column in cursor.description]
        rows=[dict(zip(names,row)) for row in cursor.fetchall()]
    return {'catalogue_id':m['catalogue_id'],'total_matching':total,'offset':offset,'rows':rows,
        'field_metadata':plan['field_metadata'],'verified_utc':m['verified_utc'],'atomic_snapshot':False,
        'note':'Full-precision source measurements. epoch,tp: JD TDB; distances au; angles deg. Osculating elements are not current ephemerides. Native nulls remain missing; covariance is not reconstructed.'}


if __name__=='__main__':
    p=argparse.ArgumentParser(description=__doc__);p.add_argument('--search',default='');p.add_argument('--class',dest='orbit_class',default='');p.add_argument('--neo',action='store_true');p.add_argument('--limit',type=int,default=25);p.add_argument('--offset',type=int,default=0);a=p.parse_args()
    try:print(json.dumps(select(a.search,a.orbit_class,a.neo,a.limit,a.offset),ensure_ascii=False))
    except Exception as e:print(json.dumps({'error':str(e)}));sys.exit(1)
