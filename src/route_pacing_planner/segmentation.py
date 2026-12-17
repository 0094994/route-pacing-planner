"""The three ways of cutting a route into segments. Each gives a list of boundaries."""
from __future__ import annotations

from dataclasses import dataclass, field, replace

from gpxpy.geo import haversine_distance

from .models import Boundary, Segment
from .units import METRIC

MIN_SEGMENT_KM = 0.05      # closer boundaries than this are treated as one
MAX_OFF_ROUTE_M = 200.0    # a waypoint further than this from the route is rejected


class SegmentationError(ValueError):
    pass


@dataclass
class Boundaries:
    items: list[Boundary]
    warnings: list[str] = field(default_factory=list)


def fixed_interval(route, every_km):
    if every_km < MIN_SEGMENT_KM:
        raise SegmentationError("The interval must be a positive distance in km.")
    total, items, n = route.length_km, [Boundary(0.0)], 1
    while n * every_km < total - MIN_SEGMENT_KM:
        items.append(Boundary(n * every_km))
        n += 1
    items.append(Boundary(total))
    return Boundaries(items)


def custom_distances(route, distances, sequential=False):
    """`distances` are km from the start, or (sequential=True) the length of each leg."""
    if not distances:
        raise SegmentationError("Enter at least one distance.")
    if any(d <= 0 for d in distances):
        raise SegmentationError("Distances must be greater than zero.")
    if sequential:
        distances = [sum(distances[: i + 1]) for i in range(len(distances))]
    total = route.length_km
    too_far = [d for d in distances if d > total + MIN_SEGMENT_KM]
    if too_far:
        raise SegmentationError(f"{too_far[0]:g} km is beyond the end of the route ({total:.2f} km).")
    items = [Boundary(0.0)]
    for d in sorted(distances):
        if d - items[-1].km >= MIN_SEGMENT_KM and total - d >= MIN_SEGMENT_KM:
            items.append(Boundary(d))
    items.append(Boundary(total))
    return Boundaries(items)


def _passes(route, wp):
    """One (km, metres off) for each separate time the route comes within range of the waypoint."""
    found, best, closest = [], None, float("inf")
    for p in route.points:
        off = haversine_distance(p.lat, p.lon, wp.lat, wp.lon)
        closest = min(closest, off)
        if off <= MAX_OFF_ROUTE_M:
            if best is None or off < best[1]:
                best = (p.km, off)
        elif best is not None:
            found.append(best)
            best = None
    if best is not None:
        found.append(best)
    return found, closest


def from_waypoints(route, waypoints, in_route_order=True, units=METRIC):
    """Boundaries at the track point nearest each waypoint.

    in_route_order=True (typed in by the user): each one is looked for after the one before,
    so loops and out-and-backs resolve correctly. False (embedded in the file, where the order
    means nothing): the closest pass is used and ambiguity is reported.
    """
    if not waypoints:
        raise SegmentationError("There are no waypoints to use.")
    warnings, matched, position = [], [], 0.0
    for wp in waypoints:
        passes, closest = _passes(route, wp)
        if not passes:
            warnings.append(f"{wp.name}: {units.h(closest):,.0f} {units.height} from the route, so it was left out. "
                            "Check the coordinates.")
            continue
        if in_route_order:
            later = [p for p in passes if p[0] >= position - MIN_SEGMENT_KM]
            if not later:
                warnings.append(f"{wp.name}: the route doesn't pass it after the previous waypoint, "
                                "so it was left out. Check the order.")
                continue
            km = later[0][0]
            position = km
            if len(later) > 1:
                at = ", ".join(f"{units.d(p[0]):.1f}" for p in later)
                warnings.append(f"{wp.name}: the route passes it {len(later)} times from here on ({units.dist} {at}); "
                                f"used the first, {units.dist} {units.d(km):.1f}.")
        else:
            km = min(passes, key=lambda p: p[1])[0]
            if len(passes) > 1:
                at = ", ".join(f"{units.d(p[0]):.1f}" for p in passes)
                warnings.append(f"{wp.name}: the route passes it {len(passes)} times ({units.dist} {at}); "
                                f"used {units.dist} {units.d(km):.1f}.")
        matched.append(Boundary(km, wp.name))
    if not matched:
        raise SegmentationError("No waypoint is on this route. " + " ".join(warnings))

    total, items = route.length_km, [Boundary(0.0, "Start")]
    for b in sorted(matched, key=lambda b: b.km):
        if b.km < MIN_SEGMENT_KM:
            items[0] = Boundary(0.0, b.name)
        elif b.km - items[-1].km < MIN_SEGMENT_KM:
            warnings.append(f"{b.name} is at the same place as {items[-1].name}; merged.")
        else:
            items.append(b)
    if total - items[-1].km < MIN_SEGMENT_KM and len(items) > 1:
        items[-1] = Boundary(total, items[-1].name)
    else:
        items.append(Boundary(total, "Finish"))
    return Boundaries(items, warnings)


def segments(route, boundaries):
    out = []
    for n, (a, b) in enumerate(zip(boundaries.items, boundaries.items[1:]), 1):
        (gain_a, loss_a), (gain_b, loss_b) = route.climb_at(a.km), route.climb_at(b.km)
        out.append(Segment(b.name or f"Segment {n}", a.km, b.km, gain_b - gain_a, loss_b - loss_a,
                           climb_known=route.has_elevation))
    return out


def with_climb(parts, gains_m):
    """The same segments with climb typed in, one figure in metres for each."""
    if len(gains_m) != len(parts) or any(g is None or g < 0 for g in gains_m):
        raise SegmentationError("Enter the climb for every segment (0 if it is flat).")
    return [replace(p, gain_m=float(g), climb_known=True) for p, g in zip(parts, gains_m)]
