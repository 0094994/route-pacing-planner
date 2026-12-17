"""Turn noisy elevation into trustworthy climb and descent (shared by GPX and activity files)."""
from __future__ import annotations

WINDOW_M = 50.0       # moving-average width, by distance rather than point count
THRESHOLD_M = 3.0     # a rise or fall smaller than this is treated as noise


def smooth(ele, km, window_m=WINDOW_M):
    half = window_m / 2000.0
    out, lo, hi, total = [], 0, 0, 0.0
    for i in range(len(ele)):
        while hi < len(ele) and km[hi] <= km[i] + half:
            total += ele[hi]
            hi += 1
        while km[lo] < km[i] - half:
            total -= ele[lo]
            lo += 1
        out.append(total / (hi - lo))
    return out


def _turning_points(ele, threshold):
    """Indices of the peaks and troughs separated by at least `threshold` metres."""
    pivots, direction = [0], 0
    lo = hi = ext = 0
    for i in range(1, len(ele)):
        if direction == 0:
            lo = i if ele[i] < ele[lo] else lo
            hi = i if ele[i] > ele[hi] else hi
            if ele[i] - ele[lo] >= threshold:
                direction, ext = 1, i
                if lo:
                    pivots.append(lo)
            elif ele[hi] - ele[i] >= threshold:
                direction, ext = -1, i
                if hi:
                    pivots.append(hi)
        elif (ele[i] - ele[ext]) * direction > 0:
            ext = i
        elif (ele[ext] - ele[i]) * direction >= threshold:
            pivots.append(ext)
            direction, ext = -direction, i
    if direction and ext != pivots[-1]:
        pivots.append(ext)
    return pivots


def cumulative_climb(ele, threshold=THRESHOLD_M):
    """Per-point cumulative (gain, loss). Climb is counted only on legs of `threshold` or more,
    and placed where it happens, so segment totals add up to the route total."""
    gain, loss = [0.0] * len(ele), [0.0] * len(ele)
    pivots = _turning_points(ele, threshold)
    g = d = 0.0
    done = 0
    for a, b in zip(pivots, pivots[1:]):
        rising = ele[b] > ele[a]
        best = ele[a]
        for i in range(a + 1, b + 1):
            if rising and ele[i] > best:
                g += ele[i] - best
                best = ele[i]
            elif not rising and ele[i] < best:
                d += best - ele[i]
                best = ele[i]
            gain[i], loss[i] = g, d
        done = b
    for i in range(done + 1, len(ele)):
        gain[i], loss[i] = g, d
    return gain, loss
