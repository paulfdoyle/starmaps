"""Field-of-view geometry for a rectilinear observer camera."""

import math


DEFAULT_SKY_FOV_DEG = 60.0
MIN_SKY_FOV_DEG = 20.0
MAX_SKY_FOV_DEG = 80.0
SKY_DRAG_THRESHOLD_PX = 4.0


def zoom_sky_fov(fov_deg, steps):
    """Positive wheel steps zoom in; keep the widest view comfortably bounded."""
    return max(MIN_SKY_FOV_DEG, min(MAX_SKY_FOV_DEG,
                                  fov_deg * 0.9 ** max(-100, min(100, steps))))


def sky_focal_length(viewport_size, fov_deg):
    """Pixel focal length; the longer viewport dimension spans fov_deg.

    Using one focal length for both axes preserves the aspect ratio. Bounding
    the longer dimension avoids excessive fields on wide or portrait displays.
    """
    width, height = viewport_size
    if not (math.isfinite(fov_deg) and 0 < fov_deg < 180
            and math.isfinite(width) and math.isfinite(height) and min(width, height) > 0):
        raise ValueError('A positive viewport and a finite FOV between 0 and 180 degrees are required')
    return max(width, height) / (2 * math.tan(math.radians(fov_deg) / 2))


def sky_field_of_view(viewport_size, fov_deg):
    """Return the horizontal and vertical angular fields, in degrees."""
    focal = sky_focal_length(viewport_size, fov_deg)
    return tuple(math.degrees(2 * math.atan(size / (2 * focal))) for size in viewport_size)


def mouse_look_rotation_vector(pixel_delta, viewport_size, fov_deg):
    """Camera-space pitch/yaw/roll in radians for a mouse look step.

    Drag right to look right and drag up to look up. Sensitivity follows the
    projected angular scale: zooming in makes the same pixel motion turn less.
    A linear angular increment makes a straight drag independent of how the OS
    partitions motion events. This rotates directions without translating them.
    """
    dx, dy = pixel_delta
    focal = sky_focal_length(viewport_size, fov_deg)
    return (dy / focal, -dx / focal, 0.0)
