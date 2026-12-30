"""Compiled adaptive radial posterior integration for full Gaia point renders.

Same spatial prior and source-ID quantiles as galaxy_distance. Adaptive Simpson
pieces integrate in log distance, including the radial Jacobian. Continuous
quadratic-piece CDF inversion avoids radial nodes becoming artificial shells.
"""
import math
from functools import lru_cache
import numpy as np
from numba import njit, prange, get_num_threads, get_thread_id

from starmaps.galaxy_distance import DEFAULT_PRIOR, stellar_density


@lru_cache(maxsize=2)
def _parameters(model, tabulate):
    values = np.array(list(model.parameters().values()), dtype=np.float64)
    if not tabulate:
        return values
    radius = np.concatenate((np.linspace(0, 2, 401), np.linspace(2, 30, 1121)[1:],
                             np.linspace(30, 300, 1081)[1:]))
    height = np.concatenate((np.linspace(0, 2, 801), np.linspace(2, 30, 561)[1:],
                             np.linspace(30, 300, 541)[1:]))
    log_density = np.log(stellar_density(radius[:, None], height[None, :], model))
    return np.concatenate((values, log_density.ravel()))


@njit(cache=True)
def _log_density(R, z, m):
    z = abs(z)
    if len(m)>17 and R<300 and z<300 and not (R<.1 and z<.05):
        rr = R/.005 if R<2 else (400+(R-2)/.025 if R<30 else 1520+(R-30)/.25)
        zz = z/.0025 if z<2 else (800+(z-2)/.05 if z<30 else 1360+(z-30)/.5)
        i, j = int(rr), int(zz)
        u, v = rr-i, zz-j
        index = 17+i*1901+j
        low = m[index]*(1-v)+m[index+1]*v
        high = m[index+1901]*(1-v)+m[index+1902]*v
        return low*(1-u)+high*u
    thin = (m[0]-R)/m[2]+(abs(m[1])-z)/m[3]
    thick = math.log(m[6])+(m[0]-R)/m[4]+(abs(m[1])-z)/m[5]
    ell2 = R*R+(z/m[8])**2
    local2 = m[0]**2+(m[1]/m[8])**2
    halo = math.log(m[7])+math.log((local2+m[10]**2)/(ell2+m[10]**2))*(m[9]/2)+(local2-ell2)/m[11]**2
    rb = math.sqrt(R*R+(z/m[14])**2)
    bulge = math.log(m[16])-m[15]*math.log1p(rb/m[12])-(rb/m[13])**2
    peak = max(thin, thick, halo, bulge)
    return peak+math.log(math.exp(thin-peak)+math.exp(thick-peak)+math.exp(halo-peak)+math.exp(bulge-peak))


@njit(cache=True)
def _log_integrand(t, p, e, dx, dy, dz, m):
    r = math.exp(t)
    x, y, z = r*dx-m[0], r*dy, r*dz+m[1]
    R = math.hypot(x, y)
    return 3*t+_log_density(R, z, m)-.5*((p-1/r)/e)**2


@njit(cache=True)
def _positive_quadratic(f0, fm, f1):
    a = 2*(f0+f1-2*fm)
    b = 4*fm-3*f0-f1
    if a > 0:
        x = -b/(2*a)
        if 0 < x < 1 and (a*x+b)*x+f0 < -1e-14:
            return False
    return True


@njit(cache=True, parallel=True)
def _draw_all(p, e, dirs, u, model, tolerance, maximum, pieces, stack, knots):
    n = len(p)
    result = np.empty(n, dtype=np.float64)
    status = np.zeros(n, dtype=np.int16)
    evaluations = np.zeros(n, dtype=np.int32)
    boundary = np.zeros(n, dtype=np.float64)
    for row in prange(n):
        tid = get_thread_id()
        kk, work, todo = knots[tid], pieces[tid], stack[tid]
        dx, dy, dz = dirs[0, row], dirs[1, row], dirs[2, row]
        pp, ee = p[row], e[row]
        minimum = 1e-5
        tmin, tmax = math.log(minimum), math.log(maximum)
        count = 0
        for j in range(25):
            kk[count] = tmin+(tmax-tmin)*j/24
            count += 1
        # Explicit likelihood knots prevent a narrow high-S/N peak being
        # missed by the spatial grid, including a competing distant mode.
        for j in range(-6, 7):
            invr = pp+ee*(2*j)
            if invr > 0:
                r = 1/invr
                if minimum < r < maximum:
                    kk[count] = math.log(r)
                    count += 1
        scale = dx*dx+dy*dy+(dz/model[14])**2
        closest = (model[0]*dx-model[1]*dz/model[14]**2)/scale
        for j in range(-6, 7):
            r = closest+model[12]*math.sinh(j*.8)/math.sqrt(scale)
            if minimum < r < maximum:
                kk[count] = math.log(r)
                count += 1
        kk[:count].sort()
        # Scale the PDF by its largest value on the physically seeded grid.
        # This is a common factor only; it does not change posterior weights.
        shift = -math.inf
        for j in range(count):
            score = _log_integrand(kk[j], pp, ee, dx, dy, dz, model)
            shift = max(shift, score)
        for j in range(count-1):
            score = _log_integrand((kk[j]+kk[j+1])/2, pp, ee, dx, dy, dz, model)
            shift = max(shift, score)
        evals = count*2-1
        used = 0
        total = 0.
        failed = 0
        for interval in range(count-1):
            lo, hi = kk[interval], kk[interval+1]
            if hi-lo < 1e-15:
                continue
            mid = (lo+hi)/2
            f0 = math.exp(_log_integrand(lo, pp, ee, dx, dy, dz, model)-shift)
            fm = math.exp(_log_integrand(mid, pp, ee, dx, dy, dz, model)-shift)
            f1 = math.exp(_log_integrand(hi, pp, ee, dx, dy, dz, model)-shift)
            evals += 3
            top = 1
            todo[0, 0], todo[0, 1] = lo, hi
            todo[0, 2], todo[0, 3], todo[0, 4], todo[0, 5] = f0, fm, f1, 0.
            while top > 0:
                top -= 1
                lo, hi = todo[top, 0], todo[top, 1]
                f0, fm, f1, depth = todo[top, 2], todo[top, 3], todo[top, 4], todo[top, 5]
                mid = (lo+hi)/2
                fl = math.exp(_log_integrand((lo+mid)/2, pp, ee, dx, dy, dz, model)-shift)
                fr = math.exp(_log_integrand((mid+hi)/2, pp, ee, dx, dy, dz, model)-shift)
                evals += 2
                coarse = (hi-lo)*(f0+4*fm+f1)/6
                left = (hi-lo)*(f0+4*fl+fm)/12
                right = (hi-lo)*(fm+4*fr+f1)/12
                fine = left+right
                accept = (abs(fine-coarse) <= 15*(tolerance*fine+1e-11*(hi-lo))
                          and _positive_quadratic(f0, fl, fm)
                          and _positive_quadratic(fm, fr, f1))
                if fine < 1e-14*(hi-lo):
                    accept = True
                if accept:
                    if used+2 >= work.shape[0]:
                        failed = 2
                        break
                    work[used, 0], work[used, 1] = lo, mid
                    work[used, 2], work[used, 3], work[used, 4] = f0, fl, fm
                    work[used+1, 0], work[used+1, 1] = mid, hi
                    work[used+1, 2], work[used+1, 3], work[used+1, 4] = fm, fr, f1
                    used += 2
                    total += fine
                else:
                    if top+2 >= todo.shape[0] or depth >= 40:
                        failed = 3
                        break
                    # Right is pushed first, keeping accepted pieces ordered.
                    todo[top, 0], todo[top, 1] = mid, hi
                    todo[top, 2], todo[top, 3], todo[top, 4], todo[top, 5] = fm, fr, f1, depth+1
                    todo[top+1, 0], todo[top+1, 1] = lo, mid
                    todo[top+1, 2], todo[top+1, 3], todo[top+1, 4], todo[top+1, 5] = f0, fl, fm, depth+1
                    top += 2
            if failed:
                break
        evaluations[row] = evals
        result[row] = math.nan
        if failed or not total > 0 or not math.isfinite(total):
            status[row] = failed if failed else 4
            continue
        area = 0.
        target = u[row]*total
        found = False
        edge = 0.
        for j in range(used):
            lo, hi = work[j, 0], work[j, 1]
            f0, fm, f1 = work[j, 2], work[j, 3], work[j, 4]
            mass = (hi-lo)*(f0+4*fm+f1)/6
            if lo > math.log(maximum*.95) or hi < math.log(minimum*2):
                edge += mass
            if not found and area+mass > target:
                a = 2*(f0+f1-2*fm)
                b = 4*fm-3*f0-f1
                need = (target-area)/(hi-lo)
                xl, xh = 0., 1.
                for iteration in range(40):
                    x = (xl+xh)/2
                    value = x*(f0+x*(b/2+x*a/3))
                    if value < need:
                        xl = x
                    else:
                        xh = x
                result[row] = math.exp(lo+(hi-lo)*(xl+xh)/2)
                found = True
            area += mass
        boundary[row] = edge/total
        if not found:
            status[row] = 5
        elif edge/total > 1e-5:
            status[row] = 6
    return result, status, evaluations, boundary


def posterior_draws(parallax, error, direction, quantile, model=DEFAULT_PRIOR, tolerance=2e-6, tabulate=True, maximum_kpc=240.):
    """Return continuous draws, status codes, evaluation counts and edge masses.

    Status zero certifies successful integration; nonzero rows MUST be retried
    with the reference integrator or reported as unresolved, never plotted.
    """
    p, e, u = [np.ascontiguousarray(v, dtype=np.float64) for v in (parallax, error, quantile)]
    dirs = np.ascontiguousarray(direction, dtype=np.float64)
    if p.ndim != 1 or e.shape != p.shape or u.shape != p.shape or dirs.shape != (3, len(p)):
        raise ValueError('Matching source arrays and (3,n) directions required')
    if not np.all(np.isfinite(p)&np.isfinite(e)&(e>0)&(u>0)&(u<1)):
        raise ValueError('Finite parallax, positive errors and open quantiles required')
    if not np.all(np.isfinite(dirs)) or not np.allclose(np.sum(dirs*dirs, axis=0), 1, atol=1e-9, rtol=0):
        raise ValueError('Unit Galactic directions required')
    parameters = _parameters(model, tabulate)
    workers = get_num_threads()
    pieces = np.empty((workers, 2048, 5), dtype=np.float64)
    stack = np.empty((workers, 128, 6), dtype=np.float64)
    knots = np.empty((workers, 64), dtype=np.float64)
    if not np.isfinite(maximum_kpc) or maximum_kpc<=1e-5:
        raise ValueError('Positive finite integration maximum required')
    return _draw_all(p, e, dirs, u, parameters, tolerance, maximum_kpc, pieces, stack, knots)
