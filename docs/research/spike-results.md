# Risk check (U1): results so far

Status: **in progress**. The automated part is done. The part that needs real trips, the DGT terrain model and a Google key is still open (see "Still to do").

Setup: GraphHopper 11.1 running locally on the OSM extract of Lisbon (Geofabrik, downloaded 2026-11-24), with a `foot` profile as the ordinary-walk baseline and a `stroller` profile that forbids stairs and caps slopes (`config/stroller-model.json`, thresholds in `config/thresholds.toml`). Elevation: CGIAR/SRTM (about 90 m) until 2026-11-24, DGT LiDAR from 2026-11-25 (see Finding 6).

## Finding 1: stairs data is rich

The Lisbon bounding box holds **4,159 OSM staircases**. Many carry a name, `step_count`, `incline` and `handrail`, partly imported from the city's open data. Street-level stairs data is good enough to route around.

## Finding 2: detecting stairs by geometry alone does not work; snapping to the street graph does

To check a route that Google draws (requirements R2 and R10), we need to know which staircases that line actually uses. Calibrated on 150 random walking routes in central Lisbon (Baixa, Chiado, Alfama, Bairro Alto, Graça), with GraphHopper's own record of the stairs each route uses as ground truth, and with each line also shifted 5 m sideways to mimic Google's geometry not lining up with OSM:

| Method | Precision | Recall |
|---|---|---|
| Staircase within a buffer of the line (the plan's original rule) | 0.25–0.40 | 0.94–0.95 |
| + bearing check, end-to-end span, stricter buffer | 0.52–0.62 | 0.81–0.91 |
| **Snap the line onto the OSM walking graph (GraphHopper map matching), read the stairs off the matched path** | **0.94–0.95** | **0.96–0.97** |

Why the geometric rule fails:
- Most false hits were stairs **inside metro stations, buildings and escalators** (`indoor`, `level`, `conveying` tags) right under or beside a street. These are now excluded in both methods.
- The rest were short street stairs running alongside a sidewalk, a few metres from the street the route really takes. Geometry alone cannot tell them apart.

**Recommendation:** the route check (plan unit U4) should use map matching rather than a buffer rule. The script now does this (`stairs_by_matching` in `spike/spike_routes.py`). Caveat: the ground truth comes from the same graph the matcher snaps to, so real Google lines may score somewhat lower. The Google part of this check will measure that.

## Finding 3: coarse elevation hides Lisbon's hills

Example trip Praça da Figueira → Castelo de São Jorge entrance:

| | Distance | Time | Steepest (smoothed over 15 m) | Stairs |
|---|---|---|---|---|
| Ordinary walk | 1,181 m | 14 min | +107% / −106% | 1 staircase |
| Stroller profile | 1,145 m | 15 min | +46% / −26% | none |

The stroller route avoids stairs, but it is only one minute longer and still climbs to the castle on foot. In reality the castle hill is the textbook case for the two city lifts. With a 90 m elevation grid the per-edge slopes stay under the 8% cap, so the router does not see the climb, while the point-to-point grades swing wildly (+107% is noise).

GraphHopper 11.1 only reads elevation grids of about 30 m or coarser (SRTM/HGT, CGIAR, GMTED, Skadi). It cannot read DGT's 2 m LiDAR model directly. Options:
1. Resample the DGT bare-earth model (no buildings) to a 1-arc-second HGT grid (about 30 m) for GraphHopper, and check the finished route against the full 2 m raster in application code, rejecting or penalising it there.
2. Write a custom GraphHopper elevation provider in Java that reads the 2 m raster.

Option 1 fits the current Python stack and is the suggested next step. Lifts are not in the router yet (they belong to a later unit), so the castle trip cannot show the lift route either way.

## Finding 4: a route that stops short must be reported as "no route"

GraphHopper snaps the destination to the nearest street the profile may use. When the real destination is only reachable by stairs or a steep climb, it silently snaps elsewhere: the "stroller route" to the castle entrance ended **166 m short**, on a different street. Shown to a parent, that would be a route that never arrives, which breaks the honesty principle (R7). The script now treats a start or end more than 40 m off as the honest "no route" answer. The real planner (U3) needs the same rule.

## Finding 5: first Google checks (key working, 2026-11-24)

| Trip | Stroller route | Google with our waypoints |
|---|---|---|
| Praça da Figueira → Castelo | does not reach the castle without lifts (end 166 m off) | not meaningful: with 0–3 waypoints Google kept using 1–6 staircases |
| Rossio → Praça Luís de Camões | none within the 8% cap on the 90 m terrain | not run |
| Praça do Comércio → Sé | 656 m, 9 min (+2 min), no stairs | holds with 0 waypoints: Google's own route has no stairs either |

Also learned:
- Waypoints placed far from the trip ends make Google wander: on the castle trip, adding waypoints *added* staircases. The script now adds waypoints one by one where Google strays furthest from our route, re-checking each time.
- The Google check currently covers stairs only. Slopes on Google's line need the DGT raster.
- Chiado (Rua do Carmo) comes out "too steep" on the coarse terrain although parents push strollers up it. Thresholds can only be tuned on real trips with real terrain.

None of these trips is a real test yet: they are examples picked without local knowledge. The go/no-go needs the author's own trips.

## Finding 6: with DGT terrain the router sees the hills (2026-11-25)

The author downloaded 106 DGT MDT 2 m tiles (1 × 1 km each, July 2024 survey) covering Lisbon from Belém to Olivais. `scripts/prepare_elevation.py` resamples them into the one-arc-second HGT tile GraphHopper reads (SRTM fills the strip west of the DGT tiles), and keeps the full 2 m model for slope checks in our own code. Two gotchas: GraphHopper's HGT provider only reads `<cache_dir>/N38W010.hgt.zip`, and when the file is missing it silently treats the whole city as flat.

Steepest climb and descent below are measured on the 2 m model over a 15 m window. Google's route counts as holding ours when it uses no street stairs and is at most 2 points steeper than our route.

| Trip | Ordinary walk | Stroller route | Google with our waypoints |
|---|---|---|---|
| Praça da Figueira → Castelo | 1,143 m, 14 min, +100%, 1 staircase | **none** (true without the city lifts) | — |
| Rossio → Praça Luís de Camões | 647 m, 8 min, +37%, 3 staircases | 3,353 m, **44 min** (+36), +10% | holds with 2 waypoints (no stairs, +10%) |
| Praça do Comércio → Sé | 556 m, 7 min, +101%, 1 staircase | 627 m, 8 min (+2), +11% | holds with 2 waypoints; without them Google has no stairs but a **+20%** stretch |

What this says:
- **The terrain model matters.** On SRTM the castle hill looked climbable and Chiado unreachable; on DGT the castle is honestly unreachable without lifts, and Chiado is reachable by a long detour.
- **The Google link mechanism works on these trips.** Two waypoints were enough to keep Google on the stair-free, gentler route in both cases where one exists.
- **Slope checks catch what stair checks miss.** Google's own route to the Sé has no stairs but a +20% climb; with stairs-only checking it would have been passed as fine.
- **The thresholds are not settled.** An 8% cap turns Rossio → Chiado into a 44-minute detour. Whether parents would rather push up Rua do Carmo, and how steep a short ramp is acceptable (our routes still show +10–11% over 15 m), can only come from real trips.

## Finding 7: first real trips (2026-11-26)

Three trips from the author. End points come from her Google Maps links (the first trip's playground was wrongly guessed at first); her notes on stairs and her actual stroller way are still to come.

| Trip | Ordinary walk | Stroller route | Google link |
|---|---|---|---|
| MACAM → Sud Kids (riverside, Av. Brasília 311) | 1,040 m over two footbridge staircases (`w98491671`, `w98491675`), as the author said | 1,578 m over the MAAT footbridge, no stairs in OSM, +3% / −4% | holds with 1 waypoint |
| Biblioteca de Alcântara → Piscina do Alvito | 757 m, +13% | 10,403 m, 137 min, through Monsanto | cannot be verified: the detour leaves the downloaded 2 m tiles |
| Let's Pastrami → Escola de Pedro Nunes | 1,465 m, +27% | 2,387 m, +14% on the 2 m model | "holds", but Google takes another way at the same +14% |

What the real trips exposed in the check itself:
- **Map matching our own route reported stairs it never used.** The stroller route Let's Pastrami → Pedro Nunes was reported with two short staircases (`w1566675914`, 3 steps; `w1566675916`, 2 steps); GraphHopper's route details show no steps. Our own routes now take their stairs from GraphHopper's `road_class` / `osm_way_id` details; matching stays for Google's lines only.
- **A link was called "holds" when our slope was unknown.** On the Alvito trip our route left the 2 m tiles, so the slope comparison was skipped and Google's direct +18% climb passed. A link now holds only when both slopes are known; otherwise the verdict is "cannot be verified".
- **The 8% limit and the 2 m measurement do not agree.** GraphHopper applies the limit to edge averages on a ~30 m grid, while the 2 m check takes the steepest 15 m stretch. Routes within the router's limit show +10% to +14% on the 2 m model, so the "above the uphill limit" flag fires on almost every hill trip. Which number matches what a parent feels needs her account of these streets.
- **The steepest stretch can sit at the destination itself.** The −26% on the MACAM trip is the first 15 m, from the museum point (inside the grounds) to the street.
- **Bridges look like cliffs on the 2 m terrain model.** It is bare earth, so a route over the MAAT footbridge showed +31% / −39%: the ground under the deck. Stretches on bridges, raised plazas and tunnels (OSM `bridge`, `tunnel` or a non-zero `layer`, within 8 m of the line) are now bridged with a straight line between the ground on either side (`data/lisbon-offground.geojson`). The stroller route then reads +3% / −4%.
- **Confirmed by the author:** the MAAT footbridge has a ramp and is fine with a stroller, so the stroller route MACAM → Sud Kids matches how she walks it. This is the first trip where the router's answer is confirmed on the ground.
- **The downloaded 2 m tiles stop short of Monsanto and western Belém.** Trips there need more DGT tiles.

## Finding 8: compare with Google's suggestion instead of a fixed limit (2026-11-27)

The author reframed the question: the assistant should say how Google advises, whether that is the only comfortable way, and whether a better one exists. A fixed 8% limit answered a different question and produced useless detours (10 km through Monsanto instead of 800 m to the Alvito pool).

`spike/compare_routes.py` takes Google's suggested route and stair-free alternatives under uphill limits of 5, 7, 9 and 12% (one GraphHopper profile each, `config/stroller-up*.json`), and answers with one of: Google's route is already the most comfortable; a better way exists and what it costs; no stair-free way.

| Trip | Google suggests | Answer |
|---|---|---|
| Praça da Figueira → Castelo | 1,357 m, 1 staircase | no stair-free way (lifts not in the router yet) |
| Rossio → Camões | 642 m, 4 staircases, +50% | stair-free way 1,352 m, +15%, about +10 min; the link holds with 1 waypoint |
| Comércio → Sé | 512 m, no stairs, +20% | Google's route is already the most comfortable found |
| MACAM → Sud Kids | 1,034 m, 2 footbridge staircases | stair-free way over the MAAT bridge (ramp confirmed), +3%, about +7 min; the link holds with 1 waypoint |
| Biblioteca de Alcântara → Piscina do Alvito | 659 m, no stairs, +29% in the last ~40 m on Estrada do Alvito | gentler way along Rua Professor Vieira Natividade, 813 m, +12%, about +4 min; Google cannot be made to follow it with 3 waypoints |
| Let's Pastrami → Escola de Pedro Nunes | 1,382 m, no stairs, +14% on Calçada da Estrela | Google's route is already the most comfortable found |

Google's walking time is estimated at GraphHopper's foot pace; "gentler" means the steepest 15 m stretch is at least 3 points lower, within +10 min or +50% of Google's time (this time cap was later dropped, Finding 11).

Also found: a slope limit sent with the request (`custom_model`) does not change where GraphHopper snaps the end point. The route then detours to reach a steep last edge that a profile with the same limit avoids (Comércio → Sé: 4.3 km instead of 0.6 km). Each limit therefore has its own profile.

Confirmed by the author: the last stretch to the Alvito pool along Estrada do Alvito is very steep, so the +29% on the 2 m model is real, not an artefact. Open: whether the pool can be entered from the Rua Professor Vieira Natividade side, where the gentler way ends; if so, a link ending there may hold.

## Finding 9: the entrance matters as much as the way (2026-11-27)

The Alvito pool has entrances on both sides (author). To the entrance on the Estrada do Alvito side, Google's way ends with the very steep stretch (+29%, confirmed). To the entrance on the Rua Professor Vieira Natividade side, Google's own way is the gentle one: 762 m, no stairs, and it runs within 10 m of our best alternative the whole way. So the useful answer is "go to the side entrance; Google's route there is fine", and no waypoints are needed.

This also exposed noise in the check: on the same street, the 2 m model gave Google's line +18% and ours +13%, because the two lines sit a few metres apart (walls, kerbs, embankments). A Google line within 15 m of ours everywhere now counts as the same way (`SAME_WAY_M`): only stairs are compared, and it is not offered as an "alternative" to itself.

## Finding 10: the links keep their waypoints on the phone (2026-12-03)

The author sent two pinned links to herself in Telegram and opened them in the Google Maps app on her phone. Both kept the waypoint and drew the route through it, shown as two legs:

- MACAM → Sud Kids, 1 waypoint (by the MAAT bridge): 22 min in the app. Our estimate was 1,562 m, 19 min; the app walks at a slower pace than GraphHopper's foot profile.
- Rossio → Praça Luís de Camões, 1 waypoint: 17 min in total, 37 m of climb shown by the app. Routes API gave 1,143 m and no stairs for the same link.

So the delivery method works as planned: a Google Maps URL with waypoints, opened from Telegram, is honoured by the app. The app shows each waypoint as a stop, so the reply should say that the middle point is only there to keep Google on the gentle way.

## Finding 11: no time cap; long detours become a question (2026-12-03)

The author's rule: always offer the best way available over Google's, the one that is gentler and only minimally longer. `pick_better` in `spike/compare_routes.py` now drops the extra-time budget (10 min or half of Google's time) and picks the quickest alternative that is better than Google's route; `GENTLER_BY` stays only as a margin for 2 m terrain noise. If a much gentler way exists at a higher cost, it is printed as "gentlest".

Rerunning all trips changed one answer. Praça do Comércio → Sé: Google's way takes 6 min with one +20% stretch and no stairs; the only noticeably gentler way (+9%) goes round the hill and takes 57 min. Under the old budget it was not offered. The author's answer: the assistant is a bot, so it should ask, "there is a gentler way, but it is 50 minutes longer; do you want it?". So when Google's route has no stairs and the gentler way more than doubles the walk (`ASK_WHEN_EXTRA_OVER_SHARE`, a first guess), the bot gives Google's route and asks. When Google's route has stairs, the stair-free way is sent directly. Rossio → Praça Luís de Camões now also shows the gentlest way as a question: +7% instead of +15%, at +47 min.

## Finding 12: the app stopped opening `api=1` links; the old `saddr`/`daddr` format works (2026-12-09)

A week after Finding 10, the Google Maps app on the author's iPhone stopped opening direction links. Every `https://www.google.com/maps/dir/?api=1&...` link hung on "Loading..." in the app: with or without waypoints, with coordinates or with place names, opened from Claude or from Telegram. The path form (`/maps/dir/A/B/.../data=!4m2!4m1!3e2`) opened as a search for its first point and hung too. A `comgooglemapsurl://` link could not be tapped at all. The same links open fine on a computer, and a route built by hand in the app loads, so the app itself works; it is the hand-over of a directions URL that fails.

The old format works on the phone, from both Claude and Telegram, including waypoints:

`https://maps.google.com/?saddr=<lat>,<lon>&daddr=<wp1>+to:<wp2>+to:<lat>,<lon>&dirflg=w`

The Santos → Basílica da Estrela link with three waypoints opened as a walk with all the stops. An Apple Maps link (`maps.apple.com/?saddr=..&daddr=..&dirflg=w`) also opened.

So the bot sends the `saddr`/`daddr` form; `spike/spike_routes.py::google_link` now builds it. The `saddr`/`daddr` form is undocumented by Google and could stop working too, so the link format should stay in one place and be easy to swap. The Routes API check of whether a link holds our way is unaffected: it uses the same points.

## Decision: go (2026-12-03)

The author decided to go on to U2. What the risk check showed:

- **The router finds stair-free ways that match the author's experience.** MACAM → Sud Kids goes over the MAAT bridge ramp (confirmed by her); the Alvito pool's road-side approach is indeed very steep, and the side entrance is the gentle one (Findings 7–9).
- **Google Maps links hold the stair-free way** with 1–2 waypoints where it can be held, and the Google Maps app keeps the waypoints when the link is tapped from Telegram (Findings 6, 10). Where 3 waypoints do not hold it, the check says so (Comércio → Sé gentle way, Alvito road-side entrance).
- **Stairs on Google's line are found by map matching**, not by proximity (Finding 2); our own routes take stairs from the route details (Finding 7).
- **The answer is relative to Google's route** (Finding 8), with no cap on extra time and a question before long detours (Finding 11).

Carried into later units, not blocking: lifts and funiculars (U3, needed for Castelo), DGT tiles for Monsanto and western Belém (U2), the "ask before a detour that more than doubles the walk" point (U5/U6, tune with parents), and the author's own notes for the Let's Pastrami → Escola de Pedro Nunes trip. U4's approach still describes the proximity rule for stairs; it should use map matching (Finding 2).

## Measurement log

Raw observations from the session runs, kept so that later documents can cite them.

- Praça da Figueira → Castelo, coarse SRTM terrain, first waypoint method (points farthest from the ordinary walk): Google with 0 waypoints 1,357 m and 1 staircase; with 3 waypoints 1,710 m and 7 staircases; the first waypoint was about 35 m from the start.
- Same trip, proximity rule: the stroller route was flagged as using staircase `w731800499`, an 8 m metro entrance (`highway=steps`, `level=0;-1`) on the square; GraphHopper's route details showed no steps on that route. Map matching instead reported the single staircase the ordinary walk really used, `w244600206`.
- Calibration run (150 routes): of the staircases routes really used, none carried `indoor`, `level` or `conveying`; most false hits of the geometric rule did.
- DGT terrain in GraphHopper, ordinary walk Praça da Figueira → Castelo: elevation along the route rises from 10 m to 95 m.
- DGT terrain, Google route checks: Rossio → Praça Luís de Camões, Google with 0 waypoints 642 m, 4 staircases, steepest +50%; with 2 waypoints 3,235 m, no stairs, +10%. Praça do Comércio → Sé, Google with 0 waypoints 512 m, no stairs, +20%; with 2 waypoints 582 m, no stairs, +12%.
- Before `foot.json`'s encoded values were all listed, GraphHopper refused to start: "Encoded values missing: hike_rating, country, foot_road_access, mtb_rating".

## Still to do

- [x] 3 real trips from the author in `spike/routes.yaml` (points only).
- [ ] Her notes for them: where the stairs actually are and which way she walks with a stroller.
- [ ] DGT tiles for Monsanto and western Belém.
- [x] DGT MDT 2 m tiles downloaded and wired in (GraphHopper grid + 2 m slope check).
- [x] Decide what counts as "gentler" and how much extra time is acceptable (Finding 11: no cap, long detours offered as a question).
- [x] Google Maps Platform key set up; the check runs (computeRoutes + map matching).
- [x] For each real trip, check whether the link with ≤3 waypoints keeps Google on our route (Finding 8).
- [x] The author taps each link inside Telegram and records whether the Google Maps app keeps the waypoints and draws the same route (Finding 10).
- [x] Go / no-go decision: go (2026-12-03).

## How to reproduce

See `spike/README.md`.
