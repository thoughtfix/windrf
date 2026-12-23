"""Distances on the Earth."""
import math

EARTH_M = 6_371_000


def meters(a, b, c, d):
    """Between two places, each latitude then longitude."""
    p, q = math.radians(a), math.radians(c)
    h = math.sin((q - p) / 2) ** 2 + math.cos(p) * math.cos(q) * math.sin(math.radians(d - b) / 2) ** 2
    return 2 * EARTH_M * math.asin(math.sqrt(min(h, 1)))
