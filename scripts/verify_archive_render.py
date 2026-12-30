#!/usr/bin/env python3
"""Independently verify Rust spatial prefixes, native measurements and GPU positions."""
import argparse,json,os,shutil,subprocess,sys
from pathlib import Path
ROOT=Path(__file__).resolve().parents[1];sys.path.insert(0,str(ROOT/'src'))
import duckdb
import numpy as np
import pyarrow as pa
import pyarrow.ipc as ipc
import pyarrow.parquet as pq
from astropy.coordinates import SkyCoord,CartesianRepresentation
from astropy import units as u
from starmaps.hipparcos_download import file_sha256

def q(s):return "'"+str(s).replace("'","''")+"'"


def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('--cache',type=Path,default=ROOT/'data/processed/candidates/galaxy-preview/archive-centre-v2')
    p.add_argument('--archive',type=Path,default=ROOT/'data/raw/candidates/gaia-archive-v1')
    p.add_argument('--output',type=Path,required=True);a=p.parse_args();a.output.mkdir(parents=True,exist_ok=True)
    pinned=a.output/'pinned-cache';pinned.mkdir(exist_ok=True)
    pointer=json.loads((a.cache/'latest.json').read_text());metadata=json.loads((a.cache/pointer['snapshot']).read_text())
    shutil.copy2(a.cache/pointer['snapshot'],pinned/pointer['snapshot'])
    os.link(a.cache/metadata['arrow'],pinned/metadata['arrow']) # Immutable bytes, never altered by this verifier.
    (pinned/'latest.json').write_text(json.dumps(pointer))
    assert file_sha256(pinned/pointer['snapshot'])==pointer['sha256']
    assert file_sha256(pinned/metadata['arrow'])==metadata['arrow_sha256']
    state=metadata['state'];s=state['summary'];table=ipc.open_file(pinned/metadata['arrow']).read_all()
    assert len(table)==s['point_rows'];assert len(np.unique(table['source_id'].to_numpy()))==len(table)
    for field,unit in [('ra_deg','deg'),('dec_deg','deg'),('distance_pc','pc'),('lower_pc','pc'),('upper_pc','pc'),('parallax_error_mas','mas')]:assert table.schema.field(field).metadata[b'unit']==unit.encode()
    # Independent rotation from Astropy basis vectors, not the Rust constants.
    matrix=SkyCoord(CartesianRepresentation(np.eye(3)*u.pc),frame='icrs').galactic.cartesian.xyz.to_value(u.pc)
    positions=SkyCoord(ra=table['ra_deg'].to_numpy()*u.deg,dec=table['dec_deg'].to_numpy()*u.deg,distance=table['distance_pc'].to_numpy()*u.pc).galactic.cartesian.xyz.value
    positions[0]-=8200.;size=s['voxel_size_pc'];bands=np.searchsorted([2000.,4000.,8000.,16000.,32000.,64000.],np.linalg.norm(positions,axis=0),side='right');steps=size*2.**bands/16.;keys=np.column_stack([bands,np.floor(positions.T/steps[:,None]).astype(np.int64)])
    cells={}
    ids=table['source_id'].to_numpy();ranks=table['random_index'].to_numpy();pop=table['population'].to_numpy();kept=table['sample_rows'].to_numpy()
    for i,key in enumerate(map(tuple,keys)):
        value=cells.setdefault(key,[int(pop[i]),int(kept[i]),(0,0),0]);assert value[:2]==[int(pop[i]),int(kept[i])]
        value[2]=max(value[2],(int(ranks[i]),int(ids[i])));value[3]+=1
    for n,k,_,count in cells.values():assert k==count==min(n,s['per_voxel'])
    assert sum(c[0] for c in cells.values())==s['valid_3d_rows']
    cell_table=pa.Table.from_pylist([dict(band=int(k[0]),ix=int(k[1]),iy=int(k[2]),iz=int(k[3]),n=v[0],last_rank=v[2][0],last_id=v[2][1]) for k,v in cells.items()])
    c=duckdb.connect();c.execute("SET memory_limit='2GB'");c.execute("SET max_temp_directory_size='4GB'");c.execute('SET threads=2');c.register('chosen',table);c.register('cells',cell_table)
    files={p.name:p for p in a.archive.glob('worker-*/retained/*.parquet')}
    native_counts=np.zeros(4,dtype=np.int64);parent_cells={};expected_prefix=0;measurement_rows=0
    for region,proofs in state['evidence'].items():
        paths={'source':[],'ap':[]}
        for proof in proofs:
            path=files[proof['file']];assert path.stat().st_size==proof['bytes'] and file_sha256(path)==proof['sha256']
            assert pq.ParquetFile(path).metadata.num_rows==proof['rows'];paths[proof['entry']['product']].append(path)
        read=lambda kind:'read_parquet(['+','.join(map(q,paths[kind]))+'],union_by_name=true)'
        c.execute('CREATE OR REPLACE TEMP VIEW src AS SELECT * FROM '+read('source'))
        c.execute('CREATE OR REPLACE TEMP VIEW ap AS SELECT * FROM '+read('ap'))
        sn=c.execute('SELECT count(*) FROM src').fetchone()[0];an=c.execute('SELECT count(*) FROM ap').fetchone()[0];jn=c.execute('SELECT count(*) FROM src JOIN ap USING(source_id)').fetchone()[0]
        native_counts+=np.array([sn,an,jn,an-jn])
        matches=[('ra_deg','src.ra'),('dec_deg','src.dec'),('distance_pc','ap.distance_gspphot'),('lower_pc','ap.distance_gspphot_lower'),('upper_pc','ap.distance_gspphot_upper'),('g_mag','src.phot_g_mean_mag'),('bp_mag','src.phot_bp_mean_mag'),('rp_mag','src.phot_rp_mean_mag'),('parallax_mas','src.parallax'),('parallax_error_mas','src.parallax_error'),('ra_error_mas','src.ra_error'),('dec_error_mas','src.dec_error'),('native_type','ap.spectraltype_espels'),('type_flag','CAST(ap.flags_espels_spectraltype AS VARCHAR)'),('type_mode','CAST(ap.spectraltype_espels_processmode AS VARCHAR)')]
        bad=' OR '.join(f'ch.{lhs} IS DISTINCT FROM {rhs}' for lhs,rhs in matches)
        checked,mismatch=c.execute(f'''SELECT count(*),count(*) FILTER(WHERE {bad}) FROM chosen ch JOIN src ON ch.source_id=src.source_id JOIN ap ON ch.source_id=ap.source_id WHERE ch.region=?''',[region]).fetchone()
        assert mismatch==0;measurement_rows+=checked
        valid='''CAST(src.classprob_dsc_combmod_star AS DOUBLE)>=0.9 AND isfinite(src.classprob_dsc_combmod_star)
          AND isfinite(src.ra) AND src.ra>=0 AND src.ra<360 AND isfinite(src.dec) AND src.dec BETWEEN -90 AND 90
          AND isfinite(ap.distance_gspphot) AND ap.distance_gspphot>0
          AND isfinite(ap.distance_gspphot_lower) AND isfinite(ap.distance_gspphot_upper)
          AND ap.distance_gspphot_lower>0 AND ap.distance_gspphot_lower<=ap.distance_gspphot
          AND ap.distance_gspphot<=ap.distance_gspphot_upper'''
        xyz=['cos(radians(CAST(src.dec AS DOUBLE)))*cos(radians(CAST(src.ra AS DOUBLE)))',
             'cos(radians(CAST(src.dec AS DOUBLE)))*sin(radians(CAST(src.ra AS DOUBLE)))','sin(radians(CAST(src.dec AS DOUBLE)))']
        axes=[];cartesian=[]
        for axis in range(3):
            expr=' + '.join(f'({matrix[axis,j]:.17g})*({xyz[j]})' for j in range(3))
            offset='-8200' if axis==0 else ''
            cartesian.append(f'(({expr})*CAST(ap.distance_gspphot AS DOUBLE){offset})')
        r='sqrt('+ '+'.join(f'pow({v},2)' for v in cartesian)+')'
        band='CASE '+ ' '.join(f'WHEN {r}<{edge} THEN {j}' for j,edge in enumerate([2000,4000,8000,16000,32000,64000]))+' ELSE 6 END'
        step=f'({size}*pow(2,({band}))/16.)'
        axes=[f'CAST(floor(({v})/{step}) AS BIGINT) AS {n}' for v,n in zip(cartesian,['ix','iy','iz'])]
        c.execute(f'''CREATE OR REPLACE TEMP VIEW eligible AS SELECT src.source_id,src.random_index,({band}) AS band,{','.join(axes)} FROM src JOIN ap USING(source_id) WHERE {valid}''')
        groups=c.execute('''SELECT e.band,e.ix,e.iy,e.iz,count(*) n,
          count(*) FILTER(WHERE e.random_index<c.last_rank OR (e.random_index=c.last_rank AND e.source_id<=c.last_id)) prefix,
          count(*) FILTER(WHERE c.n IS NULL) missing_cell,
          count(*) FILTER(WHERE (e.random_index<c.last_rank OR (e.random_index=c.last_rank AND e.source_id<=c.last_id)) AND chosen.source_id IS NULL) lost
          FROM eligible e LEFT JOIN cells c USING(band,ix,iy,iz) LEFT JOIN chosen ON e.source_id=chosen.source_id GROUP BY e.band,e.ix,e.iy,e.iz''').fetchall()
        for band,x,y,z,n,prefix,missing,lost in groups:
            assert missing==0 and lost==0;key=(band,x,y,z);parent_cells[key]=parent_cells.get(key,0)+n;expected_prefix+=prefix
        print(f'Verified native region {region}: {checked:,} retained points',flush=True)
    assert measurement_rows==len(table) and expected_prefix==len(table)
    assert native_counts.tolist()==[s['source_rows'],s['ap_rows'],s['joined_rows'],s['ap_only_rows']]
    assert parent_cells=={k:v[0] for k,v in cells.items()}
    c.close()
    binary=ROOT/'target/release/starmaps-app';image=a.output/'native-archive.png'
    subprocess.run([str(binary),'--catalogue','galaxy-preview','--galaxy-data','archive','--archive-cache',str(pinned),'--max-stars','500000','--smoke-screenshot',str(image)],cwd=ROOT,check=True,timeout=240)
    frame=json.loads(image.with_suffix('.json').read_text());assert frame['include_nearby_core'] is False and frame['archive']['fingerprint']==s['fingerprint']
    lookup={str(v):i for i,v in enumerate(ids)};errors=[]
    icrs=SkyCoord(ra=table['ra_deg'].to_numpy()*u.deg,dec=table['dec_deg'].to_numpy()*u.deg,distance=table['distance_pc'].to_numpy()*u.pc).cartesian.xyz.value
    pivot=np.array(frame['orbit_target_icrs_pc']);camera=np.array(frame['camera_rows']);left,top,w,h=frame['plot_rect']
    for point in frame['glyph_checks']:
        i=lookup[point['id']];x,y,z=camera@(icrs[:,i]-pivot);depth=3*frame['view_scale_pc']+z
        xy=[left+w/2+x*min(w,h)*1.32/depth,top+h/2+y*min(w,h)*1.32/depth];errors.append(float(np.max(abs(np.array(xy)-point['logical_xy']))))
    assert errors and max(errors)<.003
    report={'status':'verified_native_archive_import_and_GPU_projection','fingerprint':s['fingerprint'],
        'processed_source_rows':s['source_rows'],'valid_native_parent_3d_rows':s['valid_3d_rows'],
        'retained_points':len(table),'all_retained_native_measurements_exact':True,'all_Galactocentric_voxel_populations_and_random_prefixes_match':True,
        'voxel_size_pc':size,'core_overlay_rows':0,'galaxy_only':'Gaia DR4','checked_native_glyphs':len(errors),'max_projection_error_logical_px':max(errors),
        'closest_native_star_to_centre_guide_pc':s['closest_to_centre_pc'],'snapshot':str(pinned),'screenshot':str(image),
        'limits':'Model intervals are preserved, not certified physical distances. LOD and partial survey coverage do not reconstruct unseen stars.'}
    (a.output/'verification.json').write_text(json.dumps(report,indent=2)+'\n');print(json.dumps(report,indent=2))


if __name__=='__main__':main()
