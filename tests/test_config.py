import json
from datetime import UTC, datetime
from pathlib import Path

import pytest
import yaml

from stroller import config

ROOT = Path(__file__).resolve().parent.parent

LIFT = {
    "id": "se",
    "name": "Elevador da Sé",
    "kind": "lift",
    "bottom": [38.70934, -9.13330],
    "top": [38.70975, -9.13290],
    "hours": "08:00-21:00",
    "stroller_ok": True,
    "running": True,
    "last_checked": "2026-11-19",
}


def write_lifts(tmp_path, *lifts):
    path = tmp_path / "lifts.yaml"
    path.write_text(yaml.safe_dump({"lifts": list(lifts)}, allow_unicode=True))
    return path


@pytest.mark.parametrize("field", ["last_checked", "stroller_ok"])
def test_lift_missing_a_required_field_does_not_load(tmp_path, field):
    lift = {k: v for k, v in LIFT.items() if k != field}
    with pytest.raises(config.ConfigError, match="Elevador da Sé") as err:
        config.load_lifts(write_lifts(tmp_path, lift))
    assert field in str(err.value)


def test_lift_that_is_not_running_is_not_available(tmp_path):
    lifts = config.load_lifts(write_lifts(tmp_path, LIFT, {**LIFT, "id": "x", "running": False}))
    at = datetime(2026, 12, 3, 12, 0)
    assert [lift.id for lift in config.available_lifts(lifts, at)] == ["se"]


def test_lift_not_for_strollers_is_not_available(tmp_path):
    lifts = config.load_lifts(write_lifts(tmp_path, {**LIFT, "stroller_ok": False}))
    assert config.available_lifts(lifts, datetime(2026, 12, 3, 12, 0)) == []


@pytest.mark.parametrize(
    ("hour", "minute", "open_"),
    [(7, 59, False), (8, 0, True), (20, 59, True), (21, 0, False), (22, 0, False)],
)
def test_lift_outside_its_hours_is_not_available(tmp_path, hour, minute, open_):
    lifts = config.load_lifts(write_lifts(tmp_path, LIFT))
    at = datetime(2026, 12, 3, hour, minute)
    assert bool(config.available_lifts(lifts, at)) is open_


def test_lift_with_unknown_hours_is_available_and_says_so(tmp_path):
    lifts = config.load_lifts(write_lifts(tmp_path, {**LIFT, "hours": "unknown"}))
    (lift,) = config.available_lifts(lifts, datetime(2026, 12, 3, 23, 30))
    assert lift.hours is None


@pytest.mark.parametrize("hours", ["8 to 9", "25:00-26:00", "21:00-08:00", "08:00-08:00"])
def test_bad_hours_do_not_load(tmp_path, hours):
    with pytest.raises(config.ConfigError, match="Elevador da Sé"):
        config.load_lifts(write_lifts(tmp_path, {**LIFT, "hours": hours}))


@pytest.mark.parametrize(
    ("utc", "open_"),
    [
        # Summer: Lisbon is UTC+1, so 20:30 UTC is 21:30 and the lift has closed.
        (datetime(2026, 7, 1, 20, 30, tzinfo=UTC), False),
        # Winter: Lisbon is UTC, so 20:30 UTC is 20:30 and the lift is open.
        (datetime(2026, 12, 3, 20, 30, tzinfo=UTC), True),
        # Summer morning: 06:30 UTC is 07:30 in Lisbon, before opening.
        (datetime(2026, 7, 1, 6, 30, tzinfo=UTC), False),
    ],
)
def test_hours_are_lisbon_time_for_aware_datetimes(tmp_path, utc, open_):
    lifts = config.load_lifts(write_lifts(tmp_path, LIFT))
    assert bool(config.available_lifts(lifts, utc)) is open_


def test_the_project_lift_file_loads():
    lifts = config.load_lifts()
    assert len({lift.id for lift in lifts}) == len(lifts)
    assert any(lift.running for lift in lifts)


def test_router_profiles_match_the_thresholds():
    """The router and the route check read the same slope limits."""
    t = config.load_thresholds()
    gh = yaml.safe_load((ROOT / "config" / "graphhopper.yml").read_text())
    profiles = {p["name"]: p for p in gh["graphhopper"]["profiles"]}
    for limit in t.uphill_limits:
        name = f"stroller_up{limit}"
        assert profiles[name]["custom_model_files"] == ["foot.json", f"stroller-up{limit}.json"]
        on_disk = json.loads((ROOT / "config" / f"stroller-up{limit}.json").read_text())
        assert on_disk == config.stroller_model(limit, t)


def test_stroller_model_forbids_stairs_and_slopes_past_the_limit():
    t = config.load_thresholds()
    model = config.stroller_model(9, t)
    forbidden = {r["if"] for r in model["priority"] if r["multiply_by"] == "0"}
    assert "road_class == STEPS" in forbidden
    assert "average_slope > 9" in forbidden
    assert "average_slope < -11" in forbidden


def test_secret_comes_from_the_environment(monkeypatch):
    monkeypatch.setenv("TELEGRAM_BOT_TOKEN", "abc")
    assert config.secret("TELEGRAM_BOT_TOKEN") == "abc"
    monkeypatch.delenv("TELEGRAM_BOT_TOKEN")
    with pytest.raises(config.ConfigError, match="TELEGRAM_BOT_TOKEN"):
        config.secret("TELEGRAM_BOT_TOKEN")
