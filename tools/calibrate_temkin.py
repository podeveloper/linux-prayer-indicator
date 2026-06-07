#!/usr/bin/env python3
"""Calibrate per-prayer ``[temkin]`` offsets against an official calendar.

The Diyanet (and most national authorities) publish prayer times in monthly
or yearly tables. Take that table, save it as a CSV, then run::

    python tools/calibrate_temkin.py path/to/diyanet.csv

The script will recompute prayer times for each row with the *current* user
configuration (without temkin), compare them to the reference, and print the
median deviation per prayer in minutes. Those medians are the temkin values
that minimize the residual error — copy them into
``~/.config/prayer-indicator/config.toml``, or pass ``--write`` to do it
automatically.

CSV format
----------

Required header (case-insensitive, order-independent)::

    date,fajr,sunrise,dhuhr,asr,maghrib,isha

* ``date`` is ``YYYY-MM-DD``.
* Each prayer column is ``HH:MM`` in 24-hour local clock time.

A sample file lives at ``examples/diyanet_sample.csv``.

No network is used. The Diyanet site publishes monthly tables you can copy /
paste into a spreadsheet and export as CSV.
"""

from __future__ import annotations

import argparse
import csv
import sys
from datetime import date, datetime
from pathlib import Path
from statistics import median

# Allow running from a checkout without installing.
_HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(_HERE.parent / "src"))

from prayer_indicator.config import Config, Temkin, load  # noqa: E402
from prayer_indicator.praytimes import (  # noqa: E402
    PRAYER_KEYS,
    compute_prayer_times,
    hours_to_dt,
)

REQUIRED_COLS = ("date",) + PRAYER_KEYS


def _parse_row(row: dict[str, str]) -> tuple[date, dict[str, datetime]]:
    d = datetime.strptime(row["date"].strip(), "%Y-%m-%d").date()
    times: dict[str, datetime] = {}
    for key in PRAYER_KEYS:
        raw = row[key].strip()
        # Tolerate both "HH:MM" and "H:MM"
        hh, mm = raw.split(":")
        times[key] = datetime(d.year, d.month, d.day, int(hh), int(mm))
    return d, times


def _read_csv(path: Path) -> list[tuple[date, dict[str, datetime]]]:
    with path.open(newline="", encoding="utf-8") as f:
        reader = csv.DictReader(f)
        if reader.fieldnames is None:
            raise SystemExit(f"{path}: empty CSV")
        # Normalize header names
        normalized = [c.strip().lower() for c in reader.fieldnames]
        reader.fieldnames = normalized
        missing = [c for c in REQUIRED_COLS if c not in normalized]
        if missing:
            raise SystemExit(
                f"{path}: missing columns: {', '.join(missing)}\n"
                f"required: {', '.join(REQUIRED_COLS)}"
            )
        rows: list[tuple[date, dict[str, datetime]]] = []
        for row in reader:
            try:
                rows.append(_parse_row({k: row[k] for k in normalized}))
            except (ValueError, KeyError) as exc:
                raise SystemExit(f"{path}: bad row {row}: {exc}")
    if not rows:
        raise SystemExit(f"{path}: no data rows")
    return rows


def calibrate(
    rows: list[tuple[date, dict[str, datetime]]],
    config: Config,
) -> tuple[dict[str, int], dict[str, dict[str, float]]]:
    """Return (suggested_temkin_minutes, per_prayer_stats)."""

    # Compute residuals (reference_minute - computed_minute) per prayer.
    zero_temkin = Temkin(fajr=0, sunrise=0, dhuhr=0, asr=0, maghrib=0, isha=0)
    residuals: dict[str, list[float]] = {k: [] for k in PRAYER_KEYS}

    for d, ref_times in rows:
        computed_hours = compute_prayer_times(
            d, config.location, config.method, zero_temkin
        )
        for key in PRAYER_KEYS:
            computed_dt = hours_to_dt(d, computed_hours[key])
            delta = (ref_times[key] - computed_dt).total_seconds() / 60.0
            residuals[key].append(delta)

    suggested: dict[str, int] = {}
    stats: dict[str, dict[str, float]] = {}
    for key in PRAYER_KEYS:
        vals = residuals[key]
        med = median(vals)
        mean = sum(vals) / len(vals)
        max_abs_residual_after = max(abs(v - med) for v in vals)
        suggested[key] = int(round(med))
        stats[key] = {
            "n": len(vals),
            "median": med,
            "mean": mean,
            "min": min(vals),
            "max": max(vals),
            "max_abs_after": max_abs_residual_after,
        }
    return suggested, stats


def render_toml_section(temkin: dict[str, int]) -> str:
    lines = ["[temkin]"]
    width = max(len(k) for k in PRAYER_KEYS)
    for key in PRAYER_KEYS:
        lines.append(f"{key:<{width}} = {temkin[key]}")
    return "\n".join(lines) + "\n"


def write_config_section(config_path: Path, temkin: dict[str, int]) -> None:
    """Replace (or append) the [temkin] section of an existing TOML file."""

    if config_path.exists():
        text = config_path.read_text(encoding="utf-8")
    else:
        config_path.parent.mkdir(parents=True, exist_ok=True)
        text = ""

    new_section = render_toml_section(temkin).rstrip() + "\n"

    if "[temkin]" in text:
        lines = text.splitlines(keepends=True)
        out: list[str] = []
        in_section = False
        for line in lines:
            stripped = line.strip()
            if stripped == "[temkin]":
                in_section = True
                out.append(new_section + "\n")
                continue
            if in_section and stripped.startswith("[") and stripped.endswith("]"):
                in_section = False
                out.append(line)
                continue
            if not in_section:
                out.append(line)
        text = "".join(out)
    else:
        if text and not text.endswith("\n"):
            text += "\n"
        text += "\n" + new_section

    config_path.write_text(text, encoding="utf-8")


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description=(
            "Calibrate the [temkin] offsets in prayer-indicator's config "
            "against an official reference calendar (CSV)."
        )
    )
    parser.add_argument("csv", type=Path, help="reference calendar CSV")
    parser.add_argument(
        "--config",
        type=Path,
        default=None,
        help="config.toml to update (defaults to ~/.config/prayer-indicator/config.toml)",
    )
    parser.add_argument(
        "--write",
        action="store_true",
        help="overwrite the [temkin] section in the config file",
    )
    args = parser.parse_args(argv)

    rows = _read_csv(args.csv)
    config = load(args.config)
    suggested, stats = calibrate(rows, config)

    print(f"Reference rows: {len(rows)}  Location: {config.location.name}")
    print()
    print(f"{'prayer':8s}  {'median':>7s}  {'mean':>7s}  {'min':>6s}  {'max':>6s}  {'± after':>8s}")
    for key in PRAYER_KEYS:
        s = stats[key]
        print(
            f"{key:8s}  "
            f"{s['median']:+7.2f}  "
            f"{s['mean']:+7.2f}  "
            f"{s['min']:+6.1f}  "
            f"{s['max']:+6.1f}  "
            f"{s['max_abs_after']:8.2f}"
        )
    print()
    print("Suggested config snippet:")
    print()
    print(render_toml_section(suggested))

    if args.write:
        target = args.config or (
            Path.home() / ".config" / "prayer-indicator" / "config.toml"
        )
        write_config_section(target, suggested)
        print(f"Updated {target}")

    return 0


if __name__ == "__main__":
    raise SystemExit(main())
