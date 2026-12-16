# Bot architecture

How a parent talks to the Telegram bot, what the bot answers, and which parts of the code produce that answer. This document is the reference for units U3–U6 of the [plan](../plans/2026-11-17-1612-feat-stroller-routes-lisbon-plan.md); where it differs from the plan, the "Changes to the plan" section says so, and this document wins.

Status: agreed with the author on 2026-12-16, before U3. Open points are listed at the end.

## 1. The bot in one paragraph

A parent is about to go somewhere with a stroller. She already uses Google Maps, so she finds the place there and shares it with the bot. The bot asks Google which way Google itself would walk her, checks that way for stairs and steep climbs on open data, looks for a better way, and answers in two or three lines: "Google's way is fine", "there is a better way, +6 min, here is the link", "there is a gentler way but it is 40 min longer, do you want it?", or "there is no way without stairs; the least bad one has 6 steps". Navigation always happens in Google Maps, through a link the bot has checked.

## 2. How a parent talks to the bot

### 2.1 What she can send

The bot needs two points: where from and where to. Every input below resolves to those two points; nothing has to be typed or copied by hand.

| # | She sends | Where it comes from | The bot gets | Asks "where from?" |
|---|---|---|---|---|
| I1 | A shared **route** from Google Maps (A → B) | Google Maps → Directions → Share → Telegram → bot | start and destination | No, unless A is "Your location" and the link carries no coordinates |
| I2 | A shared **place** from Google Maps | Google Maps → place → Share → Telegram → bot | destination | Yes |
| I3 | A Telegram **location** or venue | 📎 → Location: a dragged pin, or a place from Telegram's search | destination (or start, when the bot asked for it) | Yes, for a destination |
| I4 | **Text**: "LX Factory", "Estrela" | typed | up to 3 matches as buttons; she taps one | Yes |
| I5 | A **saved place** (later): "Home", "Kindergarten" | a button | the saved point | Yes |

I1 and I2 are the main ways in. They match the product decision that the bot is a companion to Google Maps: she searches where she always searches, and shares with two taps. I1 also covers requirement R2 ("check my Google route"): a shared route is checked like any other trip, because the bot always measures against Google's way anyway.

"Where from?" is one tap: a **📍 I'm here** reply button that sends her current location (`request_location`). Next to it: "another place" (then any of I2–I4 for the start). Saved places (I5) come after the pilot and are kept only in the bot's own database, never in the repository.

### 2.2 Conversation states

```mermaid
stateDiagram-v2
  [*] --> Idle
  Idle --> NeedStart: place (I2, I3, I4 chosen)
  Idle --> PickPlace: text with several matches (I4)
  PickPlace --> NeedStart: match tapped
  Idle --> Working: route A→B (I1)
  NeedStart --> Working: 📍 I'm here / another place
  Working --> Answered: answer sent
  Answered --> Working: "reroute from here" (new location, same destination)
  Answered --> Working: "yes, show the gentler way"
  Answered --> Idle: new place or route
  Answered --> Idle: 30 min passed (session forgotten)
```

A session holds only the start, the destination, the language and the last answer's options, in memory, for 30 minutes (KTD10). Nothing is tied to the Telegram account.

### 2.3 What the answer looks like

Every answer is relative to Google's own walking route. Five kinds, chosen in code (section 4.3):

1. **Google's way is fine.** "Google's way has no stairs; steepest climb 11%. I found nothing gentler." + Google link.
2. **A better way, sent directly.** "Google's way has a staircase on Travessa do Jordão. Stair-free way: +8 min, steepest climb 19%." + our link.
3. **A gentler way, as a question.** Google's way has no stairs and the gentler way more than doubles the walk: "Google's way is 7 min, climb up to 11%. There is a gentler way (7%), but it takes 65 min longer. Show it?" + Google link + [Show the gentler way].
4. **No way without stairs.** "I found no way without stairs. The least bad has one flight of 6 steps on Rua X." + that link, and a hint: tram, bus, taxi (R7).
5. **Cannot help right now.** Outside Lisbon (R11), or the router, Google or the terrain check is unavailable: said plainly; an unchecked route is never presented as checked.

Under kinds 2 and 3 the reply may add the gentlest way as a second option ("there is an even gentler way, +25 min"). Every answer with a link carries the **reroute from here** button (R8) and one line: "if you leave the route, Google will pick its own way; tap the button to get a new one".

Links open Google Maps. A link may show extra stops; the reply says they only keep Google on the gentle way.

## 3. Components

```mermaid
flowchart LR
  TG[Telegram] --> H[bot/handlers]
  H --> S[bot/session]
  H --> U[understand: parse links, geocode, LLM]
  U --> P[routing/planner]
  P --> GH[(GraphHopper<br/>OSM + DGT 2 m)]
  P --> G[verify/google_routes<br/>Routes API]
  P --> C[verify/checker<br/>stairs + slope]
  C --> T[(OSM stairs,<br/>DGT raster)]
  P --> L[links/build]
  L --> G
  P --> R[bot/replies]
  R --> LLM[Claude Haiku:<br/>wording only]
  R --> H
```

| Module | Job | Knows nothing about |
|---|---|---|
| `bot/handlers.py` | Telegram updates → state machine (2.2), buttons | routing, Google |
| `bot/session.py` | 30-minute in-memory sessions | Telegram ids beyond the in-memory key |
| `links/parse.py` | expands `maps.app.goo.gl` (redirects to Google domains only), reads start, destination, waypoints from route and place links | the network beyond Google redirects |
| `understand/geocode.py` | text → up to 3 points in the Lisbon box (Nominatim, then Photon) | |
| `understand/llm.py` | free text → request type, place text, language (only when code could not parse it) | coordinates, ids |
| `routing/graphhopper.py` | one call: route under a profile (`stroller_up5` … `stroller_up12`, stairs-allowed fallback) | Google |
| `routing/planner.py` | the pipeline in section 4; returns facts, never text | wording |
| `verify/google_routes.py` | computeRoutes walking, through given points; polyline in memory only | |
| `verify/checker.py` | stairs on a line (map matching, `stairs.py`) and the steepest 15 m stretch on DGT 2 m | Google |
| `links/build.py` | ≤3 waypoints per link; the URL format, in one function | |
| `bot/replies.py` | facts → text: templates, then Claude Haiku for language; numbers and names from facts only | routing |
| `routing/lifts.py` | later (section 6) | |

`src/stroller/config.py` (thresholds, lifts, keys) and `src/stroller/stairs.py` (which OSM ways are street stairs) exist since U2.

## 4. The pipeline for one trip

### 4.1 Steps

1. **Resolve** the input to start and destination (2.1). Either point outside the Lisbon box → answer kind 5, no routing.
2. **Google's way.** computeRoutes walking, start → destination. Check it: stairs (map matching against OSM street stairs), steepest 15 m stretch on DGT 2 m, time.
3. **Alternatives.** GraphHopper, stair-free, under each uphill limit from `config/thresholds.toml` (`5, 7, 9, 12`). Drop routes that stop short of the points (`snap_limit_m`). Measure each the same way as Google's.
4. **Pick** the answer kind (4.3).
5. **Hold.** For the chosen way, build a Google link with ≤3 waypoints where our way leaves Google's, ask computeRoutes through the same points, and check that line. It holds when it has no stairs and is at most `slope_tolerance` points steeper than ours. Up to 3 attempts, moving or adding points.
6. **Reply** (2.3).

### 4.2 Facts the planner returns

```text
Trip
  google:  Way(minutes, steepest_pct, stairs=[name, metres from start], link)
  answer:  kind 1..5
  better:  Way | None        # sent directly (kind 2) or offered (kind 3)
  gentlest: Way | None       # optional second option
  held:    yes | no | not needed
  problem: outside_lisbon | router_down | google_down | terrain_missing | None
```

`replies.py` turns this into text. The LLM never sees coordinates and never adds a number that is not in these facts; if it does, the template text is sent instead (U5).

### 4.3 Choosing the answer (decided 2026-12-03, `spike/compare_routes.py::pick_better`)

- Google's way **has stairs**: the answer is the quickest stair-free alternative, sent directly with its extra minutes, however long. No stair-free alternative → kind 4 with the least bad way (stairs-allowed profile, fewest steps).
- Google's way **has no stairs**: an alternative counts only if its steepest stretch is at least `gentler_by` (3) points lower and it is not the same way (`same_way_m`). None → kind 1. The quickest such alternative is the answer; if its extra time is more than `ask_when_extra_over_share` (1.0) × Google's time, it becomes a question (kind 3).
- A much gentler way than the answer (again ≥3 points) is added as the second option.

## 5. Links

- Format: `https://maps.google.com/?saddr=<lat,lon>&daddr=<wp1>+to:<wp2>+to:<lat,lon>&dirflg=w`. Since December 2026 the Google Maps iPhone app hangs on the documented `maps/dir/?api=1` links, from any source (spike-results, Finding 12). The format is undocumented, so it lives in one function in `links/build.py` and is covered by a test; if it breaks, only that function changes.
- At most 3 waypoints per link (`max_waypoints`).
- Every link the bot sends was checked through computeRoutes (step 4.1.5), except Google's own route in kind 1, which was checked in step 2.

## 6. Lifts come later

The author's priority (2026-12-08): most places a parent goes have no public lift, so v1 routes on foot only. `config/lifts.yaml` stays as it is; `routing/lifts.py` and the "walk + lift + walk" composite routes (KTD2, AE1) move to a separate unit after the bot works end to end. Until then a route that would need a lift gets an honest kind 4 answer, and Castelo-type trips are known gaps.

## 7. Privacy and data (KTD10, unchanged)

- Who gets what: GraphHopper (our own server) and Google get coordinates only; geocoders get the place text and the Lisbon box; Claude Haiku gets the message text and the facts with street names. Telegram ids and raw start coordinates go nowhere.
- Sessions live 30 minutes in memory. Coordinates and addresses are never logged; `httpx` and `httpcore` log at WARNING.
- Google route polylines are checked in memory and never stored or drawn (EEA terms).
- Saved places (I5), when they come, are the only stored personal points: kept in the bot's SQLite, deletable with one command, never in git.

## 8. Failures

| What fails | The parent sees |
|---|---|
| Link cannot be read | "I couldn't read this link. Share the place from Google Maps, or send a pin." |
| Text matches nothing in Lisbon | "I found nothing in Lisbon by that name." + how to share from Google Maps |
| Point outside Lisbon | "I only know Lisbon for now." |
| GraphHopper down | "I can't check routes right now." No link. |
| Routes API down or over the daily cap | "I can't check Google's way right now." No unchecked link. |
| No link holds the better way | open question below |

## 9. Changes to the plan

- **Inputs.** A shared Google route (I1) is a first-version input, not only a "check my route" request: F1 and F2 become one flow. Telegram locations and text stay as fallbacks; saved places are added after the pilot.
- **Lifts** move out of U3 into a later unit (section 6). U3 is the foot-only planner with honest refusal.
- **Links** use the `saddr`/`daddr` format (section 5), not `api=1`.
- **Order of work:** U3 planner (foot only) → U4 links and checks → U5 understanding and replies → U6 bot → lifts → U7 marks → U8 pilot.

## 10. Open questions

1. **What does a shared route look like?** Needed for I1: the author shares a route between two public places from Google Maps on her iPhone (not from home), and the expanded link becomes a test fixture. Unknown until then: whether a start of "Your location" comes with coordinates.
2. **No link holds the stair-free way** (Martim Moniz → Largo da Graça: Google leaves our way for other stairs whatever 3 waypoints we give). Options: split the trip into two links at the point where Google leaves our way (as on the author's first real trip); or answer kind 4 with a text description of the way. To decide in U4.
3. **Router and terrain disagree.** The strict `stroller_up5` profile sometimes returns long detours whose steepest stretch on DGT 2 m is 40%+. The router's elevation grid is coarser than the check's. To investigate in U3 before trusting the strictest profile.
4. **Field check of the three December trips** (Santos → Estrela, Cais do Sodré → Camões, Martim Moniz → Graça) is still to come; it may change thresholds, not this structure.
