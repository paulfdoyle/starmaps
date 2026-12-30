#!/usr/bin/env python3
"""Read-only independent SQL, native subset and real-star projection checks."""
import argparse,json,os,subprocess,sys,tempfile
from pathlib import Path
ROOT=Path(__file__).resolve().parents[1];sys.path.insert(0,str(ROOT/'src'))
import duckdb
import numpy as np
import pyarrow.parquet as pq
from astropy.coordinates import SkyCoord
from astropy import units as u
from starmaps.catalog import load_catalog
from starmaps.gaia_structure import data_prefix
from starmaps.hipparcos_download import file_sha256

BINARY=ROOT/'target/release/starmaps-app'


def native(*args):
    result=subprocess.run([str(BINARY),*map(str,args)],cwd=ROOT,capture_output=True,text=True,timeout=180)
    if result.returncode:raise RuntimeError(result.stdout+result.stderr)


def main():
    p=argparse.ArgumentParser(description=__doc__);p.add_argument('--output',type=Path,required=True)
    a=p.parse_args();out=a.output.resolve();out.mkdir(parents=True,exist_ok=True)
    db=ROOT/'data/processed/star-database/catalogues.duckdb'
    protected=[ROOT/'data/processed/catalogue_sources.json',ROOT/'data/processed/updated_merged_star_exo_data.json',ROOT/'data/raw/heasarc_bsc5p.tdat.gz']
    before={str(p.relative_to(ROOT)):file_sha256(p) for p in protected}
    # Pin the immutable database inode while the independent watcher may publish
    # a newer snapshot. This does not copy gigabytes or mutate the live DB.
    with tempfile.TemporaryDirectory(dir=out,prefix='.verify-db-') as d:
        pinned=Path(d)/'snapshot.duckdb';os.link(db,pinned)
        c=duckdb.connect(str(pinned),read_only=True);c.execute("SET memory_limit='2GB'");c.execute('SET threads=2')
        counts=dict(c.execute('SELECT catalogue_id,count(*) FROM objects GROUP BY catalogue_id').fetchall())
        total,unique=c.execute('SELECT count(*),count(DISTINCT (catalogue_id,source_id)) FROM objects').fetchone()
        assert total==unique
        assert c.execute('SELECT count(*) FROM memberships ANTI JOIN source_objects USING(catalogue_id,source_id)').fetchone()[0]==0
        expected_planets=json.loads((ROOT/'data/raw/candidates/nasa-exoplanets/pscomppars-v1/manifest.json').read_text())['rows']
        planets=c.execute('SELECT count(*),count(DISTINCT pl_name) FROM planet_measurements').fetchone();assert planets==(expected_planets,expected_planets)
        hip_expected={r[0] for r in c.execute("SELECT CAST(HIP AS VARCHAR) FROM read_parquet(?) WHERE Vmag<=6.5 AND regexp_matches(trim(SpType),'^O')",[str(ROOT/'data/processed/candidates/hipparcos-normalized/hipparcos-v1-d3aab4e76e6c/source_measurements.parquet')]).fetchall()}
        hip_audit=out/'native-O-type.json';native('--catalogue','hipparcos-1997','--view','sky','--star-type','O','--audit',hip_audit)
        actual=json.loads(hip_audit.read_text());assert set(actual['requested_scene']['ids'])==hip_expected
        rust=subprocess.run([str(ROOT/'target/release/starmaps-db'),'--db',str(pinned),'--catalogue','gaia-dr4','--planet-hosts','--limit','5'],cwd=ROOT,capture_output=True,text=True,timeout=180,check=True)
        rust_rows=json.loads(rust.stdout);assert len(rust_rows)==5
        for r in rust_rows:
            match=c.execute("SELECT count(*) FROM archive_host_identifiers WHERE catalogue_id=? AND source_id=?",[r['catalogue_id'],r['source_id']]).fetchone()[0]
            assert r['linked_planet_count']==match
        c.close()

    # The same named source selection survives dolly at radically different
    # camera scales; scale does not reapply a Sun-centred distance cutoff.
    selected=None
    for scale in [100.,.01]:
        path=out/f'current-scale-{scale}.json'
        native('--radius','100','--view-scale',scale,'--audit',path)
        v=json.loads(path.read_text());assert v['catalogue']=='legacy'
        ids=v['requested_scene']['ids']
        if selected is None:selected=ids
        else:assert ids==selected

    # Place one ACTUAL Current star near a viewport corner using camera pan.
    # No celestial coordinate or catalogue file is edited for this test.
    df=load_catalog(protected[1]);row=df[(df.dist>0)&(df.dist<100)].iloc[0]
    star=SkyCoord(ra=float(row.ra_decdeg)*u.deg,dec=float(row.dec_decdeg)*u.deg,distance=float(row.dist)*u.pc).cartesian.xyz.value
    ra,dec=np.deg2rad([84.,-2.]);camera=np.array([[np.sin(ra),-np.cos(ra),0],[np.sin(dec)*np.cos(ra),np.sin(dec)*np.sin(ra),-np.cos(dec)],[np.cos(dec)*np.cos(ra),np.cos(dec)*np.sin(ra),np.sin(dec)]])
    # Native capture is 1440x900 logical points at the default window size.
    size=np.array([1440.,900.]);scale=100.;offset=(size*.45)*3*scale/(size.min()*1.32)
    pan=star-camera.T@np.r_[offset,0.]
    image=out/'real-star-corner.png'
    native('--radius','100','--view-scale','100','--pan-pc',','.join(map(str,pan)),
           '--hide-controls','--inspect-id',str(int(row.hip)),'--smoke-screenshot',image)
    frame=json.loads(image.with_suffix('.json').read_text());left,top,w,h=frame['plot_rect']
    assert left==0 and top==0 and not frame['controls_visible'] and frame['clip_shape']=='rectangle'
    # Inspector is an independent floating window; the star canvas stays full.
    actual_point=next((v for v in frame['glyph_checks'] if v['id']==str(int(row.hip))),None)
    assert actual_point is not None
    xy=np.array(actual_point['logical_xy'])
    assert xy[0]>left+.85*w and xy[1]>top+.85*h
    assert np.linalg.norm((xy-[left+w/2,top+h/2])/[w/2,h/2])>1 # Outside inscribed ellipse.
    assert before=={str(p.relative_to(ROOT)):file_sha256(p) for p in protected}
    report={'status':'verified','catalogue_counts':counts,'unique_release_source_keys':unique,
        'confirmed_planets':planets[0],'native_Hipparcos_O_sky_sources':len(hip_expected),
        'native_Rust_exact_host_queries_checked':len(rust_rows),'current_default':True,
        'same_Current_membership_at_scales_pc':[100.,.01],
        'real_star_corner':{'id':str(int(row.hip)),'xy':xy.tolist(),'viewport':frame['plot_rect'],'outside_inscribed_ellipse':True},
        'unchanged_inputs':before,'limits':'Counts describe the pinned verified DB snapshot. No synthetic star is used in the live or corner scenes.'}
    (out/'store-verification.json').write_text(json.dumps(report,indent=2)+'\n');print(json.dumps(report,indent=2))


if __name__=='__main__':main()
