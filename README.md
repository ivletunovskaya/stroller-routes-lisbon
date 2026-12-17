# Stroller Routes Lisbon

A helper for parents with strollers in Lisbon. It tells you how to get somewhere without stairs or exhausting climbs, or honestly says that no such route exists.

## Why

Google Maps picks the shortest walking route, and in Lisbon that route often goes up staircase streets and steep slopes, even when there is a detour nearby: take a public lift up and walk downhill, or take a flat street that is a little longer. Parents find out mid-walk, and after a few of those walks they start skipping a coffee, a visit to friends, or a walk in another neighbourhood.

## How it will work

It is not a separate map. It is a Telegram assistant that works alongside Google Maps:

- send it a link to a café or an address, and get a route with no stairs and no steep climbs (using the city's public lifts) plus a link that opens that route in Google Maps;
- send it a Google Maps route, and get the spots where it has stairs or a steep section, with a way around them;
- if there is no obstacle-free route, it says so plainly and offers the least bad option;
- parents can mark "narrow" or "bad surface" with one tap, and those marks are collected anonymously.

The project is non-commercial. The first version covers Lisbon only.

## Status

The risk check is done with a "go" decision ([results](docs/research/spike-results.md)): the router finds stair-free routes that match real trips, and Google Maps links with waypoints keep Google on them, also when tapped from Telegram. Now building the assistant itself, starting with the project skeleton and router data.

## Set up the router (macOS)

Tools: `brew install openjdk@21 uv osmium-tool gdal`.

1. OpenStreetMap data for Lisbon, plus the street staircases and the bridges and tunnels the slope check needs:

   ```bash
   ./scripts/fetch_osm.sh
   ```

2. Terrain: download the DGT MDT 2 m GeoTIFF tiles for Lisbon from cdd.dgterritorio.gov.pt (free account) into `data/dgt/`, then:

   ```bash
   uv run scripts/prepare_elevation.py
   ```

3. Start GraphHopper on `localhost:8989` (downloads the jar on first use; the first start builds the graph in about a minute):

   ```bash
   ./scripts/run_graphhopper.sh
   ```

   After changing the OSM data, the terrain or the router profiles, add `--rebuild`. GraphHopper refuses to start with "Profiles do not match" until the graph is rebuilt.

4. Check it answers:

   ```bash
   curl -s -X POST localhost:8989/route -H 'Content-Type: application/json' -d '{"profile":"stroller_up12","points":[[-9.18330,38.70039],[-9.19085,38.69637]]}'
   ```

`docker-compose.yml` runs the same router on a server; it has not been run on Docker yet.

## Run the bot (first version)

The first version runs on this Mac: the router from "Set up the router" and the bot, in one command.

1. Put the bot token from @BotFather into `.env` (git-ignored), next to the Google key:

   ```text
   TELEGRAM_BOT_TOKEN=123456:ABC...
   GOOGLE_MAPS_API_KEY=...
   ```

   Without `GOOGLE_MAPS_API_KEY` the bot still works, but compares with the router's ordinary walk instead of Google's own route.

2. Start it:

   ```bash
   ./scripts/run_bot.sh
   ```

   It starts the router if it is not running, waits for it, then starts the bot. `Ctrl+C` stops both. The bot answers only while this runs.

3. In Telegram: build a walking route in Google Maps, tap Share, pick the bot. Or share a place, and the bot asks where you start from.

What it does and does not do yet is in [the bot architecture](docs/architecture/bot.md): no lifts, no free-text place search, replies in Russian only.

## Configuration

- `config/thresholds.toml`: slope limits and comparison margins, shared by the router and the route check. After changing the slope limits, run `uv run python scripts/make_profiles.py` and rebuild the graph.
- `config/lifts.yaml`: public lifts and funiculars, with hours, stroller access, whether they run, and when that was last checked. Reviewed by hand every month.
- Keys (Telegram, Google, Anthropic) come from environment variables only. Locally they live in the git-ignored `.env`.

## Tests

```bash
uv run pytest
```

```bash
uv run ruff check
```

## Documents

- [Plan: requirements and technical plan](docs/plans/2026-11-17-1612-feat-stroller-routes-lisbon-plan.md)
- [Technical research: routing engines, terrain, lifts, Google, Telegram](docs/research/2026-11-17-technical-research.md)

## How it is made

I'm working out the idea, requirements, technical plan and their reviews together with Claude Code and Every's [Compound Engineering](https://github.com/EveryInc/compound-engineering-plugin) skills: `ce-brainstorm` → `ce-doc-review` → `ce-plan` → `ce-work`.
