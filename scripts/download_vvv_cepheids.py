#!/usr/bin/env python3
"""Preserve the five publisher-linked Dekany 2019 native tables separately."""
from collections import Counter
from datetime import datetime, timezone
import json
from pathlib import Path
import re
import sys
from urllib.parse import urljoin

import duckdb
import numpy as np
import pyarrow as pa
import pyarrow.parquet as pq
import requests
from astropy.table import Table
from bs4 import BeautifulSoup

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'src'))
from starmaps.gaia_async import durable_json
from starmaps.galactic_acquisition import guard, literal
from starmaps.hipparcos_download import file_sha256
from starmaps.maser_tracers import fetch
from starmaps.starhorse_download import native_equal

WORK = ROOT / 'datasets/vvv-cepheids'
STAGE = Path('/Volumes/STARMAP/starmaps-data/catalogues/download-cache/vvv-cepheids')
PUBLISHER = 'https://iopscience.iop.org/article/10.3847/1538-4357/ab3b60'
OGLE = 'https://ogle.astrouw.edu.pl/ogle/ogle4/OCVS/Cepheid_Misclassifications/'


def parse_native(path):
    text = path.read_text()
    definitions = []
    for line in text.splitlines():
        match = re.match(r'^\s*(\d+)-\s*(\d+)\s+([AIFE]\d+(?:\.\d+)?)\s+(\S+)\s+(\S+)\s+(.*)', line)
        if match:
            start, end, kind, unit, name, description = match.groups()
            definitions.append((int(start)-1, int(end), kind, unit, name, description))
    original = Table.read(path, format='ascii.mrt')
    if [d[4] for d in definitions] != original.colnames:
        raise ValueError('Native field-map and independently decoded columns differ')
    lines = text.splitlines()
    boundary = max(i for i, line in enumerate(lines) if len(line)>20 and set(line)=={'-'})
    body = [line for line in lines[boundary+1:] if line.strip()]
    if len(body) != len(original):
        raise ValueError('Native byte-record count differs from independent parser')
    rows = []
    for index, line in enumerate(body):
        row = {}
        for start, end, kind, unit, name, description in definitions:
            cell = line[start:end].strip()
            value = None if not cell else cell if kind[0]=='A' else int(cell) if kind[0]=='I' else float(cell)
            actual = original[name][index]
            actual = None if np.ma.is_masked(actual) else actual.item() if hasattr(actual, 'item') else actual
            if value != actual:
                raise ValueError(f'Native value differs at record {index}, column {name}')
            row[name] = value
        row['raw_record'] = line
        rows.append(row)
    fields = [pa.field(name, pa.string() if kind[0]=='A' else pa.int64() if kind[0]=='I' else pa.float64(),
                      metadata={'native_format':kind, 'unit':unit, 'description':description})
              for _, _, kind, unit, name, description in definitions]
    fields.append(pa.field('raw_record', pa.string()))
    schema = pa.schema(fields, metadata={
        'publication_doi':'10.3847/1538-4357/ab3b60', 'native_file':path.name,
        'classification':'Original 2019 classifications, not independently certified; retain separate OGLE review.',
        'uncertainties':'Statistical and systematic errors remain distinct native measurements, not posterior quantiles.',
        'table_identity':'Table 1 is a mixed training set; tables 4,7,8 share native object IDs; table 5 is repeated photometry.',
        'source_notes':'Full byte definitions, notes and references remain in the unchanged raw MRT.'})
    return pa.Table.from_pylist(rows, schema=schema)


def parse_ogle_review(raw, coordinate_table):
    coordinates = {str(r['ID']):r for r in coordinate_table.to_pylist()}
    rows = []; counts = {}
    for label in ['CC', 'CC_CAND', 'ECL', 'MISC', 'SPOT', 'T2CEP']:
        path = raw/f'ogle-{label}.list'; count = 0
        for line_number, line in enumerate(path.read_text().splitlines(), 1):
            if not line.strip(): continue
            cells = line.split()
            if len(cells) != 7: raise ValueError('Changed native OGLE review columns')
            # The primary dossier explicitly identifies column FIVE as the
            # Dekany object ID. Column one is a different native index.
            identity = str(int(cells[4]))
            if identity not in coordinates:
                raise ValueError('Missing published review association')
            r = coordinates[identity]
            ra = (r['RAh']+r['RAm']/60+r['RAs']/3600)*15
            dec = (r['DEd']+r['DEm']/60+r['DEs']/3600)*(-1 if r['DE-']=='-' else 1)
            h,m,s = [float(v) for v in cells[5].split(':')]
            review_ra = (h+m/60+s/3600)*15
            d,m,s = [float(v) for v in cells[6].split(':')]
            review_dec = (abs(d)+m/60+s/3600)*(-1 if cells[6].startswith('-') else 1)
            if abs(ra-review_ra)*3600>.16 or abs(dec-review_dec)*3600>.11:
                raise ValueError('Explicit review ID conflicts with native sky coordinates')
            rows.append({'native_object_id':identity, 'review_class':label,
                         'native_first_column':int(cells[0]), 'native_ogle_id':cells[1],
                         'native_period_days':float(cells[2]), 'native_fourth_column':int(cells[3]),
                         'native_ra':cells[5], 'native_dec':cells[6], 'raw_record':line,
                         'source_file':path.name, 'native_review_line_number':line_number,
                         'non_cepheid_in_ogle_review':label in ['ECL','MISC','SPOT']})
            count+=1
        counts[label] = count
    result = pa.Table.from_pylist(rows).replace_schema_metadata({
        'source':OGLE+'Dekany_et_al_VVV/',
        'association':'Explicit Dekany ID in column 5 of the primary OGLE lists; native ICRS coordinates independently agree.',
        'scope':'Only the optically reviewed subset. Missing review is unknown, never confirmation or rejection.',
        'native_period_days_unit':'d'})
    return result, counts


def build():
    guard(WORK, 32*2**20); guard(STAGE, 32*2**20)
    raw = WORK/'raw'; raw.mkdir(parents=True, exist_ok=True)
    plan = json.loads((WORK/'transfer-plan.json').read_text())
    fetch(PUBLISHER, raw/'publisher.html', STAGE)
    soup = BeautifulSoup((raw/'publisher.html').read_text(), 'html.parser')
    linked = {urljoin(PUBLISHER, a['href']) for a in soup.find_all('a', href=True)
              if re.search(r'apjab3b60t\d+_mrt.txt$', a['href'])}
    if linked != {item['url'] for item in plan['items']}:
        raise ValueError('Pinned inventory no longer equals the explicitly linked publisher tables')
    products = []; tables = {}
    out = WORK/'processed/v1'; out.mkdir(parents=True, exist_ok=True)
    for item in plan['items']:
        path = raw/item['url'].rsplit('/', 1)[1]
        if not path.exists():
            # The photometric time series is 7.72 MB, exceeding the small-page
            # helper's 4-MiB limit. Its separate exact-size plan bounds this GET.
            if item['bytes'] > 16*2**20:
                raise ValueError('Native product exceeds the reviewed bounded plan')
            guard(STAGE, item['bytes']*3); guard(raw.parent, item['bytes']*3)
            target = STAGE/path.name
            with requests.get(item['url'], stream=True, headers={
                    'If-Match':item['etag'], 'Accept-Encoding':'identity'}, timeout=(10,40)) as response:
                response.raise_for_status()
                if response.headers.get('ETag') != item['etag'] or int(response.headers['Content-Length']) != item['bytes']:
                    raise ValueError('Publisher object differs from pinned native size/version')
                partial = target.with_suffix('.txt.part'); size = 0
                with partial.open('wb') as stream:
                    for block in response.iter_content(64*1024):
                        guard(STAGE, 2**20); guard(raw, 2**20)
                        size += len(block)
                        if size > item['bytes']: raise ValueError('Oversized native table')
                        stream.write(block)
                if size != item['bytes']: raise ValueError('Truncated native table')
                partial.replace(target)
                receipt = {**item, 'sha256':file_sha256(target), 'http_status':response.status_code,
                           'final_url':response.url, 'headers':dict(response.headers),
                           'retrieved_utc':datetime.now(timezone.utc).isoformat()}
                durable_json(target.with_suffix('.txt.http.json'), receipt)
            # Cached transport reuses and checks those bytes without another GET.
            fetch(item['url'], path, STAGE)
        receipt = json.loads(path.with_suffix('.txt.http.json').read_text())
        if path.stat().st_size != item['bytes'] or receipt['sha256'] != file_sha256(path):
            raise ValueError('Retained native bytes disagree with the immutable receipt')
        if requests.structures.CaseInsensitiveDict(receipt['headers']).get('ETag') != item['etag']:
            raise ValueError('Retained native version differs from the plan')
        number = int(re.search(r't(\d+)_mrt', path.name).group(1))
        table = parse_native(path)
        dest = out/f'table{number}.parquet'
        pq.write_table(table, dest, compression='zstd')
        if not native_equal(table, pq.read_table(dest)):
            raise ValueError('Native values, nulls or unit metadata changed in conversion')
        tables[number] = table
        products.append({'table':number, 'rows':len(table), 'columns':len(table.schema),
                         'path':str(dest), 'sha256':file_sha256(dest), 'native_receipt':receipt})
    conflicts = []
    for number in [4,7,8]:
        t = tables[number]
        if len(t) != 1294 or [int(v) for v in t['ID'].to_pylist()] != list(range(1,1295)):
            raise ValueError('Incomplete, duplicated or changed published object IDs')
        for index, (coordinate_class, measurement_class) in enumerate(zip(
                tables[4]['Class'].to_pylist(), t['Class'].to_pylist())):
            if coordinate_class != measurement_class:
                conflicts.append({'native_object_id':str(index+1), 'measurement_table':number,
                                  'table4_class':coordinate_class, 'measurement_class':measurement_class})
    fetch(OGLE, raw/'ogle-index.html', STAGE)
    soup = BeautifulSoup((raw/'ogle-index.html').read_text(), 'html.parser')
    urls = {urljoin(OGLE,a['href']) for a in soup.find_all('a',href=True) if 'Dekany_et_al_VVV/' in a['href']}
    if len(urls) != 1: raise ValueError('No unambiguous publisher-linked OGLE classification review')
    review_url = urls.pop(); fetch(review_url, raw/'ogle-dekany-review.html', STAGE)
    soup = BeautifulSoup((raw/'ogle-dekany-review.html').read_text(), 'html.parser')
    review_files = {a['href'] for a in soup.find_all('a',href=True) if a['href'].endswith(('.list','.dossier'))}
    expected = {name+'.list' for name in ['CC','CC_CAND','ECL','MISC','SPOT','T2CEP']} | {'Dekany_et_al_VVV.dossier'}
    if review_files != expected: raise ValueError('Changed OGLE classification-review inventory')
    for name in sorted(review_files): fetch(urljoin(review_url,name),raw/('ogle-'+name),STAGE)
    review, review_counts = parse_ogle_review(raw, tables[4])
    review_path = out/'ogle-classification-review.parquet';pq.write_table(review,review_path,compression='zstd')
    if not native_equal(review,pq.read_table(review_path)):raise ValueError('Review values changed in conversion')
    temporary = WORK/'catalogues.building.duckdb'
    if temporary.exists(): temporary.unlink()
    with duckdb.connect(str(temporary)) as db:
        for item in products:
            db.execute(f'CREATE VIEW native_table{item["table"]} AS SELECT * FROM read_parquet({literal(item["path"])})')
        db.execute(f'CREATE VIEW ogle_classification_review AS SELECT * FROM read_parquet({literal(review_path)})')
        db.execute("CREATE VIEW ogle_review_by_object AS SELECT native_object_id, CASE WHEN count(DISTINCT review_class)=1 THEN min(review_class) ELSE NULL END review_class, count(DISTINCT review_class)>1 conflicting_review_classes, count(*) native_review_rows, bool_or(non_cepheid_in_ogle_review) non_cepheid_in_ogle_review FROM ogle_classification_review GROUP BY native_object_id")
        db.execute("CREATE VIEW catalogue_objects AS SELECT 'dekany2019-vvv' catalogue_id, a.ID native_object_id, a.Class native_coordinate_table_class, b.Class native_distance_table_class, a.Class<>b.Class classification_conflict, r.review_class, r.conflicting_review_classes, r.native_review_rows, r.non_cepheid_in_ogle_review, TRUE held_for_membership_review FROM native_table4 a JOIN native_table8 b ON CAST(a.ID AS INTEGER)=b.ID LEFT JOIN ogle_review_by_object r ON a.ID=r.native_object_id")
        db.execute("CREATE VIEW distance_measurements AS SELECT CAST(ID AS VARCHAR) native_object_id, Class native_distance_table_class, 'J,Ks' method, \"d(JK)\" distance_kpc, \"d(JK)staterr\" statistical_error_kpc, \"d(JK)syserr\" systematic_error_kpc FROM native_table8 UNION ALL SELECT CAST(ID AS VARCHAR), Class, 'H,Ks', \"d(HK)\", \"d(HK)staterr\", \"d(HK)syserr\" FROM native_table8")
        if db.execute('SELECT count(*), count(DISTINCT native_object_id) FROM catalogue_objects').fetchone() != (1294,1294):
            raise ValueError('Review multiplicity inflated catalogue object identities')
        db.execute('CHECKPOINT')
    temporary.replace(WORK/'catalogues.duckdb')
    manifest = {'status':'verified_native_measurements', 'publication_doi':'10.3847/1538-4357/ab3b60',
                'native_objects':1294, 'tables':products, 'native_bytes':plan['native_bytes'],
                'all_values_independently_decoded_and_roundtrip_checked':True,
                'native_class_counts':dict(Counter(tables[4]['Class'].to_pylist())),
                'native_class_counts_by_table':{str(n):dict(Counter(tables[n]['Class'].to_pylist())) for n in [4,7,8]},
                'native_classification_conflicts':conflicts,
                'classification_review_url':review_url,
                'classification_review_status':'Primary OGLE lists are separately indexed by their explicit native Dekany IDs with independent coordinate checks. All original classifications/measurements remain unchanged. No distance model is accepted for an object independently labelled non-Cepheid; unreviewed sources remain unknown.',
                'ogle_review_class_counts':review_counts, 'ogle_review_rows':len(review),
                'ogle_review_unique_native_objects':len(set(review['native_object_id'].to_pylist())),
                'ogle_review_sha256':file_sha256(review_path),
                'ogle_review_scope_warning':'The dossier reports about 55% Cepheid purity only for its optically checked I<19 subset, not for the full NIR catalogue. Do not extrapolate or silently replace native labels.',
                'not_rendered_or_matched_to_Gaia':True, 'current_default':'legacy',
                'limits':'Counts are catalogue entries, not additional independent stars. Training objects and repeated photometry are separate. No distances, uncertainty percentiles, missing colours or arm curves are invented.'}
    durable_json(WORK/'manifest.json',manifest)
    print(json.dumps({k:v for k,v in manifest.items() if k!='tables'},indent=2))


if __name__ == '__main__':
    build()
