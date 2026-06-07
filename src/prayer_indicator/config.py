"""User configuration for the Prayer Indicator.

Loads ``~/.config/prayer-indicator/config.toml`` if present, otherwise falls
back to defaults for Istanbul with calculation parameters close to Diyanet.
"""

from __future__ import annotations

import os
import sys
from dataclasses import dataclass, field, replace
from pathlib import Path
from typing import Any, Mapping

if sys.version_info >= (3, 11):
    import tomllib
else:  # pragma: no cover
    import tomli as tomllib  # type: ignore[no-redef]


def _config_home() -> Path:
    base = os.environ.get("XDG_CONFIG_HOME") or str(Path.home() / ".config")
    return Path(base)


DEFAULT_CONFIG_PATH = _config_home() / "prayer-indicator" / "config.toml"


@dataclass(frozen=True)
class Location:
    name: str = "İstanbul"
    latitude: float = 41.0082
    longitude: float = 28.9784
    timezone: float = 3.0  # UTC offset in hours


@dataclass(frozen=True)
class Method:
    """Calculation parameters.

    Defaults approximate the Diyanet (Türkiye) method when combined with the
    ``Temkin`` adjustments below.
    """

    fajr_angle: float = 18.0
    isha_angle: float = 17.0
    asr_factor: int = 1  # 1 = Shafi, 2 = Hanafi
    horizon_angle: float = 0.833  # standard atmospheric refraction


@dataclass(frozen=True)
class Temkin:
    """Per-prayer minute offsets applied after astronomical calculation."""

    fajr: int = -2
    sunrise: int = -7
    dhuhr: int = 5
    asr: int = 4
    maghrib: int = 7
    isha: int = 1

    def as_dict(self) -> dict[str, int]:
        return {
            "fajr": self.fajr,
            "sunrise": self.sunrise,
            "dhuhr": self.dhuhr,
            "asr": self.asr,
            "maghrib": self.maghrib,
            "isha": self.isha,
        }


@dataclass(frozen=True)
class Display:
    language: str = "tr"           # "tr" or "en"
    notify_before_minutes: int = 60
    tick_seconds: int = 20


@dataclass(frozen=True)
class Config:
    location: Location = field(default_factory=Location)
    method: Method = field(default_factory=Method)
    temkin: Temkin = field(default_factory=Temkin)
    display: Display = field(default_factory=Display)


def _merge(default: Any, data: Mapping[str, Any]) -> Any:
    """Return a dataclass instance with overrides from ``data`` applied."""
    if not data:
        return default
    known = {f.name for f in default.__dataclass_fields__.values()}  # type: ignore[attr-defined]
    overrides = {k: v for k, v in data.items() if k in known}
    return replace(default, **overrides)


def load(path: Path | None = None) -> Config:
    """Load configuration from ``path`` (defaults to ``DEFAULT_CONFIG_PATH``).

    Missing sections fall back to defaults; unknown keys are ignored so that
    the file remains forward compatible.
    """

    p = path or DEFAULT_CONFIG_PATH
    if not p.exists():
        return Config()

    with p.open("rb") as f:
        data = tomllib.load(f)

    return Config(
        location=_merge(Location(), data.get("location", {})),
        method=_merge(Method(), data.get("method", {})),
        temkin=_merge(Temkin(), data.get("temkin", {})),
        display=_merge(Display(), data.get("display", {})),
    )
