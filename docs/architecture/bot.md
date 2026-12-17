# Bot architecture

How a parent talks to the Telegram bot, what the bot answers, and which parts of the code produce that answer. This document is the reference for units U3–U6 of the [plan](../plans/2026-11-17-1612-feat-stroller-routes-lisbon-plan.md); where it differs from the plan, the "Changes to the plan" section says so, and this document wins.

Status: agreed with the author on 2026-12-16, before U3. Same day: added sample conversations (2.4), how shared links are read (section 5), how the bot runs (section 9) and testing (section 11); after that, the real iPhone share link confirmed the link format (5.4, form 1). Open points are listed at the end.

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
  Idle --> NeedStart: route A→B whose start has no coordinates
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

Under kinds 2 and 3 the reply may add the gentlest way as a second option ("there is an even gentler way, +25 min"). Every answer with a link comes with the **📍 Reroute from here** keyboard button (R8, see 2.4 E) and one line: "if you leave the route, Google will pick its own way; tap the button to get a new one".

Links open Google Maps. A link may show extra stops; the reply says they only keep Google on the gentle way.

### 2.4 Sample conversations

The wording is illustrative: real text comes from `bot/replies.py`, in the parent's language (R3). Square brackets are buttons. Two kinds of Telegram buttons are used, and the difference matters:

- **Reply-keyboard buttons** (under the text field) are the only buttons that can send her location (`KeyboardButton(request_location=True)`, private chats only). So **📍 I'm here** and **📍 Reroute from here** are reply-keyboard buttons.
- **Inline buttons** (under a message) open links and answer questions: **Open in Google Maps** (a URL button), **Show the gentler way**, a geocoder match.

While a trip is being checked, the bot sends "Checking…" at once and later edits that message into the answer, so she never stares at silence. The 📍 Reroute from here keyboard is attached to the "Checking…" message itself, because Telegram lets an edited message carry only inline buttons; a reply keyboard stays on screen once sent.

**A. A shared route (I1), the main path: no questions asked**

```text
She:  [shared from Google Maps]
      Cais do Sodré to LX Factory
      https://maps.app.goo.gl/…
Bot:  Checking Google's walking route Cais do Sodré → LX Factory…
      (the same message, a few seconds later:)
      Google's way has a staircase on Calçada X.
      Stair-free way: 31 min (+4), steepest climb 6%.
      [Open in Google Maps]
      keyboard: [📍 Reroute from here]
```

**B. A shared place (I2): one question, one tap**

```text
She:  Jardim da Estrela
      https://maps.app.goo.gl/…
Bot:  Where are you starting from?
      keyboard: [📍 I'm here] [Another place]
She:  [taps 📍 I'm here; Telegram sends her location]
Bot:  Checking…  →  answer as in A
```

"Another place" answers: "Send the start the same way: share it from Google Maps, send a pin or type its name."

**C. Text (I4)**

```text
She:  estrela
Bot:  Which one?
      [Jardim da Estrela] [Basílica da Estrela] [Estrela (area)]
She:  [taps Jardim da Estrela]
Bot:  Where are you starting from?  →  as in B
```

One clear match skips the "Which one?" step.

**D. A long detour, offered as a question (kind 3)**

```text
Bot:  Google's way is 7 min, climb up to 11%, no stairs.
      There is a gentler way (7%), but it takes 65 min longer.
      [Open Google's way] [Show the gentler way]
She:  [taps Show the gentler way]
Bot:  Gentler way: 72 min, steepest climb 7%. [Open in Google Maps]
```

**E. She left the route**

```text
She:  [taps 📍 Reroute from here; Telegram sends her location]
Bot:  Checking from where you are now to Jardim da Estrela…  →  answer
```

The destination comes from the session (30 minutes). After that the button answers: "I no longer remember where you were going. Share the place again."

**F. A route that starts at "Your location"**

If the shared route carries no coordinates for its start (5.4, step 6; on the author's iPhone the start did come with coordinates), the bot asks only for the start, as in B: "Where are you starting from? [📍 I'm here]". She never has to share the destination twice.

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
| `links/parse.py` | finds the link in the message, expands `maps.app.goo.gl` (redirects to Google domains only), reads start, destination and stops from route and place links (section 5) | the network beyond Google redirects |
| `understand/geocode.py` | text → up to 3 points in the Lisbon box (Nominatim, then Photon) | |
| `understand/llm.py` | free text → request type, place text, language (only when code could not parse it) | coordinates, ids |
| `routing/graphhopper.py` | one call: route under a profile (`stroller_up5` … `stroller_up12`, stairs-allowed fallback) | Google |
| `routing/planner.py` | the pipeline in section 4; returns facts, never text | wording |
| `verify/google_routes.py` | computeRoutes walking, through given points; polyline in memory only | |
| `verify/checker.py` | stairs on a line (map matching, `stairs.py`) and the steepest 15 m stretch on DGT 2 m | Google |
| `links/build.py` | ≤3 waypoints per link; the URL format, in one function | |
| `bot/replies.py` | facts → text: templates, then Claude Haiku for language; numbers and names from facts only | routing |
| `routing/lifts.py` | later (section 7) | |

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

## 5. Reading what she shares (`links/parse.py`)

Everything here is code, before any LLM call (KTD6). Google's link format is undocumented and can change (technical research, "Shared maps.app.goo.gl links still work"), so the parser is strict about where it goes on the network, lenient about what it reads, and falls back to geocoding names when coordinates are missing.

### 5.1 Finding the link in the message

The share sheet sends an ordinary text message: usually a title line ("Cais do Sodré to LX Factory") and a URL. The parser reads URLs from the message's `url` and `text_link` entities (and the caption's, for a forwarded message), not by a regex over the text, takes the first one that is a Google Maps link (5.2), and ignores the rest of the text. A message with a link that is not Google Maps gets the "couldn't read this link" answer (section 10). Plain coordinates in the text ("38.7139, -9.1394") are read as a point too.

### 5.2 Accepted links

| Form | Example | Read by |
|---|---|---|
| Short link from the app | `https://maps.app.goo.gl/<id>` | expand (5.3), then the rows below |
| Old short link | `https://goo.gl/maps/<id>` | expand; may be dead since the goo.gl shutdown |
| Route, iPhone share (seen 2026-12-16) | `https://maps.google.com/maps?saddr=…&daddr=…&geocode=…;…&dirflg=w` | 5.4, form 1 |
| Route, `/dir/` form | `https://www.google.<tld>/maps/dir/<A>/<B>/@…/data=…` | 5.4, form 2 |
| Place | `https://www.google.<tld>/maps/place/<name>/@…/data=…!3d<lat>!4d<lng>…` | 5.5 |
| Search or query | `…/maps/search/<text>/…`, `…/maps?q=<lat,lng or text>` | 5.5 |
| Directions by parameters | `…/maps/dir/?api=1&origin=…&destination=…&waypoints=…`, and the bot's own `saddr`/`daddr` links forwarded back | read the parameters (as form 1); counts as a route (I1) |

Google Maps hosts: `google.<tld>`, `www.google.<tld>` and `maps.google.<tld>`, where `<tld>` is `com`, a two-letter country code, or `com.<cc>` / `co.<cc>`. Anything else is not a Google Maps link.

### 5.3 Expanding a short link

1. `GET` with redirects off; read the `Location` header; repeat, at most 5 hops. Every hop must stay on `maps.app.goo.gl`, `goo.gl`, a Google Maps host or `consent.google.<tld>`; otherwise stop and answer "couldn't read this link". This keeps the bot from being used to fetch arbitrary URLs.
2. Stop at the first `Location` that is a Google Maps URL (path `/maps` or under it). The Google Maps page itself is never fetched: it is a browser page, and from the EU it bounces to the cookie-consent page. The author's real link did exactly that in a browser in Portugal (5.4, form 1).
3. If a hop does land on `consent.google.<tld>`, the target is in its `continue` parameter.
4. 3 s timeout per hop, no cookies, the body is never read.
5. Drop tracking parameters (`g_st`, `entry`, `lucs`, `g_ep`, `skid`, `utm_*`). The expanded URL contains her coordinates: it is never logged and lives only in the session (section 8).

### 5.4 Route links

Google Maps produces two shapes of route link. The parser reads both and decides by the URL, not by the device.

**Form 1: what the iPhone app shares (confirmed 2026-12-16).** The author shared a walking route from Google Maps on her iPhone. `https://maps.app.goo.gl/<id>?g_st=ic` expanded, after the consent bounce (5.3, step 3), to the old query form, not to `/maps/dir/`. With the start replaced by a public point (Cais do Sodré), it looks like this:

```text
https://maps.google.com/maps
  ?saddr=38.7060,-9.1446
  &daddr=Augusto+Lisboa+-+Belém,+Calçada+da+Ajuda,+Lisbon,+Portugal
  &geocode=FVCbTgId6HZ0_w==;Fd98TgId_qBz_ylHzZNUqMseDTEgaKOuir0sGQ==
  &ftid=0xd1ecba85493cd47:0x192cbd8aaea36820
  &dirflg=w
  &g_st=ic   (plus lucs, g_ep, skid: tracking, dropped)
```

1. **`geocode`** holds one token per point, separated by `;`, in the order start, destination. Each token is URL-safe base64 of a small protobuf: field 2 is latitude × 10⁶ and field 3 is longitude × 10⁶, both signed 32-bit (`fixed32`); fields 5 and 6, when present, are the place id, the same as `ftid`. In the example the destination token decodes to 38.698207, −9.199362. **These are the coordinates to use**: `daddr` is only the place's address as text.
2. **`saddr` / `daddr`** are read when `geocode` is missing or has fewer tokens than points: a `lat,lng` value is a point, text is geocoded in the Lisbon box (KTD8). Intermediate stops appear as `daddr=<B>+to:<C>` (step 7 below).
3. **`dirflg`**: `w` walking, `d` car, `r` transit, `b` bicycle.

In the author's share the start came as bare coordinates in `saddr`. That is either "Your location" (her real position) or a dropped pin: which one is still open (section 13, question 1). Either way the bot gets both points and asks nothing, which is the I1 promise. Because the start may be a real position, a fixture never keeps it (section 11).

**Form 2: `/maps/dir/` with `data=`** (desktop browser, Android and older iPhone versions, from the technical research; no real sample yet):

```text
https://www.google.com/maps/dir/Cais+do+Sodré/LX+Factory/@38.705,-9.162,15z/
  data=!3m1!4b1!4m14!4m13!1m5!1m1!1s0x…:0x…!2m2!1d-9.1446!2d38.7060
                         !1m5!1m1!1s0x…:0x…!2m2!1d-9.1785!2d38.7034!3e2
```

4. **Stops.** The path segments between `/dir/` and `@` (or `data=`) are the stops in order, URL-decoded. A segment that is itself `lat,lng` is that point.
5. **Coordinates.** `data=` is a list of `!<field><type><value>` tokens, where type `m` opens a nested message whose value is the number of tokens inside it. The parser builds this tree instead of matching a regex, then takes the directions block (field 4 inside field 4); each field-1 child is one stop, in path order, with `!1d<lng>!2d<lat>` inside its field 2. **Longitude comes first.** If the tree does not have this shape, the fallback reads `!1d…!2d…` pairs in order and uses them only if their number equals the number of stops. The `@lat,lng,zoom` part is the map view, never a point. Travel mode is `!3e<n>` (0 car, 1 bicycle, 2 walking, 3 transit).

**For both forms:**

6. **A stop without coordinates:** if its name is empty or "Your location" in any language ("My Location", "Minha localização", "Моё местоположение", …), the start is unknown and the bot asks for it (2.4 F). Otherwise its name is geocoded in the Lisbon box; several matches go through the "Which one?" step (2.4 C).
7. **Intermediate stops** (more than two points): v1 checks start → destination and says that stops were left out (open question 5).
8. **Travel mode** changes nothing: the bot always checks walking, and says "I checked the walking route" when the shared mode was not walking.
9. **Sanity checks:** every point in the Lisbon box, otherwise kind 5; start and destination closer than 30 m: "Start and destination are the same place".

### 5.5 Place and other links

- **Place:** the pin is the last `!3d<lat>!4d<lng>` pair in `data=`; again not the `@` view. No pin: geocode the name from the path.
- **`?q=`:** coordinates give a point; text is geocoded.
- **`/search/<text>`:** geocoded.
- **`api=1`, `saddr`/`daddr`:** points read from the parameters; names are geocoded.

### 5.6 What `parse` returns

```text
Parsed
  kind:   route | place | unreadable
  start:  Point(lat, lon, name) | Unknown | None   # None for a place
  dest:   Point(lat, lon, name) | NeedsGeocoding(name)
  stops_dropped: int
  shared_mode: walk | car | bike | transit | unknown
  form:   iphone_query | dir_data | api1 | place
```

The handler turns `Unknown` start into the "Where are you starting from?" step, and `NeedsGeocoding` into a geocoder call.

## 6. Links the bot sends

- Format: `https://maps.google.com/?saddr=<lat,lon>&daddr=<wp1>+to:<wp2>+to:<lat,lon>&dirflg=w`. Since December 2026 the Google Maps iPhone app hangs on the documented `maps/dir/?api=1` links, from any source (spike-results, Finding 12). The format is undocumented, so it lives in one function in `links/build.py` and is covered by a test; if it breaks, only that function changes.
- At most 3 waypoints per link (`max_waypoints`).
- Every link the bot sends was checked through computeRoutes (step 4.1.5), except Google's own route in kind 1, which was checked in step 2.

## 7. Lifts come later

The author's priority (2026-12-08): most places a parent goes have no public lift, so v1 routes on foot only. `config/lifts.yaml` stays as it is; `routing/lifts.py` and the "walk + lift + walk" composite routes (KTD2, AE1) move to a separate unit after the bot works end to end. Until then a route that would need a lift gets an honest kind 4 answer, and Castelo-type trips are known gaps.

## 8. Privacy and data (KTD10, unchanged)

- Who gets what: GraphHopper (our own server) and Google get coordinates only; geocoders get the place text and the Lisbon box; Claude Haiku gets the message text and the facts with street names. Telegram ids and raw start coordinates go nowhere.
- Sessions live 30 minutes in memory. Coordinates and addresses are never logged; `httpx` and `httpcore` log at WARNING.
- Google route polylines are checked in memory and never stored or drawn (EEA terms).
- Saved places (I5), when they come, are the only stored personal points: kept in the bot's SQLite, deletable with one command, never in git.

## 9. Running the bot

- **One process, long polling.** `python-telegram-bot` (KTD7), async. Long polling needs no public domain or TLS certificate on the pilot server; a webhook is only worth it if the bot outgrows one process.
- **Docker Compose on one small server** (about €5 a month, KTD1): a `bot` container and a `graphhopper` container. GraphHopper listens only inside the Compose network. The OSM extract, the DGT raster and the built graph live on a volume, so a restart does not rebuild the graph. Both containers restart on failure.
- **Secrets** in an `.env` file on the server, never in git: Telegram token, Google key (restricted to the Routes API and to the server's IP), Anthropic key (with a monthly spend limit).
- **One trip, in time.** The four GraphHopper profiles run in parallel (`asyncio.gather`); the terrain check reads the raster in a worker thread so the bot keeps answering others. Timeouts: GraphHopper 5 s, Google 5 s, Claude Haiku 5 s. A Haiku timeout sends the template text instead (U5); a GraphHopper or Google timeout is kind 5.
- **Google requests per trip:** 1 for Google's own way, plus up to 3 for holding the chosen link (4.1, step 5), so at most 4. The Essentials free tier of 10,000 requests a month then covers at least 2,500 trips a month, about 80 a day; enough for the pilot (plan assumption: a few hundred requests a day at most). A daily cap is set both in Google Cloud and in a counter in the bot; when it is reached, the answer is kind 5.
- **Nominatim:** at most 1 request per second, cached, with the bot's own `User-Agent`, as its usage policy requires.
- **Abuse guard:** at most 20 trips an hour per chat, counted in memory and forgotten with the session.
- **Logs:** event name, answer kind, timings and which service failed. No coordinates, URLs, message text or Telegram ids (section 8).

## 10. Failures

| What fails | The parent sees |
|---|---|
| Link cannot be read | "I couldn't read this link. Share the place from Google Maps, or send a pin." |
| Short link leaves Google's domains, or more than 5 redirects | the same answer; nothing else is fetched |
| Shared route has no coordinates for its start | not an error: "Where are you starting from?" (2.4 F) |
| "Reroute from here" after the session is gone | "I no longer remember where you were going. Share the place again." |
| Too many trips from one chat in an hour | "Too many requests; try again in a few minutes." |
| Text matches nothing in Lisbon | "I found nothing in Lisbon by that name." + how to share from Google Maps |
| Point outside Lisbon | "I only know Lisbon for now." |
| GraphHopper down | "I can't check routes right now." No link. |
| Routes API down or over the daily cap | "I can't check Google's way right now." No unchecked link. |
| No link holds the better way | open question below |

## 11. Testing

| Part | How it is tested |
|---|---|
| `links/parse.py` | Real expanded links from the author's phone as fixtures in `tests/fixtures/links/`, each with the expected points. Only public places: a start that may be her position is replaced by a public point and its `geocode` token re-encoded (the first fixture is the example in 5.4, form 1). Tokens are also round-tripped: encode → decode gives the same coordinates. The short-link expander runs against a fake transport (`httpx.MockTransport`): allowed and forbidden hops, the consent page, too many hops, timeout. |
| `routing/planner.py` | GraphHopper and Google replaced by recorded responses; the three December trips and the spike trips as regression cases for the answer kind. |
| `verify/checker.py` | The stairs and slope cases from U1 (`tests/test_stairs.py` already covers stair tags). |
| `bot/replies.py` | One snapshot per answer kind and language; a check that every number in the text is in the facts. |
| `bot/handlers.py` | The state machine of 2.2 driven with constructed Telegram updates, no network. |
| End to end | The author shares real routes from her iPhone to the pilot bot and walks some of them (U8). |

## 12. Changes to the plan

- **Inputs.** A shared Google route (I1) is a first-version input, not only a "check my route" request: F1 and F2 become one flow. Telegram locations and text stay as fallbacks; saved places are added after the pilot.
- **Lifts** move out of U3 into a later unit (section 7). U3 is the foot-only planner with honest refusal.
- **Links** use the `saddr`/`daddr` format (section 6), not `api=1`.
- **Order of work:** U3 planner (foot only) → U4 links and checks → U5 understanding and replies → U6 bot → lifts → U7 marks → U8 pilot.

## 13. Open questions

1. **What does a shared route look like? Mostly answered 2026-12-16.** The author's iPhone share expands to form 1 of 5.4 (`saddr`/`daddr`/`geocode`), with coordinates for both points. Still open: was the start "Your location" or a pin (if "Your location" always comes as coordinates, case 2.4 F never happens on iPhone); what text the share sheet puts around the link (5.1); and whether a route with an intermediate stop puts one `geocode` token per stop. One more share answers the last point: a route with a stop between two public places.
2. **No link holds the stair-free way** (Martim Moniz → Largo da Graça: Google leaves our way for other stairs whatever 3 waypoints we give). Options: split the trip into two links at the point where Google leaves our way (as on the author's first real trip); or answer kind 4 with a text description of the way. To decide in U4.
3. **Router and terrain disagree.** The strict `stroller_up5` profile sometimes returns long detours whose steepest stretch on DGT 2 m is 40%+. The router's elevation grid is coarser than the check's. To investigate in U3 before trusting the strictest profile.
4. **Field check of the three December trips** (Santos → Estrela, Cais do Sodré → Camões, Martim Moniz → Graça) is still to come; it may change thresholds, not this structure.
5. **Intermediate stops.** A shared route with stops (A → café → B): v1 checks A → B and says the stops were left out (5.4, step 6). Checking each leg separately costs up to 4 Google requests per leg; worth it only if parents actually share such routes.
