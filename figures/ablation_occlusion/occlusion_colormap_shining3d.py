"""IntraoralScan-style colors, kept separate from the exocad color scale.

Reference: https://docs.shining3d.com/intraoralscan/3.5.2/elite/zh-cn/biteadjust/
RGB values approximate the manual's illustration, not a vendor lookup table.
The renderer defaults to 0–0.2 mm. A positive MIN extends red down to zero.
"""
from math import isfinite

from matplotlib.colors import LinearSegmentedColormap

PENETRATION_COLOR = "#4824ff"
BACKGROUND_COLOR = "white"
DEFAULT_LIMITS = (0.0, 0.2)


def clearance_limits(values) -> tuple[float, float]:
    """Parse the same --clim range for the render and its legend."""
    if len(values) not in (1, 2):
        raise ValueError("--clim expects MAX or MIN MAX")
    low, high = (0.0, values[0]) if len(values) == 1 else values
    if not (isfinite(low) and isfinite(high) and 0 <= low < high):
        raise ValueError("--clim requires finite values with 0 <= MIN < MAX")
    return low, high


def occlusion_colormap(red_fraction: float = 0.0):
    """Reserve the first fraction of the nonnegative scale for solid red."""
    stops = [(0.0, "#ed0000"), (0.25, "#ffb080"), (0.5, "#f5ed00"),
             (0.75, "#8ac72a"), (1.0, "#42b000")]
    if red_fraction:
        ramp = [(red_fraction + (1 - red_fraction) * t, color) for t, color in stops]
        stops = [stops[0], *ramp]
    cmap = LinearSegmentedColormap.from_list("intraoralscan_style", stops, N=256)
    cmap.set_under(PENETRATION_COLOR)
    cmap.set_over(BACKGROUND_COLOR)
    cmap.set_bad(BACKGROUND_COLOR)
    return cmap
