"""Is it dark? Low-precision solar position (good to a minute or two), so no network is needed."""
from __future__ import annotations

from datetime import datetime
from math import asin, atan2, cos, radians, sin

HORIZON = -0.833      # degrees: the sun's upper edge on the horizon, i.e. sunset and sunrise


def altitude(when: datetime, lat, lon):
    """Height of the sun above the horizon in degrees. `when` must carry its time zone."""
    n = when.timestamp() / 86400 + 2440587.5 - 2451545.0     # days since noon UTC, 1 Jan 2000
    g = radians(357.528 + 0.9856003 * n)
    lam = radians(280.460 + 0.9856474 * n + 1.915 * sin(g) + 0.020 * sin(2 * g))
    eps = radians(23.439 - 0.0000004 * n)
    ascension = atan2(cos(eps) * sin(lam), cos(lam))
    declination = asin(sin(eps) * sin(lam))
    sidereal = (18.697374558 + 24.06570982441908 * n) % 24
    hour_angle = radians(sidereal * 15 + lon) - ascension
    lat = radians(lat)
    return asin(sin(lat) * sin(declination) + cos(lat) * cos(declination) * cos(hour_angle)) * 57.29577951


def is_dark(when, lat, lon):
    return altitude(when, lat, lon) < HORIZON
