"""The method: flat pace from recent runs, applied to each segment of a route.

Fade is applied kilometre by kilometre, so the total doesn't depend on how the route is split,
and each baseline run's own fade is taken out before the flat pace is worked out.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime, timedelta
from math import ceil

from .models import Segment
from .sun import is_dark
from .units import METRIC

CLIMB_KM_PER_1000M = 8.0      # 100 m of climb costs the same as 0.8 km of flat
FADE_PER_KM = 0.005
STEEP_FROM_M_PER_KM = 30.0
STEEP_PER_M_PER_KM = 0.002
STEEP_CAP = 0.10
NIGHT_BASE = 1.08             # slower in the dark, and more so the further in
NIGHT_PER_KM = 0.00008
HEAT = {"Cool": 1.0, "Warm": 1.08, "Hot": 1.15, "Extreme": 1.25}
HEAT_FROM_S, HEAT_TO_S = 12 * 3600, 17 * 3600      # heat only slows running in the afternoon
STEP_KM = 0.25                # how finely a segment is walked, to catch nightfall part way

RECOMMENDED_RUNS = 3
RECOMMENDED_KM = 32.2
RECENT_DAYS = 84


class PacingError(ValueError):
    pass


@dataclass(frozen=True)
class Run:
    """One baseline run, from a file (activity.Activity has the same fields) or typed in."""
    moving_s: float
    dist_km: float
    gain_m: float
    start: datetime | None = None
    night_factor: float = 1.0     # how much darkness slowed it on average (1.0: all in daylight)
    heat: str = "Cool"            # how hot it was, one of HEAT
    afternoon: float = 1.0        # share run between 12:00 and 17:00; 1.0 when not known
    include: bool = True          # unticked runs are kept but not used
    own_fade: float | None = None # rough fade measured in this run, shown only


@dataclass
class Baseline:
    flat_pace_s: float        # seconds per flat km when fresh
    longest_km: float
    warnings: list[str] = field(default_factory=list)


@dataclass(frozen=True)
class Leg:
    segment: Segment
    run_s: float
    stop_s: float             # stop at the end of this segment
    arrive_s: float           # time since the start on arrival, including earlier stops
    dark_km: float = 0.0
    hot_km: float = 0.0

    @property
    def pace_s(self):
        return self.run_s / self.segment.dist_km


def night_multiplier(km):
    return NIGHT_BASE + NIGHT_PER_KM * km


def effort_km(dist_km, gain_m):
    return dist_km + gain_m / 1000.0 * CLIMB_KM_PER_1000M


def _fresh_effort_km(run, fade):
    """What a run would have cost without tiring: its effort distance with its own average fade
    and steep penalty put back, so both are counted only once in a plan."""
    return (effort_km(run.dist_km, run.gain_m) * (1 + fade * run.dist_km / 2)
            * steep_factor(run.gain_m / run.dist_km) * run.night_factor
            * (1 + (HEAT[run.heat] - 1) * run.afternoon))


def baseline(runs, now=None, fade=FADE_PER_KM):
    """Fresh flat pace: total moving time over total effort, pooled across the runs."""
    if not runs:
        raise PacingError("Add at least one recent run.")
    runs = [r for r in runs if getattr(r, "include", True)]
    if not runs:
        raise PacingError("Tick at least one run to use.")
    for r in runs:
        if r.moving_s <= 0 or r.dist_km <= 0 or r.gain_m < 0:
            raise PacingError("Each run needs a time and distance above zero, and climb of zero or more.")
    pace = sum(r.moving_s for r in runs) / sum(_fresh_effort_km(r, fade) for r in runs)
    out = Baseline(pace, max(r.dist_km for r in runs))

    long_runs = sum(r.dist_km >= RECOMMENDED_KM for r in runs)
    if long_runs < RECOMMENDED_RUNS:
        out.warnings.append(
            f"{long_runs} of the recommended {RECOMMENDED_RUNS} runs of {RECOMMENDED_KM:g} km (20 miles) "
            "or more. The plan is less accurate with fewer.")
    if len(runs) == 1:
        out.warnings.append("Only one run is in use, so one unusual day can throw the plan out. "
                            "Use two or more if you can.")
    now = now or datetime.now()
    old = sum(1 for r in runs if r.start and (now - r.start.replace(tzinfo=None)).days > RECENT_DAYS)
    if old:
        out.warnings.append(f"{old} of these runs {'is' if old == 1 else 'are'} more than 12 weeks old.")
    if not 150 <= pace <= 1200:
        out.warnings.append("The flat pace from these runs looks implausible. Check their figures.")
    return out


def steep_factor(climb_rate):
    return 1 + min(STEEP_CAP, max(0.0, climb_rate - STEEP_FROM_M_PER_KM) * STEEP_PER_M_PER_KM)


def _pieces(route, seg, fade):
    """(length, mid-point km, faded effort km) for each short stretch of a segment."""
    cuts = [seg.start_km, *(p.km for p in route.points if seg.start_km < p.km < seg.end_km), seg.end_km]
    for a, b in zip(cuts, cuts[1:]):
        steps = max(1, ceil((b - a) / STEP_KM))
        for i in range(steps):
            x, y = a + (b - a) * i / steps, a + (b - a) * (i + 1) / steps
            if route.has_elevation:
                gain = route.climb_at(y)[0] - route.climb_at(x)[0]
            else:                      # typed climb: assume it is spread evenly along the segment
                gain = seg.gain_m * (y - x) / seg.dist_km
            yield y - x, (x + y) / 2, effort_km(y - x, gain) * (1 + fade * (x + y) / 2)


def plan(route, segments, base, fade=FADE_PER_KM, stops_s=None, margin=0.0, start=None,
         heat="Cool", start_clock_s=None):
    """`stops_s` maps a segment's index to the stop at its end.
    `margin` is a safety allowance on running time (0.05 = 5% slower); stops are not stretched.
    `start` (date and time, with its time zone) switches on the night allowance.
    `heat` needs to know the time of day: from `start`, or else `start_clock_s` (after midnight)."""
    if fade < 0:
        raise PacingError("The fade rate can't be negative.")
    if margin < 0:
        raise PacingError("The safety margin can't be negative.")
    if heat not in HEAT:
        raise PacingError(f"Heat should be one of: {', '.join(HEAT)}.")
    here = route.points[0]

    def afternoon(elapsed):
        if start:
            local = (start + timedelta(seconds=elapsed)).astimezone()
            tod = local.hour * 3600 + local.minute * 60 + local.second
        elif start_clock_s is not None:
            tod = (start_clock_s + elapsed) % 86400
        else:
            return False
        return HEAT_FROM_S <= tod <= HEAT_TO_S

    stops_s, legs, clock = stops_s or {}, [], 0.0
    for i, seg in enumerate(segments):
        if seg.dist_km <= 0:
            raise PacingError(f"{seg.label} has no distance.")
        if not seg.climb_known:
            raise PacingError(f"This route has no heights. Enter the climb for {seg.label}.")
        pace = base.flat_pace_s * steep_factor(seg.climb_rate) * (1 + margin)
        run = dark_km = hot_km = 0.0
        for length, km, effort in _pieces(route, seg, fade):
            seconds = effort * pace
            if start and is_dark(start + timedelta(seconds=clock + run), here.lat, here.lon):
                seconds *= night_multiplier(km)
                dark_km += length
            if HEAT[heat] > 1 and afternoon(clock + run):
                seconds *= HEAT[heat]
                hot_km += length
            run += seconds
        stop = stops_s.get(i, 0.0) if i < len(segments) - 1 else 0.0
        arrive = clock + run
        legs.append(Leg(seg, run, stop, arrive, dark_km, hot_km))
        clock = arrive + stop
    return legs


def extrapolation_warning(route, base, units=METRIC):
    if route.length_km > 1.5 * base.longest_km:
        return (f"This route ({units.d(route.length_km):.0f} {units.dist}) is much longer than your longest run "
                f"({units.d(base.longest_km):.0f} {units.dist}). Times late in the route are a rougher guess.")
    return None
