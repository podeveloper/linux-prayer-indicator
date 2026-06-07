"""Local prayer time calculation.

A compact implementation of the PrayTimes.org algorithm. Pure standard
library; no network access. The same function is called for any date and
location, so prayer times can be computed offline at any time.
"""

from __future__ import annotations

import math
from datetime import date, datetime

from .config import Location, Method, Temkin

PRAYER_KEYS: tuple[str, ...] = (
    "fajr",
    "sunrise",
    "dhuhr",
    "asr",
    "maghrib",
    "isha",
)


def _dsin(d: float) -> float:
    return math.sin(math.radians(d))


def _dcos(d: float) -> float:
    return math.cos(math.radians(d))


def _dtan(d: float) -> float:
    return math.tan(math.radians(d))


def _darccos(x: float) -> float:
    return math.degrees(math.acos(x))


def _darccot(x: float) -> float:
    return math.degrees(math.atan2(1.0, x))


def _julian_date(y: int, m: int, d: int) -> float:
    if m <= 2:
        y -= 1
        m += 12
    a = math.floor(y / 100)
    b = 2 - a + math.floor(a / 4)
    return (
        math.floor(365.25 * (y + 4716))
        + math.floor(30.6001 * (m + 1))
        + d
        + b
        - 1524.5
    )


def _sun_position(jd: float) -> tuple[float, float]:
    """Return (declination_deg, equation_of_time_hours)."""
    D = jd - 2451545.0
    g = (357.529 + 0.98560028 * D) % 360
    q = (280.459 + 0.98564736 * D) % 360
    L = (q + 1.915 * _dsin(g) + 0.020 * _dsin(2 * g)) % 360
    e = 23.439 - 0.00000036 * D
    RA = math.degrees(math.atan2(_dcos(e) * _dsin(L), _dcos(L))) / 15.0
    eqt = q / 15.0 - (RA % 24)
    decl = math.degrees(math.asin(_dsin(e) * _dsin(L)))
    return decl, eqt


def _time_for_angle(angle: float, lat: float, decl: float) -> float:
    """Hours of half-day for the sun being ``angle`` degrees below horizon."""
    denom = _dcos(lat) * _dcos(decl)
    if denom == 0:
        return float("nan")
    x = (-_dsin(angle) - _dsin(lat) * _dsin(decl)) / denom
    if x > 1 or x < -1:
        return float("nan")
    return _darccos(x) / 15.0


def _asr_time(factor: int, lat: float, decl: float) -> float:
    angle = -_darccot(factor + _dtan(abs(lat - decl)))
    return _time_for_angle(angle, lat, decl)


def compute_prayer_times(
    d: date,
    location: Location,
    method: Method,
    temkin: Temkin,
) -> dict[str, float]:
    """Return prayer times for ``d`` as a dict of name → hours in [0, 24)."""

    jd = _julian_date(d.year, d.month, d.day) - location.longitude / (15.0 * 24.0)
    decl, eqt = _sun_position(jd + 12 / 24.0)

    dhuhr = 12.0 - eqt
    half_day = _time_for_angle(method.horizon_angle, location.latitude, decl)
    sunrise = dhuhr - half_day
    sunset = dhuhr + half_day
    fajr = dhuhr - _time_for_angle(method.fajr_angle, location.latitude, decl)
    isha = dhuhr + _time_for_angle(method.isha_angle, location.latitude, decl)
    asr = dhuhr + _asr_time(method.asr_factor, location.latitude, decl)

    raw = {
        "fajr": fajr,
        "sunrise": sunrise,
        "dhuhr": dhuhr,
        "asr": asr,
        "maghrib": sunset,
        "isha": isha,
    }

    temkin_map = temkin.as_dict()
    out: dict[str, float] = {}
    for key, t in raw.items():
        # convert from solar to local clock time
        t = t + location.timezone - location.longitude / 15.0
        # per-prayer fine adjustment
        t = t + temkin_map.get(key, 0) / 60.0
        out[key] = t % 24
    return out


def hours_to_dt(d: date, hours: float) -> datetime:
    """Convert a 0..24 hour float into a datetime on date ``d``."""
    total_seconds = int(round(hours * 3600))
    h = (total_seconds // 3600) % 24
    m = (total_seconds % 3600) // 60
    s = total_seconds % 60
    return datetime(d.year, d.month, d.day, h, m, s)
