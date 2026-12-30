#!/usr/bin/env python3
"""Publish a disposable, count-preserving galaxy octree; never decode images.

Run with the repository .venv (requirements-catalog.txt). Publications are
immutable generations: index.json is replaced only after every check succeeds.
The app runs this on a background process when the source fingerprint changes.
"""
import argparse
import csv
import fcntl
import hashlib
import json
import math
import os
from pathlib import Path
import shutil
import struct
import tempfile

import duckdb
import numpy as np
import pyarrow as pa
import pyarrow.ipc as ipc

ROOT = Path(__file__).resolve().parents[1]
VERSION = 'starmaps.unified-galaxies.v1.4'
SOURCES = {'hecate': 1, 'ned': 2, 'glade': 4, 'sga': 8}
RECORD = np.dtype([('xyz', '<f4', 3), ('radius', '<f4'), ('id', '<u8'),
                   ('locator', '<u8'), ('masks', '<u2'), ('source', 'u1'),
                   ('method', 'u1'), ('nearest', 'u1'), ('members', 'u1'), ('pad', 'u1', 2)])
SHAPE = struct.Struct('<QQQddffffI4x')
NODE = struct.Struct('<6d40IQI8I4x')
assert RECORD.itemsize == 40 and SHAPE.size == 64 and NODE.size == 256


def digest(path):
    with Path(path).open('rb') as stream:
        return hashlib.file_digest(stream, 'sha256').hexdigest()


def inputs(index):
    sources = json.loads(index.read_text())['collections']
    sga = ROOT / 'datasets/sga-2020/render-source.json'
    if sga.exists() and not any(s['source'] == 'sga' for s in sources):
        sources.append(json.loads(sga.read_text()))
    old_root = Path('/Volumes/Samsung_T5/starmaps')
    for source in sources:
        for part in source['parts']:
            for key in ('path', 'source_parquet'):
                if key in part and Path(part[key]).is_relative_to(old_root):
                    relative = Path(part[key]).relative_to(old_root)
                    part[key] = str(Path('/Volumes/STARMAP/starmaps-data/catalogues') / relative)
    return sources


def mounted_path(name):
    # Keep logical locators in generation hashes and persistent cache metadata.
    path = Path(name)
    logical = Path('/Volumes/STARMAP/starmaps-data')
    if path.is_relative_to(logical):
        return (ROOT / 'datasets').resolve(strict=True).parent / path.relative_to(logical)
    return path


def fingerprint(sources, atlas, hecate):
    # Native geometry is a separate dependency from the numeric publications.
    value = [VERSION, sources, digest(atlas) if atlas.exists() else None,
             digest(hecate) if hecate.exists() else None]
    return hashlib.sha256(json.dumps(value, sort_keys=True).encode()).hexdigest()


def normal_name(value):
    # Only exact supplied identifiers, case and whitespace normalised. No
    # positional-only matches and no fuzzy interpretation of component names.
    return ''.join((value or '').upper().split())


def stage(con, sources):
    con.execute('''CREATE TABLE raw(source UTINYINT, locator UBIGINT, native_id VARCHAR,
        name VARCHAR, aliases VARCHAR, ra DOUBLE, dec DOUBLE, d DOUBLE, error DOUBLE,
        flags USMALLINT, method UTINYINT, native_method VARCHAR)''')
    parts, inventory = [], []
    columns = ['native_id', 'native_name', 'native_aliases', 'ra_deg', 'dec_deg',
               'distance_mpc', 'error_mpc', 'flags', 'method', 'native_method', 'kind']
    for source in sources:
        if source['source'] not in SOURCES:
            continue
        count = galaxies = 0
        for part in source['parts']:
            temp_path = Path(con.execute("SELECT current_setting('temp_directory')").fetchall()[0][0])
            reserve = min(8 * 2**30, max(64 * 2**20, sum(s['records'] for s in sources) * 512))
            if shutil.disk_usage(temp_path if temp_path.exists() else temp_path.parent).free < reserve:
                raise OSError('Insufficient free working space for unified map preparation; existing index retained')
            path = mounted_path(part['path'])
            if not path.exists():
                raise FileNotFoundError(f'Catalogue storage unavailable: {path}')
            if path.stat().st_size != part['bytes'] or digest(path) != part['sha256']:
                raise ValueError(f'Catalogue publication changed: {path}')
            part_id = len(parts)
            parts.append(dict(path=part['path'], sha256=part['sha256'], source=SOURCES[source['source']]))
            with pa.memory_map(str(path), 'r') as mapped:
                schema = ipc.open_file(mapped).schema
                reader = ipc.open_file(mapped, options=ipc.IpcReadOptions(
                    included_fields=[schema.get_field_index(n) for n in columns]))
                for batch_id in range(reader.num_record_batches):
                    assert part_id < 65536 and batch_id < 65536
                    b = reader.get_batch(batch_id)
                    count += b.num_rows
                    keep = np.asarray(b.column('kind')) == 0
                    galaxies += int(keep.sum())
                    locations = (np.uint64(part_id) << np.uint64(48)) | (np.uint64(batch_id) << np.uint64(32)) | np.arange(b.num_rows, dtype=np.uint64)
                    data = [pa.array(np.full(b.num_rows, SOURCES[source['source']], dtype=np.uint8)), pa.array(locations)]
                    data += [b.column(n) for n in columns[:-1]]
                    table = pa.table(data, names=['source', 'locator', 'native_id', 'name', 'aliases', 'ra', 'dec', 'd', 'error', 'flags', 'method', 'native_method']).filter(pa.array(keep))
                    con.register('incoming', table)
                    con.execute('INSERT INTO raw SELECT * FROM incoming')
                    con.unregister('incoming')
            print(f"Indexed {source['source']} part {part_id + 1}", flush=True)
        assert count == source['records'] and galaxies == source['galaxy_records']
        inventory.append(dict(source=source['source'], records=count, galaxy_records=galaxies))
    con.execute('CREATE TABLE sga_pgcs(native_id VARCHAR,pgc UBIGINT)')
    # SGA's render aliases are galaxy names, not PGC cross-identifiers. Use the
    # explicit native PGC column; never invent a name/position-only SGA link.
    for source in sources:
        if source['source'] == 'sga':
            for part in source['parts']:
                native = mounted_path(part.get('source_parquet', 'not-present'))
                if native.exists():
                    import pyarrow.parquet as pq
                    assert digest(native) == part['source_parquet_sha256']
                    table = pq.read_table(native, columns=['SGA_ID', 'PGC'])
                    con.register('sga_identifiers', table)
                    con.execute('INSERT INTO sga_pgcs SELECT SGA_ID::VARCHAR,PGC FROM sga_identifiers WHERE PGC>0').fetchall()
                    con.unregister('sga_identifiers')
    return parts, inventory


def link(con):
    con.execute('''ALTER TABLE raw ADD COLUMN key VARCHAR;
        UPDATE raw SET key = source::VARCHAR || ':' || native_id || ':' || locator::VARCHAR;
        CREATE MACRO norm(s) AS regexp_replace(upper(coalesce(s,'')), '\\s+', '', 'g');
        CREATE MACRO same_sky(a,b,c,d) AS
          sin(radians(b))*sin(radians(d))+cos(radians(b))*cos(radians(d))*cos(radians(a-c)) >= cos(radians(30./3600.));
        CREATE TABLE hecate AS SELECT *, try_cast(native_id AS UBIGINT) pgc FROM raw WHERE source=1
          QUALIFY count(*) OVER(PARTITION BY native_id)=1;
        UPDATE raw SET key='PGC:' || h.pgc::VARCHAR FROM hecate h
          WHERE raw.source=1 AND raw.locator=h.locator AND h.pgc>0;
        CREATE TABLE names AS SELECT norm(alias) alias, r.key, r.ra, r.dec FROM raw r,
          unnest(string_split(coalesce(r.aliases,'') || '|' || coalesce(r.name,''),'|')) t(alias)
          WHERE source=1 AND length(norm(alias))>0 AND norm(alias)!='-'
          QUALIFY count(*) OVER(PARTITION BY norm(alias))=1;
        UPDATE raw SET key=n.key FROM names n WHERE source=2 AND norm(native_id)=n.alias
          AND native_id IN (SELECT native_id FROM raw WHERE source=2 GROUP BY native_id HAVING count(*)=1)
          AND same_sky(raw.ra,raw.dec,n.ra,n.dec);
        CREATE TABLE ned_names AS SELECT norm(native_id) alias,key,ra,dec FROM raw WHERE source=2
          QUALIFY count(*) OVER(PARTITION BY norm(native_id))=1;
        CREATE TABLE pgcs AS SELECT source,locator,
          coalesce((SELECT p.pgc FROM sga_pgcs p WHERE raw.source=8 AND p.native_id=raw.native_id),
            try_cast(regexp_extract(aliases, '(?:^|\\|)PGC ([0-9]+)(?:\\||$)',1) AS UBIGINT)) pgc FROM raw WHERE source IN (4,8);
        CREATE TABLE unique_pgcs AS SELECT * FROM pgcs WHERE pgc>0
          QUALIFY count(*) OVER(PARTITION BY source,pgc)=1;
        UPDATE raw SET key=h.key FROM unique_pgcs p, raw h WHERE raw.source=p.source AND raw.locator=p.locator
          AND h.source=1 AND try_cast(h.native_id AS UBIGINT)=p.pgc
          AND h.key LIKE 'PGC:%' AND same_sky(raw.ra,raw.dec,h.ra,h.dec);
        UPDATE raw SET key=n.key FROM ned_names n WHERE source=4 AND raw.key LIKE '4:%'
          AND norm(name)=n.alias AND same_sky(raw.ra,raw.dec,n.ra,n.dec);
        CREATE TABLE identities AS SELECT key,row_number() OVER(ORDER BY key)::UBIGINT id,
          bit_or(source)::UTINYINT members FROM raw GROUP BY key;
        CREATE TABLE solutions AS SELECT r.locator,r.source,i.id,i.members,r.ra,r.dec,r.d,r.method,
          CASE WHEN method=1 OR (source=1 AND native_method IN ('N','C','Cv')) THEN 0 ELSE 1 END direct_rank
          FROM raw r JOIN identities i USING(key)
          WHERE (flags & 11)=3 AND isfinite(d) AND d>0 AND isfinite(ra) AND isfinite(dec)
          AND ra>=0 AND ra<360 AND abs(dec)<=90
          AND ((flags & 4)=0 OR method=1)
          AND NOT (d<2 AND method IN (2,3,4) AND (NOT isfinite(error) OR error>d*.3))
          QUALIFY row_number() OVER(PARTITION BY i.id,r.source ORDER BY direct_rank,r.locator)=1;
        CREATE TABLE ranked AS SELECT *,coalesce(bit_or(source) OVER(PARTITION BY id
          ORDER BY direct_rank,CASE WHEN method=3 THEN 2 WHEN method IN (0,2) THEN 0 ELSE 1 END,source,locator
          ROWS BETWEEN UNBOUNDED PRECEDING AND 1 PRECEDING),0) previous FROM solutions;''').fetchall()
    # Do not expand 25 million string-heavy rows into seven copies. A candidate
    # wins when its source is on and no better candidate's source is enabled.
    masks = '+'.join(f'CASE WHEN (source & {m})!=0 AND (previous & {m})=0 THEN {1 << m} ELSE 0 END' for m in range(1, 8))
    con.execute(f'''CREATE TABLE variants AS SELECT id,locator,source,method,members,ra,dec,d,
        ({masks})::USMALLINT masks,(method!=3 AND (d>=2 OR direct_rank=0))::UTINYINT nearest
        FROM ranked WHERE ({masks})>0''').fetchall()
    # Disjoint activation masks prove one placement per linked identity.
    assert con.execute('SELECT count(*) FROM (SELECT id FROM variants GROUP BY id HAVING sum(masks)!=bit_or(masks))').fetchall()[0][0] == 0


def geometry(con, hecate_path, atlas, sources):
    # Only small angular/identity metadata. Image stores and objects.json are
    # intentionally absent from the population startup dependency graph.
    entries = []
    if hecate_path.exists():
        with hecate_path.open() as stream:
            for r in csv.DictReader(stream):
                def number(key, default):
                    try:
                        v = float(r[key])
                        return v if math.isfinite(v) else default
                    except (KeyError, ValueError, TypeError):
                        return default
                a = number('R1', 0.)
                if a <= 0:
                    continue
                entries.append((str(int(r['PGC'])), int(r['PGC']), int(r['PGC']), number('RA', 0), number('DEC', 0), a,
                                min(1., max(.1, number('R2', a)/a)), number('PA', 0), number('T', -5), 1))
    elif atlas.exists():
        for r in json.loads(atlas.read_text())['galaxies']:
            a = r['semi_major_arcmin']
            entries.append((str(r['pgc']), r['pgc'], r['pgc'], r['ra_deg'], r['dec_deg'], a,
                            min(1., max(.1, (r.get('semi_minor_arcmin') or a)/a)), r.get('position_angle_deg') or 0,
                            r.get('hubble_t') or 0, 1))
    # The compact native SGA publication retains PGC aliases, but not sizes.
    # Read the original numeric Parquet columns, not its 480 MB typed JSON.
    sga_parts = [p for s in sources if s['source'] == 'sga' for p in s['parts'] if 'source_parquet' in p]
    if sga_parts:
        import pyarrow.parquet as pq
        p = sga_parts[0]
        if mounted_path(p['source_parquet']).exists():
            table = pq.read_table(mounted_path(p['source_parquet']), columns=['SGA_ID', 'PGC', 'RA', 'DEC', 'D26', 'BA', 'PA'])
            for r in table.to_pylist():
                if r['D26'] and r['D26'] > 0 and r['PGC'] and r['PGC'] > 0:
                    if all(v is not None and math.isfinite(v) for v in [r['RA'],r['DEC'],r['D26'],r['BA'],r['PA']]):
                        entries.append((str(r['SGA_ID']), (1 << 62)+r['SGA_ID'], r['PGC'], r['RA'], r['DEC'], r['D26']*.5,
                                        max(.1, min(1., r['BA'])), r['PA'], 0, 8))
    schema = pa.schema([('native_id', pa.string()), ('render_key', pa.uint64()), ('pgc', pa.uint64()),
        ('ra', pa.float64()), ('dec', pa.float64()), ('major', pa.float64()), ('ratio', pa.float64()),
        ('pa', pa.float64()), ('morph', pa.float64()), ('source', pa.uint8())])
    table = pa.Table.from_pylist([dict(zip(schema.names, e)) for e in entries], schema=schema)
    con.register('geometry_input', table)
    con.execute('''CREATE TABLE shapes AS SELECT i.id,g.* FROM geometry_input g
        JOIN raw r ON g.source=r.source AND g.native_id=r.native_id
        JOIN identities i ON i.key=r.key WHERE (r.flags & 8)=0
        QUALIFY count(*) OVER(PARTITION BY g.source,g.native_id)=1''')
    con.unregister('geometry_input')


def records(table):
    a = {n: np.asarray(table[n]) for n in table.column_names}
    result = np.zeros(len(a['id']), dtype=RECORD)
    ra, dec = np.deg2rad(a['ra']), np.deg2rad(a['dec'])
    result['xyz'] = np.column_stack((np.cos(dec)*np.cos(ra), np.cos(dec)*np.sin(ra), np.sin(dec))) * a['d'][:, None]
    # A conservative culling radius; drawing uses only enabled-source geometry.
    result['radius'] = a.get('radius', .01)
    for n in ['id', 'locator', 'masks', 'source', 'method', 'nearest', 'members']:
        result[n] = a[n]
    return result


def write_tree(points, directory, leaf_size=1024):
    nodes = []
    offset = 0
    with (directory / 'leaves.bin').open('wb') as leaves:
        def visit(indices, depth):
            nonlocal offset
            node_id = len(nodes)
            nodes.append(None)
            xyz = points['xyz'][indices]
            radii = points['radius'][indices, None]
            low, high = (xyz-radii).min(axis=0).astype(float), (xyz+radii).max(axis=0).astype(float)
            centre, half = (low+high)*.5, (high-low)*.5
            counts = np.zeros((8, 5), dtype=np.uint32)
            children = [0xffffffff]*8
            first, length = offset, 0
            if len(indices) <= leaf_size or depth >= 48 or max(half) < 1e-10:
                data = points[indices]
                leaves.write(data.tobytes())
                offset += len(data)
                length = len(data)
                for mask in range(1, 8):
                    eligible = (data['masks'] & (1 << mask)) != 0
                    counts[mask] = np.bincount(data['method'][eligible], minlength=5)
            else:
                octants = ((xyz[:, 0] > centre[0]).astype(np.uint8)
                    | ((xyz[:, 1] > centre[1]).astype(np.uint8) << 1)
                    | ((xyz[:, 2] > centre[2]).astype(np.uint8) << 2))
                del xyz
                for octant in range(8):
                    child = indices[octants == octant]
                    if len(child):
                        children[octant] = visit(child, depth+1)
                        counts += nodes[children[octant]][2]
            nodes[node_id] = (centre, half, counts, first, length, children)
            return node_id
        if len(points):
            visit(np.arange(len(points)), 0)
    with (directory / 'nodes.bin').open('wb') as stream:
        for centre, half, counts, first, length, children in nodes:
            stream.write(NODE.pack(*centre, *half, *counts.flat, first, length, *children))
    return nodes


def publish(index, output, hecate=None, atlas=None):
    output = output.resolve()
    hecate = hecate or ROOT / 'datasets/galaxy_atlas/raw/HECATE_v1.1.csv'
    atlas = atlas or ROOT / 'datasets/galaxy_atlas/galaxies.json'
    sources = inputs(index)
    generation = fingerprint(sources, atlas, hecate)
    output.mkdir(parents=True, exist_ok=True)
    final = output / generation
    if final.exists():
        try:
            previous = json.loads((final/'manifest.json').read_text())
            assert previous['format'] == VERSION and previous['generation'] == generation
            assert all((final/name).stat().st_size == info['bytes'] for name, info in previous['files'].items())
        except (OSError, ValueError, KeyError, AssertionError):
            # Disposable derived cache only; never remove a native catalogue.
            shutil.rmtree(final)
    if final.exists():
        manifest = json.loads((final / 'manifest.json').read_text())
    else:
        work = Path(tempfile.mkdtemp(prefix='.building-', dir=output))
        try:
            con = duckdb.connect(str(work / 'build.duckdb'))
            con.execute("SET threads=2; SET memory_limit='4GB'; SET max_temp_directory_size='8GB'; SET preserve_insertion_order=false")
            parts, inventory = stage(con, sources)
            link(con)
            geometry(con, hecate, atlas, sources)
            con.execute('''CREATE VIEW drawing AS SELECT v.*,
                greatest(.01,d*tan(radians(coalesce(s.major,0)/60.))) radius
                FROM variants v LEFT JOIN (SELECT id,max(major) major FROM shapes GROUP BY id) s USING(id)''').fetchall()
            # Fetch columnar numeric output only; string-heavy originals remain lazy.
            table = con.sql('SELECT * FROM drawing').to_arrow_table()
            points = records(table)
            del table
            nodes = write_tree(points, work)
            totals = [int(nodes[0][2][m].sum()) if nodes else 0 for m in range(8)]
            nearest_counts = []
            with (work / 'nearest.bin').open('wb') as stream:
                for mask in range(8):
                    # Rank with Float64 native positions before display rounding.
                    centre = np.array([-0.054875657712591654, -0.8734370519556157, -0.48383507361671546]) * .0082
                    x = f'd*cos(radians(dec))*cos(radians(ra))-({centre[0]})'
                    y = f'd*cos(radians(dec))*sin(radians(ra))-({centre[1]})'
                    z = f'd*sin(radians(dec))-({centre[2]})'
                    nearest = con.sql(f'''SELECT * FROM drawing WHERE (masks & {1 << mask})!=0 AND nearest!=0
                        ORDER BY ({x})^2+({y})^2+({z})^2,id LIMIT 1000''').to_arrow_table()
                    data = records(nearest)
                    n = len(data)
                    assert len(np.unique(data['id'])) == n
                    nearest_counts.append(n)
                    stream.write(data.tobytes())
            with (work / 'shapes.bin').open('wb') as stream:
                for r in con.execute('SELECT id,render_key,pgc,ra,dec,major,ratio,pa,morph,source FROM shapes ORDER BY id,source DESC').fetchall():
                    stream.write(SHAPE.pack(*r))
            named = []
            if atlas.exists():
                for g in json.loads(atlas.read_text())['galaxies']:
                    rows = con.sql("SELECT v.* FROM drawing v JOIN identities i USING(id) WHERE i.key=?", params=[f"PGC:{g['pgc']}"]).to_arrow_table()
                    variants = records(rows)
                    named.append(dict(label=g['display_name'], pgc=g['pgc'], aliases=g.get('details', {}).get('aliases', []),
                        variants=[dict(id=int(r['id']), xyz=r['xyz'].tolist(), masks=int(r['masks']), locator=int(r['locator']), source=int(r['source'])) for r in variants]))
            (work / 'named.json').write_text(json.dumps(named))
            maxima = {m:con.execute(f'SELECT max(d) FROM variants WHERE (masks & {1 << m})!=0').fetchall()[0][0] or 0 for m in range(8)}
            con.close()
            (work / 'build.duckdb').unlink()
            shutil.rmtree(work / 'build.duckdb.tmp', ignore_errors=True)
            manifest = dict(format=VERSION, generation=generation, sources=inventory, parts=parts,
                nodes=len(nodes), variants=len(points), totals=totals, nearest_counts=nearest_counts,
                max_distances=[maxima.get(m, 0) for m in range(8)],
                shapes=(work / 'shapes.bin').stat().st_size//64,
                coordinate_policy='Native catalogue-distance ICRS Mpc; not comoving separations',
                identity_policy='Exact unique PGC / supplied names plus 30 arcsec consistency; other overlaps remain unresolved',
                nearest_policy='No photometric-only or unreliable-redshift solutions; below 2 Mpc require independent-distance category',
                files={p.name:dict(bytes=p.stat().st_size, sha256=digest(p)) for p in work.iterdir() if p.is_file()})
            (work / 'manifest.json').write_text(json.dumps(manifest, indent=2))
            os.replace(work, final)
        finally:
            if work.exists():
                shutil.rmtree(work)
    pointer = output / 'index.json.tmp'
    pointer.write_text(json.dumps(dict(generation=generation, path=str(final), format=VERSION)))
    os.replace(pointer, output / 'index.json')
    generations = sorted((p for p in output.iterdir() if p.is_dir() and len(p.name)==64
                          and all(c in '0123456789abcdef' for c in p.name)), key=lambda p:p.stat().st_mtime, reverse=True)
    # Keep the new and most recent previous immutable generation. Only this
    # disposable cache is collected; source catalogues and images are untouched.
    previous = next((p for p in generations if p!=final), None)
    for old in generations:
        if old!=final and old!=previous:
            shutil.rmtree(old)
    return manifest


if __name__ == '__main__':
    try:
        os.nice(10)
    except OSError:
        pass
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument('--index', type=Path, default=ROOT / 'datasets/extragalactic-render/index.json')
    p.add_argument('--output', type=Path, default=Path.home() / 'Library/Caches/Starmaps/unified-galaxies-v1')
    args = p.parse_args()
    args.output.mkdir(parents=True, exist_ok=True)
    with (args.output / 'build.lock').open('w') as lock:
        fcntl.flock(lock, fcntl.LOCK_EX)
        # A terminated app may leave an unpublished temporary database. The
        # exclusive builder lock proves no other CLI builder can still own it.
        for stale in args.output.glob('.building-*'):
            if stale.is_dir():
                shutil.rmtree(stale)
        print(json.dumps(publish(args.index, args.output), indent=2))
