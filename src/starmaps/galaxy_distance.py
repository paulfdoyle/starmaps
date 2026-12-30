"""Experimental line-of-sight stellar-density priors for Gaia diagnostics.

This is a smooth geometric prior, not a fitted Gaia selection function. It
contains stars only (no gas or dark-matter density). Distances are kpc and
parallaxes/errors are mas. Observed directions are never changed.
"""
from dataclasses import asdict, dataclass

import numpy as np


@dataclass(frozen=True)
class GalaxyPrior:
    # Jurić et al. (2008) number-density disc/stellar-halo geometry, with
    # McMillan (2017) bulge shape. All amplitudes relative to the local thin disc.
    sun_radius: float = 8.2
    sun_height: float = 0.025
    thin_length: float = 2.6
    thin_height: float = 0.3
    thick_length: float = 3.6
    thick_height: float = 0.9
    thick_local: float = 0.12
    halo_local: float = 0.0051
    halo_flattening: float = 0.64
    halo_power: float = 2.77
    # Smooth core/taper are diagnostic regularisations, not fitted parameters.
    halo_core: float = 1.0
    halo_taper: float = 50.0
    bulge_radius: float = 0.075
    bulge_cutoff: float = 2.1
    bulge_flattening: float = 0.5
    bulge_power: float = 1.8
    # 98.4 M_sun/pc^3 / adopted 0.04 M_sun/pc^3 local thin-disc density.
    # Treating this mass ratio as a count ratio is an explicit approximation.
    bulge_amplitude: float = 2460.0

    def parameters(self):
        return asdict(self)


DEFAULT_PRIOR = GalaxyPrior()


def stellar_density(radius, height, model=DEFAULT_PRIOR):
    """Positive axisymmetric stellar density, arbitrary common normalisation."""
    r, z = np.broadcast_arrays(np.asarray(radius), np.asarray(height))
    thin = np.exp((model.sun_radius-r)/model.thin_length
                  + (abs(model.sun_height)-abs(z))/model.thin_height)
    thick = model.thick_local * np.exp((model.sun_radius-r)/model.thick_length
                  + (abs(model.sun_height)-abs(z))/model.thick_height)
    ellipsoid2 = r*r + (z/model.halo_flattening)**2
    local2 = model.sun_radius**2 + (model.sun_height/model.halo_flattening)**2
    halo = model.halo_local * ((local2+model.halo_core**2)
                / (ellipsoid2+model.halo_core**2))**(model.halo_power/2)
    halo *= np.exp((local2-ellipsoid2)/model.halo_taper**2)
    bulge_r = np.sqrt(r*r + (z/model.bulge_flattening)**2)
    bulge = (model.bulge_amplitude * (1+bulge_r/model.bulge_radius)**(-model.bulge_power)
             * np.exp(-(bulge_r/model.bulge_cutoff)**2))
    return thin + thick + halo + bulge


def log_distance_prior(distance, direction, model=DEFAULT_PRIOR):
    """log[r² rho(R,z)] along unit Galactic directions, shape (3, ...)."""
    d = np.asarray(distance, dtype=float)
    direction = np.asarray(direction, dtype=float)
    x = d*direction[0] - model.sun_radius
    y = d*direction[1]
    z = d*direction[2] + model.sun_height
    radius = np.hypot(x, y)
    local2 = model.sun_radius**2 + (model.sun_height/model.halo_flattening)**2
    ellipsoid2 = radius**2 + (z/model.halo_flattening)**2
    bulge_r = np.sqrt(radius**2+(z/model.bulge_flattening)**2)
    thin = (model.sun_radius-radius)/model.thin_length+(abs(model.sun_height)-abs(z))/model.thin_height
    thick = np.log(model.thick_local)+(model.sun_radius-radius)/model.thick_length+(abs(model.sun_height)-abs(z))/model.thick_height
    halo = (np.log(model.halo_local)+model.halo_power/2*np.log((local2+model.halo_core**2)/(ellipsoid2+model.halo_core**2))
            +(local2-ellipsoid2)/model.halo_taper**2)
    bulge = np.log(model.bulge_amplitude)-model.bulge_power*np.log1p(bulge_r/model.bulge_radius)-(bulge_r/model.bulge_cutoff)**2
    with np.errstate(divide='ignore'):
        return 2*np.log(d)+np.logaddexp(np.logaddexp(thin, thick), np.logaddexp(halo, bulge))


def source_quantiles(source_ids, seed=20261227):
    """Order-independent, reproducible U(0,1) from exact integer source IDs.

    SplitMix64 is a non-cryptographic mixer used solely for diagnostic sampling.
    The seed changes the realisation, never the source selection or direction.
    """
    ids = np.asarray(source_ids)
    if ids.dtype.kind not in 'iu':
        raise ValueError('Exact integer source IDs required')
    with np.errstate(over='ignore'):
        x = ids.astype(np.uint64) ^ np.uint64(seed)
        x = x + np.uint64(0x9e3779b97f4a7c15)
        x = (x ^ (x >> 30))*np.uint64(0xbf58476d1ce4e5b9)
        x = (x ^ (x >> 27))*np.uint64(0x94d049bb133111eb)
        x = x ^ (x >> 31)
    u = ((x >> 11).astype(float)+0.5)/2**53
    return np.minimum(u, np.nextafter(1., 0.))


def _log_posterior(r, direction, p, e, model):
    if model is None:
        prior = 2*np.log(r) - r/5.0
    else:
        prior = log_distance_prior(r, direction, model)
    return prior - 0.5*((p-1/r)/e)**2


def _quantiles(grid, weight, cumulative, quantile):
    """Invert the integral of a piecewise-linear PDF, without grid snapping."""
    q = np.broadcast_to(quantile, (len(grid),))
    target = q*cumulative[:, -1]
    index = np.clip(np.sum(cumulative <= target[:, None], axis=1)-1, 0, grid.shape[1]-2)
    rows = np.arange(len(grid))
    left = grid[rows, index]
    width = grid[rows, index+1]-left
    w0, w1 = weight[rows, index], weight[rows, index+1]
    area_per_width = (target-cumulative[rows, index])/width
    root = np.sqrt(np.maximum(0, w0*w0+2*(w1-w0)*area_per_width))
    fraction = np.divide(2*area_per_width, w0+root,
                         out=np.zeros_like(left), where=(w0+root)>0)
    return left + width*np.clip(fraction, 0, 1)


def distance_posterior(parallax, error, direction, quantile,
                       model=DEFAULT_PRIOR, resolution=1, batch_size=128, maximum_kpc=240.):
    """Integrate radial posteriors and return modes, quantiles and one draw.

    A common broad grid is merged with per-source nodes in parallax likelihood
    space. This resolves both narrow positive-parallax peaks and broad/multimodal
    negative-parallax posteriors. Integration uses dr, including the prior's r²
    Jacobian exactly once. Modes are locally refined rather than snapped to a
    radial grid. Set model=None only for the historical EDSD L=5 control.
    """
    p, e, u = np.broadcast_arrays(np.asarray(parallax, dtype=float),
                                  np.asarray(error, dtype=float),
                                  np.asarray(quantile, dtype=float))
    dirs = np.asarray(direction, dtype=float)
    if p.ndim != 1 or dirs.shape != (3, len(p)):
        raise ValueError('One-dimensional sources and (3,n) directions required')
    if not np.all(np.isfinite(p) & np.isfinite(e) & (e > 0) & (u > 0) & (u < 1)):
        raise ValueError('Finite parallax, positive error and open quantiles required')
    if not np.all(np.isfinite(dirs)) or not np.allclose(np.sum(dirs*dirs, axis=0), 1, atol=1e-9, rtol=0):
        raise ValueError('Finite unit Galactic directions required')
    if resolution < 1 or batch_size < 1:
        raise ValueError('Positive grid resolution and batch size required')
    minimum, maximum = 1e-5, float(maximum_kpc)
    if not np.isfinite(maximum) or maximum<=minimum:
        raise ValueError('Positive finite integration maximum required')
    broad = np.unique(np.concatenate((np.geomspace(minimum, maximum, 1024*resolution+1),
                                     np.linspace(.04, 35., 875*resolution+1))))
    sigma = np.linspace(-12, 12, 240*resolution+1)
    outputs = {k: np.empty(len(p)) for k in ('mode', 'q16', 'median', 'q84', 'draw',
                                             'boundary_probability')}
    for start in range(0, len(p), batch_size):
        stop = min(start+batch_size, len(p))
        pp, ee = p[start:stop, None], e[start:stop, None]
        dd = dirs[:, start:stop, None]
        inv_r = pp + ee*sigma
        local = np.divide(1, inv_r, out=np.full_like(inv_r, maximum), where=inv_r>0)
        local = np.clip(local, minimum, maximum)
        nodes = [np.broadcast_to(broad, (stop-start, len(broad))), local]
        if model is not None:
            # Resolve the compact bulge even when a sightline passes very
            # close to its centre between two common-grid nodes.
            scale = dd[0]**2 + dd[1]**2 + (dd[2]/model.bulge_flattening)**2
            closest = (model.sun_radius*dd[0]
                       - model.sun_height*dd[2]/model.bulge_flattening**2)/scale
            offsets = model.bulge_radius*np.sinh(np.linspace(-5, 5, 128*resolution+1))
            nodes.append(np.clip(closest+offsets/np.sqrt(scale), minimum, maximum))
        grid = np.sort(np.concatenate(nodes, axis=1), axis=1)
        score = _log_posterior(grid, dd, pp, ee, model)
        peak = np.argmax(score, axis=1)
        if np.any((peak == 0) | (peak == grid.shape[1]-1)):
            raise ValueError('Posterior mode at radial boundary; extend integration domain')
        weight = np.exp(score - np.max(score, axis=1, keepdims=True))
        intervals = .5*(weight[:, 1:]+weight[:, :-1])*np.diff(grid, axis=1)
        cumulative = np.concatenate((np.zeros((stop-start, 1)), np.cumsum(intervals, axis=1)), axis=1)
        assert np.all(np.isfinite(cumulative[:, -1]) & (cumulative[:, -1]>0))
        rows = np.arange(stop-start)
        # Golden-section refinement around the best grid peak, preserving
        # competing distant maxima selected by the full-grid comparison.
        lo = np.log(grid[rows, peak-1]); hi = np.log(grid[rows, peak+1])
        golden = (np.sqrt(5)-1)/2
        a = hi-golden*(hi-lo); b = lo+golden*(hi-lo)
        d0 = dirs[:, start:stop]
        def score_at(logr):
            return _log_posterior(np.exp(logr), d0, pp[:, 0], ee[:, 0], model)
        fa, fb = score_at(a), score_at(b)
        for _ in range(32):
            left = fa > fb
            hi, lo = np.where(left, b, hi), np.where(left, lo, a)
            a, b = hi-golden*(hi-lo), lo+golden*(hi-lo)
            fa, fb = score_at(a), score_at(b)
        outputs['mode'][start:stop] = np.exp((lo+hi)/2)
        for label, q in [('q16', .16), ('median', .5), ('q84', .84),
                         ('draw', u[start:stop])]:
            outputs[label][start:stop] = _quantiles(grid, weight, cumulative, q)
        boundary = np.sum(intervals*np.logical_or(grid[:, 1:]<minimum*2,
                                                   grid[:, :-1]>maximum*.95), axis=1)/cumulative[:, -1]
        outputs['boundary_probability'][start:stop] = boundary
        if np.any(boundary > 1e-5):
            raise ValueError('Appreciable posterior mass at radial boundary')
    return outputs
