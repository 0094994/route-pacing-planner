from datetime import datetime, timedelta, timezone

import pytest

from route_pacing_planner.sun import altitude, is_dark

LONDON = (51.5, -0.13)


def utc(*args):
    return datetime(*args, tzinfo=timezone.utc)


@pytest.mark.parametrize("sunrise,sunset", [
    (utc(2027, 6, 21, 3, 43), utc(2027, 6, 21, 20, 21)),
    (utc(2027, 12, 21, 8, 4), utc(2027, 12, 21, 15, 53)),
])
def test_sunrise_and_sunset_within_five_minutes(sunrise, sunset):
    five = timedelta(minutes=5)
    assert is_dark(sunrise - five, *LONDON) and not is_dark(sunrise + five, *LONDON)
    assert not is_dark(sunset - five, *LONDON) and is_dark(sunset + five, *LONDON)


def test_sun_overhead_on_the_equator_at_the_equinox():
    assert altitude(utc(2027, 3, 20, 12, 7), 0, 0) > 88
