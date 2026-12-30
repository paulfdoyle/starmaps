"""Deterministic local tie-point affine registration with rejection thresholds."""
import numpy as np
from scipy.ndimage import gaussian_filter, map_coordinates
from scipy.signal import fftconvolve


def register(source_red, target_grey, initial=(64, 64)):
    a = source_red - gaussian_filter(source_red, 5)
    b = target_grey - gaussian_filter(target_grey, 5)
    matches = []
    radius, margin = 64, 24
    for y in np.linspace(180, target_grey.shape[0] - 181, 6).astype(int):
        for x in np.linspace(180, target_grey.shape[1] - 181, 6).astype(int):
            sx, sy = x + initial[0], y + initial[1]
            patch = b[y - radius:y + radius, x - radius:x + radius].copy()
            patch -= patch.mean()
            region = a[sy - radius - margin:sy + radius + margin, sx - radius - margin:sx + radius + margin]
            n = patch.size
            dot = fftconvolve(region, patch[::-1, ::-1], mode='valid')
            ones = np.ones(patch.shape)
            summed = fftconvolve(region, ones, mode='valid')
            squared = fftconvolve(region ** 2, ones, mode='valid') - summed ** 2 / n
            scores = dot / np.sqrt(np.maximum(squared * np.sum(patch ** 2), 1e-30))
            py, px = np.unravel_index(scores.argmax(), scores.shape)
            corr = float(scores[py, px])
            if corr < .4 or min(px, py) <= 1 or max(px, py) >= margin * 2 - 1:
                continue
            # Subpixel quadratic peak fit in each coordinate.
            def offset(v):
                return float(np.clip(.5 * (v[0] - v[2]) / (v[0] - 2 * v[1] + v[2]), -.75, .75))
            dx = offset(scores[py, px - 1:px + 2])
            dy = offset(scores[py - 1:py + 2, px])
            matches.append([x, y, sx + px - margin + dx, sy + py - margin + dy, corr])
    ties = np.asarray(matches)
    if len(ties) < 12:
        raise ValueError(f'Only {len(ties)} reliable local colour tie points')
    design = np.c_[ties[:, :2], np.ones(len(ties))]
    actual = ties[:, 2:4]
    rng = np.random.default_rng(20261227)
    best = np.zeros(len(ties), dtype=bool)
    for _ in range(300):
        ids = rng.choice(len(ties), 3, replace=False)
        matrix, *_ = np.linalg.lstsq(design[ids], actual[ids], rcond=None)
        residuals = np.linalg.norm(design @ matrix - actual, axis=1)
        inliers = residuals < 2.5
        if inliers.sum() > best.sum():
            best = inliers
    if best.sum() < 12 or best.mean() < .6:
        raise ValueError('Colour tie points do not support one affine registration')
    matrix, *_ = np.linalg.lstsq(design[best], actual[best], rcond=None)
    errors = np.linalg.norm(design[best] @ matrix - actual[best], axis=1)
    if np.max(np.abs(matrix[:2] - np.eye(2))) > .03 or np.max(errors) > 3:
        raise ValueError('Colour alignment requires excessive distortion')
    yy, xx = np.indices(target_grey.shape)
    coords = np.array([xx.ravel(), yy.ravel(), np.ones(xx.size)]).T @ matrix
    if (coords.min(0) < 0).any() or (coords.max(0) > np.array(source_red.shape[::-1]) - 1).any():
        raise ValueError('Aligned colour extends beyond measured source coverage')
    warped = map_coordinates(source_red, [coords[:, 1], coords[:, 0]], order=1).reshape(target_grey.shape)
    wa = warped - gaussian_filter(warped, 5)
    correlation = float(np.sum(wa * b) / np.sqrt(np.sum(wa ** 2) * np.sum(b ** 2)))
    if correlation < .3:
        raise ValueError(f'Colour affine registration correlation too low: {correlation}')
    metadata = dict(method='RANSAC affine from local normalized high-pass tie points', matrix_target_to_source=matrix.T.tolist(),
                    tie_points=ties.tolist(), accepted_tie_points=int(best.sum()), total_tie_points=len(ties),
                    inlier_rms_pixels=float(np.sqrt(np.mean(errors ** 2))), correlation=correlation,
                    registration_sample_m=.5, worst_inlier_error_m=float(errors.max() * .5))
    return coords, metadata


def warp_colour(rgb, coords, shape):
    return np.stack([map_coordinates(rgb[:, :, i], [coords[:, 1], coords[:, 0]], order=1).reshape(shape) for i in range(3)], axis=-1)
