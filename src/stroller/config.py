"""One place for thresholds, lifts and keys.

Thresholds and lifts live in `config/`; keys come from environment variables only.
"""

from __future__ import annotations

import os
import re
import tomllib
from dataclasses import dataclass
from datetime import date, datetime, time
from pathlib import Path
from zoneinfo import ZoneInfo

import yaml

ROOT = Path(__file__).resolve().parents[2]
CONFIG_DIR = ROOT / "config"
LISBON = ZoneInfo("Europe/Lisbon")


class ConfigError(Exception):
    pass


# --- thresholds ---------------------------------------------------------------------


@dataclass(frozen=True)
class Thresholds:
    uphill_limits: list[int]
    downhill_extra: float
    slow_from: float
    gentler_by: float
    same_way_m: float
    ask_when_extra_over_share: float
    slope_tolerance: float
    max_waypoints: int
    snap_limit_m: float


def load_thresholds(path: Path = CONFIG_DIR / "thresholds.toml") -> Thresholds:
    t = tomllib.loads(path.read_text())
    return Thresholds(
        uphill_limits=list(t["slope"]["uphill_limits"]),
        downhill_extra=float(t["slope"]["downhill_extra"]),
        slow_from=float(t["slope"]["slow_from"]),
        gentler_by=float(t["compare"]["gentler_by"]),
        same_way_m=float(t["compare"]["same_way_m"]),
        ask_when_extra_over_share=float(t["compare"]["ask_when_extra_over_share"]),
        slope_tolerance=float(t["check"]["slope_tolerance"]),
        max_waypoints=int(t["check"]["max_waypoints"]),
        snap_limit_m=float(t["check"]["snap_limit_m"]),
    )


def _num(x: float) -> str:
    return f"{x:g}"


def stroller_model(limit: int, t: Thresholds) -> dict:
    """GraphHopper custom model for a stair-free profile with uphill limit `limit` %.

    Applied on top of GraphHopper's foot.json.
    """
    soft = limit / 2
    return {
        "priority": [
            {"if": "road_class == STEPS", "multiply_by": "0"},
            {"if": "road_class == MOTORWAY || road_class == TRUNK", "multiply_by": "0"},
            {"if": f"average_slope > {_num(limit)}", "multiply_by": "0"},
            {"if": f"average_slope < -{_num(limit + t.downhill_extra)}", "multiply_by": "0"},
            {"if": f"average_slope > {_num(soft)}", "multiply_by": "0.5"},
            {"if": f"average_slope < -{_num(soft + 1)}", "multiply_by": "0.75"},
        ],
        "speed": [
            {"if": f"average_slope > {_num(soft)}", "multiply_by": "0.7"},
            {"else_if": f"average_slope > {_num(t.slow_from)}", "multiply_by": "0.85"},
        ],
    }


# --- lifts --------------------------------------------------------------------------

REQUIRED_LIFT_FIELDS = (
    "id", "name", "kind", "bottom", "top", "hours", "stroller_ok", "running", "last_checked",
)
HOURS = re.compile(r"^(\d{2}):(\d{2})-(\d{2}):(\d{2})$")


@dataclass(frozen=True)
class Lift:
    id: str
    name: str
    kind: str
    bottom: tuple[float, float]
    top: tuple[float, float]
    hours: tuple[time, time] | None  # None: hours not published
    stroller_ok: bool
    running: bool
    last_checked: date
    note: str = ""

    def is_open(self, at: datetime) -> bool:
        if self.hours is None:
            return True
        local = at.astimezone(LISBON) if at.tzinfo else at
        opens, closes = self.hours
        return opens <= local.time() < closes


def _parse_lift(raw: dict) -> Lift:
    label = raw.get("name") or raw.get("id") or "unnamed lift"
    missing = [f for f in REQUIRED_LIFT_FIELDS if f not in raw]
    if missing:
        raise ConfigError(f"lift {label!r} is missing {', '.join(missing)}")
    if raw["hours"] == "unknown":
        hours = None
    else:
        m = HOURS.match(str(raw["hours"]))
        if not m:
            raise ConfigError(f"lift {label!r}: hours must be HH:MM-HH:MM or 'unknown'")
        h1, m1, h2, m2 = map(int, m.groups())
        try:
            hours = (time(h1, m1), time(h2, m2))
        except ValueError as e:
            raise ConfigError(f"lift {label!r}: hours {raw['hours']!r} are not valid times") from e
        if hours[0] >= hours[1]:
            raise ConfigError(f"lift {label!r}: hours must open before they close")
    if raw["kind"] not in ("lift", "funicular"):
        raise ConfigError(f"lift {label!r}: kind must be 'lift' or 'funicular'")
    for flag in ("stroller_ok", "running"):
        if not isinstance(raw[flag], bool):
            raise ConfigError(f"lift {label!r}: {flag} must be true or false")
    checked = raw["last_checked"]
    if not isinstance(checked, date):
        try:
            checked = date.fromisoformat(str(checked))
        except ValueError as e:
            raise ConfigError(f"lift {label!r}: last_checked must be a date") from e
    return Lift(
        id=raw["id"],
        name=raw["name"],
        kind=raw["kind"],
        bottom=tuple(raw["bottom"]),
        top=tuple(raw["top"]),
        hours=hours,
        stroller_ok=raw["stroller_ok"],
        running=raw["running"],
        last_checked=checked,
        note=raw.get("note", ""),
    )


def load_lifts(path: Path = CONFIG_DIR / "lifts.yaml") -> list[Lift]:
    data = yaml.safe_load(path.read_text()) or {}
    return [_parse_lift(raw) for raw in data.get("lifts", [])]


def available_lifts(lifts: list[Lift], at: datetime) -> list[Lift]:
    """Lifts a stroller can use at `at` (a naive time is taken as Lisbon time)."""
    return [lift for lift in lifts if lift.running and lift.stroller_ok and lift.is_open(at)]


# --- keys ---------------------------------------------------------------------------


def secret(name: str) -> str:
    """A key from the environment; there is deliberately no file or default fallback."""
    value = os.environ.get(name)
    if not value:
        raise ConfigError(f"set the {name} environment variable")
    return value
