"""Check one trip: Google's walking route against stair-free alternatives.

The first version reuses the checked logic of the risk check (spike/compare_routes.py,
spike/spike_routes.py) as it is; U3 and U4 will move it into src/stroller.

Points are (lat, lon). Route lines from the router and Google are (lon, lat).
"""

from __future__ import annotations

import math
import sys
from pathlib import Path

import httpx

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "spike"))
sys.path.insert(0, str(ROOT / "src"))

import compare_routes as cr  # noqa: E402
import spike_routes as sr  # noqa: E402
from shapely.geometry import Point as ShPoint  # noqa: E402

from stroller.links import google_link  # noqa: E402
from stroller.replies import Trip, Way  # noqa: E402

STAIR_NAMES = {s.osm_id: s.name for s in sr.load_stairs()}


def _way(o: cr.Option, link: str) -> Way:
    names = [STAIR_NAMES.get(i, "") for i in sorted(o.stairs)]
    return Way(minutes=o.time_min, up=o.up, stairs=names, link=link)


def hold_link(
    client: httpx.Client, key: str | None, start, end, ours: sr.Route, baseline: sr.Route | None
):
    """Waypoints that keep Google on our route, and whether that was checked to hold.

    With a Google key: add the point Google strays furthest from, re-check Google's
    route, up to 3 times (as spike_routes.pin_to_google). Without one: pick points
    where our route leaves the ordinary walk, unchecked (held is None)."""
    if not key:
        return sr.pick_waypoints(ours, baseline), None
    our_line = ours.line
    our_grades = sr.dgt_grades(ours.coords)
    waypoints: list[tuple[float, float]] = []
    while True:
        g_coords, _ = sr.google_route_line(client, key, start, end, waypoints)
        g_line = sr.line_m(g_coords)
        stairs = sr.stairs_by_matching(client, g_coords)
        street_stairs = {i for i in stairs if i in STAIR_NAMES} if stairs is not None else None
        g_grades = sr.dgt_grades(g_coords)
        gap = our_line.hausdorff_distance(g_line)
        too_steep = (
            gap > sr.SAME_WAY_M
            and g_grades is not None
            and our_grades is not None
            and g_grades[0] > our_grades[0] + sr.SLOPE_TOLERANCE
        )
        slope_known = (g_grades is not None and our_grades is not None) or gap <= sr.SAME_WAY_M
        holds = street_stairs == set() and slope_known and not too_steep
        if holds or len(waypoints) == sr.MAX_WAYPOINTS:
            return waypoints, holds
        far = max(ours.coords[1:-1], key=lambda c: g_line.distance(ShPoint(sr.to_m(*c))))
        waypoints.append((far[1], far[0]))
        waypoints.sort(key=lambda p: our_line.project(ShPoint(sr.to_m(p[1], p[0]))))


def check_trip(client: httpx.Client, key: str | None, start, end) -> Trip:
    if math.dist(sr.to_m(start[1], start[0]), sr.to_m(end[1], end[0])) < 30:
        return Trip(kind=5, problem="same_place")
    try:
        foot = sr.gh_route(client, "foot", start, end)
    except httpx.HTTPError:
        return Trip(kind=5, problem="router_down")
    if foot is None:
        return Trip(kind=5, problem="no_route")
    pace = foot.time_s / foot.distance_m if foot.distance_m else 0.72

    if key:
        try:
            g_coords, g_dist = sr.google_route_line(client, key, start, end, [])
        except (httpx.HTTPError, KeyError, IndexError):
            return Trip(kind=5, problem="google_down")
        g_stairs = sr.stairs_by_matching(client, g_coords) or set()
        google = cr.measure(
            "google",
            g_coords,
            g_dist * pace / 60,
            g_dist,
            {i for i in g_stairs if i in STAIR_NAMES},
        )
        baseline = "google"
    else:
        # No Google key: compare with the router's ordinary walk, which roughly
        # follows the shortest way, as Google does.
        google = cr.measure(
            "foot",
            foot.coords,
            foot.time_s / 60,
            foot.distance_m,
            {i for i in foot.stairs if i in STAIR_NAMES},
            foot,
        )
        baseline = "foot"
    google_way = _way(google, google_link(start, end))

    options: list[cr.Option] = []
    seen: list = []
    for limit in cr.UPHILL_LIMITS:
        r = sr.gh_route(client, f"stroller_up{limit}", start, end)
        if r is None or not cr.reaches(r, start, end):
            continue
        if any(r.line.hausdorff_distance(s) < 25 for s in seen):
            continue
        seen.append(r.line)
        options.append(
            cr.measure(
                f"limit {limit}%",
                r.coords,
                r.time_s / 60,
                r.distance_m,
                {i for i in r.stairs if i in STAIR_NAMES},
                r,
            )
        )

    best, gentlest, _why = cr.pick_better(google, options)
    if best is None:
        kind = 4 if google.stairs else 1
        return Trip(kind=kind, google=google_way, baseline=baseline)

    extra = best.time_min - google.time_min
    ask = not google.stairs and extra > cr.ASK_WHEN_EXTRA_OVER_SHARE * google.time_min
    wps, held = hold_link(client, key, start, end, best.route, foot)
    better_way = _way(best, google_link(start, end, wps))
    gentlest_way = None
    if gentlest is not None and not ask:
        g_wps, _ = hold_link(client, key, start, end, gentlest.route, foot)
        gentlest_way = _way(gentlest, google_link(start, end, g_wps))
    return Trip(
        kind=3 if ask else 2,
        google=google_way,
        better=better_way,
        gentlest=gentlest_way,
        held=held,
        baseline=baseline,
    )
