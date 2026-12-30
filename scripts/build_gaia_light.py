#!/usr/bin/env python3
"""One read-only full-main-source pass: faint sky light and distance diagnostics."""
import argparse
from collections import Counter
import json
from pathlib import Path
import shutil
import time

import numpy as np
import pyarrow.compute as pc
import pyarrow.parquet as pq
from scipy.special import gammaincinv

from audit_gaia_galaxy_feasibility import digest, guard, now, save
from starmaps.gaia_light import sky_pixels, edsd_mode, accumulate_projection

ROOT = Path(__file__).resolve().parents[1]
FIELDS = ['source_id','ra','dec','l','b','parallax','parallax_error','distance_gspphot',
          'phot_g_mean_mag','phot_bp_mean_mag','phot_rp_mean_mag',
          'classprob_dsc_combmod_star','unreliable_g_photometry','unreliable_astrometry','ruwe']
METHODS = {
    'native': 'Native GSP-Phot · all available distances · no AP/classification cut',
    'parallax5': 'Positive parallax S/N ≥5 · inverse distance · formal evidence only',
    'best_near': 'All sources · EDSD posterior modes · L=1.35 kpc',
    'best_broad': 'All sources · EDSD posterior modes · L=5 kpc',
    'supported': 'L=5 · S/N ≥5, clear astrometry flag and RUWE ≤1.4',
    'uncertain': 'L=5 · other parallax solutions · low S/N or flagged',
    'fallback': 'No usable parallax · native distance or prior-only angular expansion',
    'stellar': 'L=5 · stellar probability ≥0.9 · same distance/fallback method',
}


def build(args):
    start = time.monotonic()
    output = args.output.resolve()
    output.mkdir(parents=True, exist_ok=False)
    guard(output)
    original = {p:digest(ROOT/p) for p in ['data/processed/catalogue_sources.json',
                'data/processed/updated_merged_star_exo_data.json','data/raw/heasarc_bsc5p.tdat.gz']}
    pointer = json.loads((args.cache/'latest.json').read_text())
    snapshot = args.cache/pointer['snapshot']
    assert digest(snapshot) == pointer['sha256']
    shutil.copy2(snapshot, output/'importer-generation.json')
    state = json.loads(snapshot.read_text())['state']
    assert not state['summary']['incomplete_footprint']
    paths = {p.name:p for p in args.archive.glob('worker-*/retained/source*.parquet')}
    proofs = sorted([info for group in state['evidence'].values() for info in group
                     if info['entry']['product']=='source'],key=lambda x:x['id_min'])
    assert all(a['id_max'] < b['id_min'] for a,b in zip(proofs,proofs[1:]))
    expected = sum(p['rows'] for p in proofs)
    assert expected == state['summary']['source_rows'] == 2000033276
    if args.max_files: proofs = proofs[:args.max_files]
    save(output/'inputs.json',{'generation_sha256':pointer['sha256'],'files':proofs,
                             'original_source_rows':expected,'test_subset':bool(args.max_files)})
    w,h,n,extent = args.width,args.height,800,60.
    flux = np.zeros((h*w,3),dtype=np.float64)
    sky_counts = np.zeros(h*w,dtype=np.uint64)
    maps = {key:np.zeros((n,n),dtype=np.float64) for m in METHODS for key in (m+'_face',m+'_edge')}
    outside = Counter()
    metrics = {m:Counter() for m in METHODS}
    totals = Counter()
    # Prior-only sources retain their angular distribution. They are spread
    # along the ray rather than placed on a fabricated single-distance shell.
    pw,ph = 720,360
    missing = np.zeros((ph*pw,2),dtype=np.uint64)
    rng_samples=[]

    def project(method, dirs, distance, weights=None):
        weight = len(distance) if weights is None else float(np.broadcast_to(weights,distance.shape).sum())
        metrics[method]['rows'] += weight
        metrics[method]['within_5_kpc'] += float(np.sum(distance<5)) if weights is None else float(np.broadcast_to(weights,distance.shape)[distance<5].sum())
        for label,axis in [('face',1),('edge',2)]:
            key=method+'_'+label
            outside[key]+=accumulate_projection(maps[key],dirs,distance,axis,extent,weights)

    for file_index,info in enumerate(proofs,1):
        guard(output)
        path=paths[info['file']]
        assert path.stat().st_size==info['bytes'] and digest(path)==info['sha256']
        native=pq.ParquetFile(path)
        assert native.metadata.num_rows==info['rows']
        for field,unit in [('ra','deg'),('dec','deg'),('l','deg'),('b','deg'),('parallax','mas'),('parallax_error','mas'),('distance_gspphot','pc'),('phot_g_mean_mag','mag')]:
            assert native.schema_arrow.field(field).metadata[b'unit'].decode()==unit
        previous=None
        for batch in native.iter_batches(batch_size=262144,columns=FIELDS,use_threads=False):
            a={k:batch.column(k).to_numpy(zero_copy_only=False) for k in FIELDS if not k.startswith('unreliable_')}
            ids=a['source_id']; assert ids.dtype==np.int64 and np.all(ids[1:]>ids[:-1])
            if previous is not None: assert ids[0]>previous
            previous=int(ids[-1])
            assert ids[0]>=info['id_min'] and ids[-1]<=info['id_max']
            good=np.isfinite(a['ra']) & np.isfinite(a['dec']) & (a['ra']>=0)&(a['ra']<360)&(abs(a['dec'])<=90)&np.isfinite(a['l'])&np.isfinite(a['b'])&(abs(a['b'])<=90)
            totals['source_rows']+=len(ids);totals['invalid_direction']+=int((~good).sum())
            a={k:v[good].astype(np.float64,copy=False) if k!='source_id' else v[good] for k,v in a.items()}
            ll,bb=np.deg2rad(a['l']),np.deg2rad(a['b'])
            dirs=np.array([np.cos(bb)*np.cos(ll),np.cos(bb)*np.sin(ll),np.sin(bb)])
            if file_index<=8 and len(rng_samples)<32:
                rng_samples.extend([{'ra':float(a['ra'][i]),'dec':float(a['dec'][i]),'galactic':dirs[:,i].tolist()} for i in np.linspace(0,len(ll)-1,4,dtype=int)])
            pix=sky_pixels(a['l'],a['b'],w,h)
            sky_counts += np.bincount(pix,minlength=h*w).astype(np.uint64)
            clear_g=~pc.fill_null(batch.column('unreliable_g_photometry'),False).to_numpy(zero_copy_only=False)[good]
            phot=np.isfinite(a['phot_g_mean_mag'])&clear_g
            faint=phot&(a['phot_g_mean_mag']>6.5)
            totals['sky_missing_g']+=int((~np.isfinite(a['phot_g_mean_mag'])).sum())
            totals['sky_flagged_g']+=int((~clear_g).sum())
            totals['sky_bright_excluded']+=int((phot&~faint).sum())
            totals['sky_faint_rows']+=int(faint.sum())
            native_flux=10**(-.4*(a['phot_g_mean_mag'][faint]-15.))
            colour=a['phot_bp_mean_mag'][faint]-a['phot_rp_mean_mag'][faint]
            # Gentle illustrative continuum from BP-RP; G controls luminance.
            # Missing colour is neutral; these are not calibrated sRGB colours.
            t=np.clip(np.nan_to_num(colour,nan=.8),-.5,4.)
            rgb=np.stack([np.clip(1+.12*(t-.8),.75,1.3),np.ones(len(t)),np.clip(1-.18*(t-.8),.45,1.25)],axis=1)
            rgb/=np.sum(rgb*np.array([.2126,.7152,.0722]),axis=1)[:,None]
            for channel in range(3):
                flux[:,channel]+=np.bincount(pix[faint],weights=native_flux*rgb[:,channel],minlength=h*w)
            totals['sky_flux_g15_units']+=float(native_flux.sum())
            par,err=a['parallax'],a['parallax_error']
            usable=np.isfinite(par)&np.isfinite(err)&(err>0)
            snr=np.divide(par,err,out=np.full(len(par),-np.inf),where=usable)
            native_distance=a['distance_gspphot']/1000.
            nd=np.isfinite(native_distance)&(native_distance>0)
            stellar=np.isfinite(a['classprob_dsc_combmod_star'])&(a['classprob_dsc_combmod_star']>=.9)
            clear=pc.fill_null(pc.equal(batch.column('unreliable_astrometry'),False),False).to_numpy(zero_copy_only=False)[good]
            supported=usable&(snr>=5)&clear&np.isfinite(a['ruwe'])&(a['ruwe']>0)&(a['ruwe']<=1.4)
            totals['usable_parallax']+=int(usable.sum());totals['nonpositive_parallax']+=int((usable&(par<=0)).sum())
            totals['supported_parallax']+=int(supported.sum());totals['stellar_probability_ge_09']+=int(stellar.sum())
            project('native',dirs[:,nd],native_distance[nd])
            inv=usable&(snr>=5)
            project('parallax5',dirs[:,inv],1/par[inv])
            dn=edsd_mode(par[usable],err[usable],1.35)
            db=edsd_mode(par[usable],err[usable],5.)
            totals['prior_sensitive_gt25percent']+=int((abs(db-dn)/np.maximum(dn,1e-30)>.25).sum())
            project('best_near',dirs[:,usable],dn);project('best_broad',dirs[:,usable],db)
            project('supported',dirs[:,supported],db[supported[usable]])
            uncertain=usable&~supported
            project('uncertain',dirs[:,uncertain],db[uncertain[usable]])
            project('stellar',dirs[:,usable&stellar],db[stellar[usable]])
            fallback=~usable&nd
            totals['native_distance_fallback']+=int(fallback.sum())
            for method in ('best_near','best_broad','fallback'):
                project(method,dirs[:,fallback],native_distance[fallback])
            project('stellar',dirs[:,fallback&stellar],native_distance[fallback&stellar])
            absent=~usable&~nd
            totals['prior_only']+=int(absent.sum())
            mp=sky_pixels(a['l'][absent],a['b'][absent],pw,ph)
            missing[:,0]+=np.bincount(mp,minlength=pw*ph).astype(np.uint64)
            missing[:,1]+=np.bincount(mp[stellar[absent]],minlength=pw*ph).astype(np.uint64)
        if file_index%10==0 or file_index==len(proofs):
            save(output/'progress.json',{'phase':'scan','files':file_index,'total_files':len(proofs),'counts':dict(totals),'elapsed_seconds':time.monotonic()-start})
            print(f"{file_index}/{len(proofs)} files · {totals['source_rows']:,} rows · {time.monotonic()-start:.0f}s",flush=True)
    assert totals['source_rows']==sum(p['rows'] for p in proofs)
    assert int(sky_counts.sum())+totals['invalid_direction']==totals['source_rows']
    assert totals['usable_parallax']+totals['native_distance_fallback']+totals['prior_only']+totals['invalid_direction']==totals['source_rows']
    # Deterministic equal-probability quadrature of the EDSD prior, not fake
    # observed point distances. Independent counts are kept in every product.
    occupied=np.flatnonzero(missing[:,0])
    lon=(occupied%pw+.5)*2*np.pi/pw
    z=(occupied//pw+.5)*2/ph-1
    dirs=np.array([np.sqrt(1-z*z)*np.cos(lon),np.sqrt(1-z*z)*np.sin(lon),z])
    for length,method in ((1.35,'best_near'),(5.,'best_broad')):
        for q in gammaincinv(3,(np.arange(128)+.5)/128)*length:
            dist=np.full(len(occupied),q)
            project(method,dirs,dist,missing[occupied,0]/128)
            if length==5.:
                project('fallback',dirs,dist,missing[occupied,0]/128)
                project('stellar',dirs,dist,missing[occupied,1]/128)
    np.savez_compressed(output/'count-and-flux.npz',sky_counts=sky_counts.reshape(h,w),rgb_flux=flux.reshape(h,w,3))
    radiance=flux.reshape(h,w,3)/(4*np.pi/(w*h))
    positive=(radiance@np.array([.2126,.7152,.0722])).ravel()
    scale=float(np.percentile(positive[positive>0],95))
    radiance.astype('<f4').tofile(output/'sky-rgb.f32')
    sky_counts.astype('<u8').tofile(output/'sky-counts.u64')
    frames=[]
    for key,image in maps.items():
        method,axis=key.rsplit('_',1)
        assert abs(image.sum()+outside[key]-metrics[method]['rows'])<=max(1e-5,metrics[method]['rows']*1e-10)
        filename=key+'.f64';image.astype('<f8').tofile(output/filename)
        frames.append({'id':key,'method':method,'axis':axis,'file':filename,'sha256':digest(output/filename),
                       'rows_in_frame':float(image.sum()),'rows_outside_frame':outside[key],
                       'population_rows':metrics[method]['rows'],'maximum':float(image.max())})
    for p,sha in original.items(): assert digest(ROOT/p)==sha
    from astropy.coordinates import SkyCoord
    from astropy import units as u
    error=0.
    for row in rng_samples:
        ref=SkyCoord(ra=row['ra']*u.deg,dec=row['dec']*u.deg).galactic.cartesian.xyz.value
        error=max(error,float(np.max(abs(ref-row['galactic']))))
    # Native Galactic coordinates differ slightly from Astropy's adopted
    # ICRS realization (~0.03 arcsec), far below a sky-map pixel.
    assert error<1e-6
    report={'format':'starmaps.gaia-light.v1','status':'complete','completed_utc':now(),
            'native_source_rows':totals['source_rows'],'expected_main_rows':expected,'test_subset':bool(args.max_files),
            'source_files_verified':len(proofs),'input_manifest_sha256':digest(output/'inputs.json'),
            'counts':dict(totals),'metrics':metrics,'methods':METHODS,'frames':frames,
            'sky':{'width':w,'height':h,'projection':'galactic-longitude-sin-latitude-south-first',
                   'rgb_file':'sky-rgb.f32','rgb_sha256':digest(output/'sky-rgb.f32'),
                   'counts_file':'sky-counts.u64','counts_sha256':digest(output/'sky-counts.u64'),
                   'radiance_scale':scale,'native_magnitude_min_exclusive':6.5,
                   'flux_units':'relative G=15 flux per steradian; illustrative BP-RP colour'},
            'diagnostics':{'size':n,'extent_kpc':extent,'sun_x_kpc':-8.2,'gc_kpc':[0,0,0],
                'parallax_zero_point_correction_mas':0,'edsd_lengths_kpc':[1.35,5.],
                'prior_only_quadrature':128,'prior_only_angular_grid':[pw,ph],
                'limits':'Experimental inference, not a validated distance catalogue. No extinction/selection correction, no spiral prior. L=5 is a deliberately broad sensitivity case, not a calibrated Galactic prior. Nonstellar/unclassified sources are included in all-source panels; use the stellar-probability panel to compare. Prior-only mass is not an observed 3D position.'},
            'protected_inputs':original,'max_independent_galactic_direction_error':error,
            'elapsed_seconds':time.monotonic()-start}
    save(output/'manifest.json',report)
    save(output/'progress.json',{'phase':'complete','counts':dict(totals),'elapsed_seconds':time.monotonic()-start})
    plot(output)
    print(json.dumps({'status':'complete','output':str(output),'counts':dict(totals),'elapsed_seconds':time.monotonic()-start},indent=2),flush=True)


def plot(output):
    import matplotlib
    matplotlib.use('Agg')
    import matplotlib.pyplot as plt
    from matplotlib.colors import LogNorm
    d=json.loads((output/'manifest.json').read_text());sky=d['sky'];n=d['diagnostics']['size'];extent=d['diagnostics']['extent_kpc']
    flux=np.fromfile(output/sky['rgb_file'],dtype='<f4').reshape(sky['height'],sky['width'],3)
    rgb=(1-np.exp(-flux/sky['radiance_scale']*.8))**(1/2.2)
    fig,ax=plt.subplots(figsize=(16,6));ax.imshow(np.clip(rgb,0,1),origin='lower',extent=(0,360,-1,1),aspect='auto')
    ax.set(xlabel='Galactic longitude (degrees)',ylabel='sin Galactic latitude',title=f"Gaia faint-star light · G>6.5 · {d['counts']['sky_faint_rows']:,} sources · observed flux, illustrative colour")
    fig.savefig(output/'faint-sky.png',dpi=150,bbox_inches='tight');plt.close(fig)
    chosen=(['hybrid'] if 'hybrid' in d['methods'] else [])+['native','parallax5','best_near','best_broad','supported','uncertain','fallback','stellar']
    rows=(len(chosen)+1)//2
    fig,axes=plt.subplots(rows,4,figsize=(20,5*rows),constrained_layout=True)
    for row,method in enumerate(chosen):
        for j,axis in enumerate(('face','edge')):
            ax=axes.flat[row*2+j]
            frame=next(f for f in d['frames'] if f['id']==method+'_'+axis)
            image=np.fromfile(output/frame['file'],dtype='<f8').reshape(n,n)
            ax.imshow(np.ma.masked_less_equal(image,0),origin='lower',extent=(-extent,extent,-extent,extent),cmap='magma',norm=LogNorm(vmin=1,vmax=max(2,image.max())))
            ax.scatter([-8.2,0],[0,0],c=['cyan','lime'],s=20,marker='+')
            ax.set_facecolor('#060a0e');ax.set(xlabel='x (kpc)',ylabel=('y' if axis=='face' else 'z')+' (kpc)',xlim=(-30,30),ylim=(-30,30))
            ax.set_title(f"{d['methods'][method]}\n{axis} · {d['metrics'][method]['rows']:,.0f} source-equivalents",fontsize=9)
    for ax in list(axes.flat)[len(chosen)*2:]:ax.set_visible(False)
    fig.suptitle(f"Gaia distance diagnostics · {d['native_source_rows']:,} acquired source records\nCentral 60 kpc crop; each panel has its own logarithmic scale. No assumed spiral arms.")
    fig.savefig(output/'distance-comparison.png',dpi=130);plt.close(fig)
    if 'hybrid' in d['methods']:
        fig,axes=plt.subplots(1,2,figsize=(15,7),constrained_layout=True)
        for ax,axis in zip(axes,('face','edge')):
            frame=next(f for f in d['frames']if f['id']=='hybrid_'+axis)
            image=np.fromfile(output/frame['file'],dtype='<f8').reshape(n,n)
            artist=ax.imshow(np.ma.masked_less_equal(image,0),origin='lower',extent=(-extent,extent,-extent,extent),cmap='magma',norm=LogNorm(vmin=1,vmax=max(2,image.max())))
            ax.scatter([-8.2,0],[0,0],c=['cyan','lime'],s=45,marker='+');ax.annotate('Sun',(-8.2,0),xytext=(5,8),textcoords='offset points',color='cyan');ax.annotate('GC',(0,0),xytext=(5,8),textcoords='offset points',color='lime')
            ax.set_facecolor('#060a0e');ax.set(xlabel='Galactic x (kpc)',ylabel=('y' if axis=='face' else 'z')+' (kpc)',xlim=(-30,30),ylim=(-30,30),title=axis+' · central 60 kpc crop')
            ax.annotate('Prior-sensitive pile-up near 2L\n(not a detected Galactic ring)',xy=(-8.2,10),xytext=(0,22),color='#80e5eb',fontsize=9,arrowprops={'arrowstyle':'->','color':'#80e5eb'})
            fig.colorbar(artist,ax=ax,shrink=.75,label='Source-equivalents / 150 pc pixel')
        m=d['metrics']['hybrid'];fig.suptitle(f"Gaia best-effort diagnostic · {d['native_source_rows']:,} sources\nHybrid distance estimates · {100*m['within_5_kpc']/m['rows']:.2f}% inferred within 5 kpc of Sun")
        fig.supxlabel(f"Strong formal parallax → native model → explicit prior fallback · {d['counts']['prior_only']:,} have no distance evidence\nExperimental reconstruction: observation, dust, model and prior biases remain. No assumed spiral arms.\nFine outer grids/shells include finite prior quadrature artifacts; they are not observed stellar structures.",fontsize=9)
        fig.savefig(output/'best-effort-galaxy.png',dpi=160);plt.close(fig)


if __name__=='__main__':
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('--cache',type=Path,default=ROOT/'data/processed/candidates/galaxy-preview/archive-centre-v2')
    p.add_argument('--archive',type=Path,default=ROOT/'data/raw/candidates/gaia-archive-v1')
    p.add_argument('--output',type=Path,required=True)
    p.add_argument('--width',type=int,default=2048);p.add_argument('--height',type=int,default=1024)
    p.add_argument('--max-files',type=int,default=0,help='Test only; product marked incomplete and rejected by viewer')
    p.add_argument('--plot-only',action='store_true')
    args=p.parse_args()
    if args.plot_only: plot(args.output)
    else: build(args)
