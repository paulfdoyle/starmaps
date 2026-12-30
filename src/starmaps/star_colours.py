"""Versioned illustrative colours from native data, separate from stellar identity."""

import re
import numpy as np

PALETTE = ((140, 176, 255), (170, 191, 255), (202, 215, 255), (248, 247, 255),
           (255, 233, 12), (255, 165, 12), (255, 100, 12))
BP_RP_BOUNDARIES = (-.2, .1, .6, .9, 1.3, 2.)
BV_BOUNDARIES = (-.3, -.05, .2, .5, .75, 1.3)


def spectral_class(value):
    match = re.match(r'^\s*([OBAFGKM])(?=[0-9.\s:+/]|$)', str(value or ''))
    return 'OBAFGKM'.index(match[1]) if match else -1


def colour_bin(value, boundaries=BP_RP_BOUNDARIES):
    """Artistic bins, not a temperature, spectral classification or band conversion."""
    if value is None or not np.isfinite(value) or not -1 <= value <= 5:
        return 2, False
    return int(np.searchsorted(boundaries, value, side='right')), True
