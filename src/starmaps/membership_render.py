"""Count every source in paired current/membership distance projections."""
import numpy as np
from numba import njit,prange

EXTENTS=np.array([[-30.,30.,-22.5,22.5],[-80.,80.,-60.,60.]])


@njit(cache=True,parallel=True)
def project(points,dirs,previous,revised,stars,colours):
    height,width=points.shape[-2:]
    counts=np.zeros((4,2,2,2),dtype=np.int64)
    for channel in prange(16):
        method=channel//4;camera=(channel%4)//2;view=channel%2
        extent=EXTENTS[camera]
        for i in range(len(previous)):
            if method>=2 and not stars[i]:continue
            r=previous[i] if method%2==0 else revised[i]
            if not np.isfinite(r) or r<=0:continue
            x=dirs[0,i]*r-8.2;y=dirs[view+1,i]*r
            if extent[0]<=x<extent[1] and extent[2]<=y<extent[3]:
                ix=int((x-extent[0])*width/(extent[1]-extent[0]));iy=int((y-extent[2])*height/(extent[3]-extent[2]))
                points[method,camera,view,colours[i],iy,ix]+=1
                counts[method,camera,view,0]+=1
            else:counts[method,camera,view,1]+=1
    return counts


@njit(cache=True,parallel=True)
def sparse_delta(delta,dirs,previous,revised,stars,colours,applied):
    height,width=delta.shape[-2:]
    for channel in prange(8):
        population=channel//4;camera=(channel%4)//2;view=channel%2
        extent=EXTENTS[camera]
        for i in range(len(previous)):
            if not applied[i] or (population==1 and not stars[i]):continue
            for state in range(2):
                r=previous[i] if state==0 else revised[i]
                if not np.isfinite(r) or r<=0:continue
                x=dirs[0,i]*r-8.2;y=dirs[view+1,i]*r
                if extent[0]<=x<extent[1] and extent[2]<=y<extent[3]:
                    ix=int((x-extent[0])*width/(extent[1]-extent[0]));iy=int((y-extent[2])*height/(extent[3]-extent[2]))
                    delta[population,camera,view,colours[i],iy,ix]+= -1 if state==0 else 1
