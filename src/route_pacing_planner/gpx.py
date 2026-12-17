"""Read a GPX route into distances and smoothed climb."""
from __future__ import annotations

from pathlib import Path

import gpxpy
from gpxpy.geo import haversine_distance

from .elevation import cumulative_climb, smooth
from .models import Route, TrackPoint, Waypoint


class GpxError(ValueError):
    """A problem with the file, worded for the person who chose it."""


def _fill_gaps(ele, km):
    """Elevation for every point, or None if the file has too little to be trusted."""
    known = [i for i, e in enumerate(ele) if e is not None]
    if len(known) < max(2, len(ele) // 2):
        return None
    out = list(ele)
    for i in range(known[0]):
        out[i] = ele[known[0]]
    for i in range(known[-1] + 1, len(ele)):
        out[i] = ele[known[-1]]
    for a, b in zip(known, known[1:]):
        for i in range(a + 1, b):
            f = (km[i] - km[a]) / (km[b] - km[a]) if km[b] > km[a] else 0.0
            out[i] = ele[a] + f * (ele[b] - ele[a])
    return out


def load_route(path):
    path = Path(path)
    try:
        with open(path, encoding="utf-8-sig") as f:
            doc = gpxpy.parse(f)
    except OSError as e:
        raise GpxError(f"Could not open {path.name}: {e.strerror}") from e
    except Exception as e:  # gpxpy raises several unrelated types for bad XML
        raise GpxError(f"{path.name} is not a valid GPX file.") from e

    raw = [p for t in doc.tracks for s in t.segments for p in s.points]
    if not raw:  # planned routes are often saved as <rte> rather than <trk>
        raw = [p for r in doc.routes for p in r.points]
    if len(raw) < 2:
        raise GpxError(f"No track points found in {path.name}.")

    km = [0.0]
    for a, b in zip(raw, raw[1:]):
        step = haversine_distance(a.latitude, a.longitude, b.latitude, b.longitude)
        km.append(km[-1] + step / 1000.0)
    filled = _fill_gaps([p.elevation for p in raw], km)
    ele = smooth(filled, km) if filled else [0.0] * len(raw)
    gain, loss = cumulative_climb(ele)

    points = [TrackPoint(p.latitude, p.longitude, e, k, g, d)
              for p, e, k, g, d in zip(raw, ele, km, gain, loss)]
    waypoints = [Waypoint((w.name or f"Waypoint {i}").strip(), w.latitude, w.longitude)
                 for i, w in enumerate(doc.waypoints, 1)]
    name = next((t.name for t in [*doc.tracks, *doc.routes] if t.name), None) or doc.name or path.stem
    return Route(name.strip(), points, waypoints, has_elevation=filled is not None)
