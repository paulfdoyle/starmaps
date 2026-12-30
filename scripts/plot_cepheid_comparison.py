#!/usr/bin/env python3
"""Plot actual native Cepheid points beside the verified complete Gaia count maps."""
import json
from pathlib import Path
import numpy as np
import matplotlib
matplotlib.use('Agg')
import matplotlib.pyplot as plt
from matplotlib.colors import LogNorm
from matplotlib.lines import Line2D

ROOT=Path(__file__).resolve().parents[1]


def plot():
    work=ROOT/'datasets/cepheid-tracers';out=work/'verification';out.mkdir(exist_ok=True)
    rows=json.loads((work/'processed/v1/tracers.json').read_text())['rows']
    allp=np.array([r['position_gc_kpc'] for r in rows])
    young=[r for r in rows if r['quality_q'] is not None and r['quality_q']<5 and r['age_myr']<=200]
    points=np.array([r['position_gc_kpc'] for r in young])
    maps=np.load(ROOT/'data/processed/galaxy_preview_verification/full-unthinned-20261225T172657Z/count-maps.npz')
    fig,axes=plt.subplots(2,2,figsize=(12,10),constrained_layout=True)
    for ax in axes.flat:
        ax.set_facecolor('#060a0e');ax.grid(alpha=.12);ax.set_xlim(-30,30);ax.set_xlabel('GC-frame Galactic x (kpc)')
    for ax,key in [(axes[0,0],'detail_face'),(axes[1,1],'detail_edge')]:
        ax.imshow(np.ma.masked_equal(maps[key].T,0),origin='lower',extent=(-30,30,-30,30),
                  cmap='magma',norm=LogNorm(vmin=1,vmax=maps[key].max()),interpolation='nearest',aspect='auto')
    axes[0,0].set_title('All 975,641,818 eligible Gaia model positions\nCentral image: 959,267,926 records; no thinning')
    axes[0,1].scatter(allp[:,0],allp[:,1],s=3,c='#68dae7',linewidths=0)
    axes[0,1].set_title(f'All {len(rows):,} native Cepheid entries\nIncludes uncertain/extreme published estimates')
    for ax,vertical in [(axes[1,0],1),(axes[1,1],2)]:
        ax.scatter(points[:,0],points[:,vertical],s=4,c='#f5df80',linewidths=0)
    axes[1,0].set_title(f'{len(young):,} Cepheids: known Q<5 and native age ≤200 Myr\nExploratory subset; no arm assignments or fitted curves')
    axes[1,1].set_title('Edge-on · same native Gaia and Cepheid positions\nSource populations are separate, not summed as stars')
    for ax in [axes[0,0],axes[0,1],axes[1,0]]:
        ax.set_ylim(-30,30);ax.set_aspect('equal');ax.set_ylabel('Galactic y (kpc)')
    axes[1,1].set_ylim(-2,2);axes[1,1].set_ylabel('Galactic z (kpc)')
    for ax in axes.flat:
        ax.scatter([-8.2],[0],marker='*',s=75,c='#ffe064',edgecolors='black',linewidths=.5,zorder=5)
        ax.scatter([0],[0],marker='+',s=75,c='#55eeee',zorder=5)
    fig.suptitle('Measured catalogue distribution and selected young tracers · fixed GC coordinate frame\nNo synthetic stars, reshaped distances, smoothed density or imposed spiral pattern',fontsize=12)
    fig.legend(handles=[Line2D([],[],marker='*',color='#ffe064',linestyle='',label='Sun (−8.2,0,0) kpc'),
                        Line2D([],[],marker='+',color='#55eeee',linestyle='',label='GC guide (0,0,0)')],
               loc='outside lower center',ncols=2)
    fig.savefig(out/'gaia-cepheid-comparison.png',dpi=180);plt.close(fig)
    report={'native_rows':len(rows),'exploratory_profile_rows':len(young),'all_native_3d_rows_retained':len(allp),
        'native_distance_over_50kpc_rows':sum(r['distance_pc']>50000 for r in rows),
        'young_profile_face_central_60kpc_in_frame':int(((abs(points[:,0])<30)&(abs(points[:,1])<30)).sum()),
        'quality_q_is_not_a_complete_reliability_test':True,'exact_published_dynamical_age_selection_reproduction':False,
        'model_ages_and_reported_distance_errors_remain_distinct_from_confirmed_ages_and_distance_posteriors':True}
    (out/'comparison.json').write_text(json.dumps(report,indent=2)+'\n')
    print(json.dumps(report,indent=2))


if __name__=='__main__':plot()
