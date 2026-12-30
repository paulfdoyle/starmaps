"""Bounded Gaia light-map and explicitly prior-dependent distance diagnostics."""
import numpy as np


def sky_pixels(l_deg, b_deg, width, height):
    """Equal-area Galactic longitude / sin(latitude), south row first."""
    x = np.floor(np.remainder(l_deg, 360.) * width / 360.).astype(np.int64)
    y = np.floor((np.sin(np.deg2rad(b_deg)) + 1.) * height / 2.).astype(np.int64)
    return np.clip(y, 0, height-1) * width + np.clip(x, 0, width-1)


def edsd_mode(parallax, error, length_kpc):
    """Global positive mode of r² exp(-r/L) N(parallax;1/r,error).

    mas and kpc are reciprocal. Solve the stationary cubic, comparing all
    positive real roots, including the two maxima in bimodal cases. Very
    precise positive measurements use Newton near 1/parallax to avoid cubic
    cancellation. No parallax zero-point calibration is invented here.
    """
    p, e = np.broadcast_arrays(np.asarray(parallax, dtype=np.float64),
                               np.asarray(error, dtype=np.float64))
    if not np.all(np.isfinite(p) & np.isfinite(e) & (e > 0)) or length_kpc <= 0:
        raise ValueError('Finite parallax, positive error and length required')
    a, s = p * length_kpc, e * length_kpc
    result = np.empty(p.shape)
    precise = p / e >= 10
    # In y=r/L, solve s²y³ - 2s²y² + ay - 1 = 0.
    y = 1. / a[precise]
    for _ in range(6):
        aa, ss = a[precise], s[precise] ** 2
        y -= (ss*y**3 - 2*ss*y**2 + aa*y - 1.) / (3*ss*y**2 - 4*ss*y + aa)
    result[precise] = y
    aa, ss = a[~precise], s[~precise] ** 2
    b, c = aa / ss, -1. / ss
    u, v = b - 4./3., -16./27. + 2*b/3. + c
    discriminant = (v/2.)**2 + (u/3.)**3
    roots = np.full((3, len(aa)), np.nan)
    one = discriminant >= 0
    sqrt = np.sqrt(discriminant[one])
    # Avoid cancellation in the small cube-root term using their product.
    t = np.cbrt(-v[one]/2. + np.copysign(sqrt, -v[one]))
    other = np.divide(-u[one]/3., t, out=np.zeros_like(t), where=t != 0)
    roots[0, one] = t + other + 2./3.
    three = ~one
    radius = 2*np.sqrt(-u[three]/3.)
    angle = np.arccos(np.clip((-v[three]/2.) / np.sqrt(-(u[three]/3.)**3), -1, 1)) / 3.
    for k in range(3):
        roots[k, three] = radius * np.cos(angle - 2*k*np.pi/3.) + 2./3.
    with np.errstate(divide='ignore', invalid='ignore', over='ignore'):
        score = 2*np.log(roots) - roots - .5*(aa - 1/roots)**2 / ss
    score[~np.isfinite(score) | (roots <= 0)] = -np.inf
    chosen = roots[np.argmax(score, axis=0), np.arange(len(aa))]
    # Refine the analytic root in the original, better scaled polynomial.
    for _ in range(3):
        step = (ss*chosen**3 - 2*ss*chosen**2 + aa*chosen - 1.) / (3*ss*chosen**2 - 4*ss*chosen + aa)
        candidate = chosen - step
        chosen = np.where(np.isfinite(candidate) & (candidate > 0), candidate, chosen)
    result[~precise] = chosen
    result *= length_kpc
    if not np.all(np.isfinite(result) & (result > 0)):
        raise ValueError('Distance-mode solver failed')
    return result


def accumulate_projection(image, direction, distance, axis, extent, weights=None):
    """Rows are increasing y/z, columns increasing x. Return outside weight."""
    n = image.shape[0]
    x = direction[0]*distance - 8.2
    y = direction[axis]*distance
    keep = (x >= -extent) & (x < extent) & (y >= -extent) & (y < extent)
    ix = np.floor((x[keep]+extent)*n/(2*extent)).astype(np.int64)
    iy = np.floor((y[keep]+extent)*n/(2*extent)).astype(np.int64)
    w = None if weights is None else np.broadcast_to(weights, x.shape)[keep]
    image += np.bincount(iy*n+ix, weights=w, minlength=n*n).reshape(n, n)
    return float((~keep).sum()) if weights is None else float(np.broadcast_to(weights, x.shape)[~keep].sum())
