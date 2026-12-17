"""Plain data shared by parsing, segmentation and (later) pacing."""
from __future__ import annotations

from bisect import bisect_right
from dataclasses import dataclass, field
from functools import cached_property


@dataclass(frozen=True)
class TrackPoint:
    lat: float
    lon: float
    ele: float          # smoothed, metres
    km: float           # distance along the route
    gain: float         # cumulative climb so far, metres
    loss: float         # cumulative descent so far, metres


@dataclass(frozen=True)
class Waypoint:
    name: str
    lat: float
    lon: float


@dataclass
class Route:
    name: str
    points: list[TrackPoint]
    waypoints: list[Waypoint] = field(default_factory=list)
    has_elevation: bool = True    # False: climb must be typed in per segment

    @property
    def length_km(self):
        return self.points[-1].km

    @property
    def gain_m(self):
        return self.points[-1].gain

    @property
    def loss_m(self):
        return self.points[-1].loss

    @cached_property
    def _kms(self):
        return [p.km for p in self.points]

    def climb_at(self, km):
        """(cumulative gain, cumulative loss) at any distance, interpolated between points."""
        i = bisect_right(self._kms, km)
        if i <= 0:
            return 0.0, 0.0
        if i >= len(self.points):
            return self.gain_m, self.loss_m
        a, b = self.points[i - 1], self.points[i]
        f = (km - a.km) / (b.km - a.km) if b.km > a.km else 0.0
        return a.gain + f * (b.gain - a.gain), a.loss + f * (b.loss - a.loss)


@dataclass(frozen=True)
class Boundary:
    km: float
    name: str = ""


@dataclass(frozen=True)
class Segment:
    label: str
    start_km: float
    end_km: float
    gain_m: float
    loss_m: float
    climb_known: bool = True

    @property
    def dist_km(self):
        return self.end_km - self.start_km

    @property
    def climb_rate(self):
        """Metres of climb per km."""
        return self.gain_m / self.dist_km
