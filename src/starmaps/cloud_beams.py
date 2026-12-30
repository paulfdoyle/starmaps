"""Conservative sky pruning and exact distance provenance for Cloud ray audits."""
import numpy as np

from starmaps.membership_distance import unit_vectors

ORIGINS = [
    'native_gspphot', 'our_posterior_strong_parallax',
    'our_posterior_other_parallax', 'dedicated_cloud_gspphot',
    'cloud_host_depth_draw', 'cluster_host_depth', 'unplaced',
]
REASONS = [
    'cloud_refit_applied', 'cloud_depth_fallback_applied', 'cluster_applied',
    'cloud_parallax_veto', 'cluster_parallax_veto',
    'host_score_at_or_below_clean_cut', 'host_score_unavailable',
    'not_in_downloaded_cloud_input', 'clean_score_withheld_or_other_host',
]


def cone_box(ra, dec, radius):
    """RA intervals and Dec bounds that contain the entire spherical cap."""
    low, high = max(-90., dec-radius), min(90., dec+radius)
    if low <= -90 or high >= 90:
        return [(0., 360.)], (low, high)
    delta = np.rad2deg(np.arcsin(np.sin(np.deg2rad(radius))/np.cos(np.deg2rad(dec))))
    left, right = ra-delta, ra+delta
    if left < 0:
        intervals = [(0., right), (left+360., 360.)]
    elif right > 360:
        intervals = [(left, 360.), (0., right-360.)]
    else:
        intervals = [(left, right)]
    return intervals, (low, high)


def intersects_box(ra_low, ra_high, dec_low, dec_high, box):
    intervals, (low, high) = box
    return (dec_high >= low and dec_low <= high
            and any(ra_high >= a and ra_low <= b for a, b in intervals))


def angular_separation(ra, dec, centre_ra, centre_dec):
    vector = unit_vectors(ra, dec)
    centre = unit_vectors(np.array([centre_ra]), np.array([centre_dec]))[:, 0]
    return np.rad2deg(np.arccos(np.clip(vector.T@centre, -1., 1.)))


def baseline_origin(parallax, error, native_kpc, clear, ruwe):
    """Reproduce the *actual* saved distance branches, including strong draws.

    Strong-parallax source positions in the saved Galaxy render are posterior
    draws, not the inverse-parallax control from the earlier spoke diagnostic.
    """
    usable = np.isfinite(parallax)&np.isfinite(error)&(error > 0)
    snr = np.divide(parallax, error, out=np.full(len(parallax), np.nan), where=usable)
    strong = usable&(snr >= 10)&clear&np.isfinite(ruwe)&(ruwe > 0)&(ruwe <= 1.4)
    preferred = np.isfinite(native_kpc)&(native_kpc > 0)&~strong
    origin = np.full(len(parallax), 6, dtype=np.uint8)
    origin[preferred] = 0
    origin[usable&~preferred&~strong] = 2
    origin[strong] = 1
    return origin, snr
