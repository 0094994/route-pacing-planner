"""Metric or imperial for what is typed and shown. Everything is calculated in km and metres."""
from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True)
class Units:
    name: str
    dist: str          # label for distances
    height: str        # label for climb
    word: str          # "km" or "mile", as in "per mile"
    km_per: float      # km in one display distance unit
    m_per: float       # metres in one display height unit

    def d(self, km):                  # km -> shown distance
        return km / self.km_per

    def km(self, shown):
        return shown * self.km_per

    def h(self, metres):              # metres -> shown climb
        return metres / self.m_per

    def m(self, shown):
        return shown * self.m_per

    def pace(self, seconds_per_km):
        return seconds_per_km * self.km_per

    def rate(self, m_per_km):         # climb per distance
        return m_per_km * self.km_per / self.m_per

    def fade(self, per_km):           # fraction per km -> per shown unit
        return per_km * self.km_per


METRIC = Units("metric", "km", "m", "km", 1.0, 1.0)
IMPERIAL = Units("imperial", "mi", "ft", "mile", 1.609344, 0.3048)
UNITS = {u.name: u for u in (METRIC, IMPERIAL)}
