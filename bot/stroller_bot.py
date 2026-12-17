# /// script
# requires-python = ">=3.12"
# dependencies = [
#   "python-telegram-bot>=21,<23", "httpx", "shapely", "pyyaml", "rasterio", "pyproj", "numpy",
# ]
# ///
"""Telegram bot, first version: share a Google Maps route, get a stroller-friendly one.

Run it with scripts/run_bot.sh, which also starts the router. Reads from .env:
  TELEGRAM_BOT_TOKEN   required, from @BotFather
  GOOGLE_MAPS_API_KEY  optional; without it the bot compares with the router's
                       ordinary walk instead of Google's own route

What it understands (docs/architecture/bot.md, 2.1 and 2.4):
  - a route shared from Google Maps: checks it at once;
  - a place shared from Google Maps, or a Telegram location: asks "where from?" with
    a "📍 I'm here" button;
  - after an answer, "📍 Reroute from here" checks again from where she is now.
"""

from __future__ import annotations

import asyncio
import logging
import os
import sys
import time
from pathlib import Path

import httpx
from telegram import (
    InlineKeyboardButton,
    InlineKeyboardMarkup,
    KeyboardButton,
    MessageEntity,
    ReplyKeyboardMarkup,
    Update,
)
from telegram.ext import (
    Application,
    CallbackQueryHandler,
    CommandHandler,
    ContextTypes,
    MessageHandler,
    filters,
)

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "src"))
sys.path.insert(0, str(Path(__file__).resolve().parent))

from stroller import links  # noqa: E402
from stroller.replies import compose, compose_gentler  # noqa: E402

SESSION_S = 30 * 60
USER_AGENT = "stroller-routes-lisbon-bot/0.1 (non-commercial pilot)"

# Coordinates and addresses must not reach the logs (KTD10).
logging.basicConfig(format="%(asctime)s %(levelname)s %(name)s: %(message)s", level=logging.INFO)
for noisy in ("httpx", "httpcore", "telegram", "apscheduler"):
    logging.getLogger(noisy).setLevel(logging.WARNING)
log = logging.getLogger("bot")

HELP = (
    "Привет! Я подскажу путь с коляской по Лиссабону: без лестниц и крутых подъёмов.\n\n"
    "Как пользоваться:\n"
    "1. В Google Maps постройте пеший маршрут, нажмите «Поделиться» и выберите этого бота. "
    "Я сразу проверю маршрут.\n"
    "2. Или поделитесь просто местом: я спрошу, откуда вы идёте.\n\n"
    "Ответ приходит ссылкой, которая открывается в Google Maps."
)
WHERE_FROM = (
    "Откуда идёте? Нажмите «📍 Я здесь» или пришлите точку старта: "
    "место из Google Maps или геопозицию через 📎."
)

HERE_KB = ReplyKeyboardMarkup(
    [[KeyboardButton("📍 Я здесь", request_location=True)]],
    resize_keyboard=True,
    one_time_keyboard=True,
)
REROUTE_KB = ReplyKeyboardMarkup(
    [[KeyboardButton("📍 Перестроить отсюда", request_location=True)]], resize_keyboard=True
)


def load_env() -> None:
    env = ROOT / ".env"
    if env.exists():
        for line in env.read_text().splitlines():
            line = line.strip()
            if line and not line.startswith("#") and "=" in line:
                k, v = line.split("=", 1)
                os.environ.setdefault(k.strip(), v.strip().strip('"').strip("'"))


# ---------- network helpers (blocking; run in a worker thread) ----------

_http = httpx.Client(headers={"User-Agent": USER_AGENT}, timeout=30)
_trip_lock = asyncio.Lock()  # the terrain raster is shared, so one trip at a time


def _get_no_redirect(url: str) -> tuple[int, str | None]:
    r = _http.get(url, follow_redirects=False, timeout=5)
    return r.status_code, r.headers.get("location")


def _geocode(name: str) -> links.Point | None:
    """A place name to a point inside Lisbon (Nominatim, bounded to the city)."""
    lat_min, lon_min, lat_max, lon_max = links.LISBON_BOX
    r = _http.get(
        "https://nominatim.openstreetmap.org/search",
        params={
            "q": name,
            "format": "jsonv2",
            "limit": 1,
            "viewbox": f"{lon_min},{lat_max},{lon_max},{lat_min}",
            "bounded": 1,
        },
        timeout=10,
    )
    r.raise_for_status()
    hits = r.json()
    if not hits:
        return None
    return links.Point(float(hits[0]["lat"]), float(hits[0]["lon"]), name)


def _read_link(url: str) -> links.Parsed:
    if links.is_short_link(url):
        try:
            url = links.expand(url, _get_no_redirect)
        except httpx.HTTPError:
            url = None
        if url is None:
            return links.UNREADABLE
    parsed = links.parse(url)
    for p in (parsed.start, parsed.dest):
        if p is not None and not p.known and not p.is_my_location and p.name:
            try:
                hit = _geocode(p.name)
            except httpx.HTTPError:
                hit = None
            if hit:
                p.lat, p.lon = hit.lat, hit.lon
    return parsed


def _check(start, end):
    from trip import check_trip  # imported late: loads the terrain model and stairs

    return check_trip(_http, os.environ.get("GOOGLE_MAPS_API_KEY") or None, start, end)


# ---------- conversation ----------


def _session(context: ContextTypes.DEFAULT_TYPE) -> dict:
    s = context.user_data
    if s.get("at", 0) < time.time() - SESSION_S:
        s.clear()
    s["at"] = time.time()
    return s


async def run_trip(
    update: Update,
    context: ContextTypes.DEFAULT_TYPE,
    start: links.Point,
    dest: links.Point,
    parsed=None,
):
    s = _session(context)
    s.update(dest=(dest.lat, dest.lon), waiting_start=False)
    if not (links.in_lisbon(start) and links.in_lisbon(dest)):
        await update.effective_message.reply_text(
            compose_problem("outside_lisbon"), reply_markup=REROUTE_KB
        )
        return
    msg = await update.effective_message.reply_text("Проверяю маршрут…", reply_markup=REROUTE_KB)
    t0 = time.monotonic()
    try:
        async with _trip_lock:
            trip = await asyncio.to_thread(_check, (start.lat, start.lon), (dest.lat, dest.lon))
    except httpx.HTTPError:
        log.warning("trip failed: router or Google unreachable")
        await msg.edit_text(compose_problem("router_down"))
        return
    except Exception:
        log.exception("trip failed")
        await msg.edit_text("Что-то пошло не так при проверке маршрута. Попробуйте ещё раз.")
        return
    if parsed is not None:
        trip.stops_dropped, trip.shared_mode = parsed.stops_dropped, parsed.mode
    log.info("trip answered: kind %s in %.1f s", trip.kind, time.monotonic() - t0)
    reply = compose(trip)
    rows = [[InlineKeyboardButton(label, url=url)] for label, url in reply.buttons]
    if reply.ask_gentler:
        s["gentler"] = trip
        rows.append([InlineKeyboardButton("Показать пологий путь", callback_data="gentler")])
    await msg.edit_text(
        reply.text,
        reply_markup=InlineKeyboardMarkup(rows) if rows else None,
        disable_web_page_preview=True,
    )


def compose_problem(problem: str) -> str:
    from stroller.replies import PROBLEMS

    return PROBLEMS[problem]


async def on_start(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    await update.message.reply_text(HELP)


async def on_text(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    msg = update.message
    text = msg.text or msg.caption or ""
    entities = msg.parse_entities([MessageEntity.URL, MessageEntity.TEXT_LINK])
    urls = [e.url if e.type == MessageEntity.TEXT_LINK else value for e, value in entities.items()]
    url = links.find_maps_url(text, urls)
    if url is None:
        await msg.reply_text(HELP)
        return
    parsed = await asyncio.to_thread(_read_link, url)
    s = _session(context)

    if parsed.kind == "route":
        if parsed.dest is None or not parsed.dest.known:
            await msg.reply_text(
                "Не смогла прочитать конечную точку маршрута. Поделитесь местом из Google Maps."
            )
            return
        if parsed.start is None or not parsed.start.known:
            s.update(dest=(parsed.dest.lat, parsed.dest.lon), waiting_start=True)
            await msg.reply_text(WHERE_FROM, reply_markup=HERE_KB)
            return
        await run_trip(update, context, parsed.start, parsed.dest, parsed)

    elif parsed.kind == "place" and parsed.dest is not None and parsed.dest.known:
        if s.get("waiting_start") and s.get("dest"):
            await run_trip(update, context, parsed.dest, links.Point(*s["dest"]))
        else:
            s.update(dest=(parsed.dest.lat, parsed.dest.lon), waiting_start=True)
            await msg.reply_text(WHERE_FROM, reply_markup=HERE_KB)
    else:
        await msg.reply_text(
            "Не смогла прочитать эту ссылку. Поделитесь маршрутом или местом прямо из Google Maps."
        )


async def on_location(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    loc = update.message.location
    here = links.Point(loc.latitude, loc.longitude)
    s = _session(context)
    if s.get("dest"):
        # Either the answer to "where from?" or "reroute from here": same destination.
        await run_trip(update, context, here, links.Point(*s["dest"]))
    else:
        s.update(dest=(here.lat, here.lon), waiting_start=True)
        await update.message.reply_text(WHERE_FROM, reply_markup=HERE_KB)


async def on_gentler(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    q = update.callback_query
    await q.answer()
    trip = context.user_data.get("gentler")
    if trip is None:
        await q.message.reply_text("Я уже не помню этот маршрут. Пришлите его ещё раз.")
        return
    reply = compose_gentler(trip)
    rows = [[InlineKeyboardButton(label, url=url)] for label, url in reply.buttons]
    await q.message.reply_text(
        reply.text, reply_markup=InlineKeyboardMarkup(rows), disable_web_page_preview=True
    )


def main() -> None:
    load_env()
    token = os.environ.get("TELEGRAM_BOT_TOKEN")
    if not token:
        sys.exit("Нет TELEGRAM_BOT_TOKEN: добавьте строку TELEGRAM_BOT_TOKEN=... в файл .env")
    if not os.environ.get("GOOGLE_MAPS_API_KEY"):
        log.warning(
            "no GOOGLE_MAPS_API_KEY: comparing with the router's ordinary walk, "
            "not with Google's route"
        )
    log.info("loading the terrain model and stairs…")
    import trip  # noqa: F401  # fail early if data/ is incomplete

    app = Application.builder().token(token).build()
    app.add_handler(CommandHandler(["start", "help"], on_start))
    app.add_handler(MessageHandler(filters.LOCATION, on_location))
    app.add_handler(CallbackQueryHandler(on_gentler, pattern="^gentler$"))
    app.add_handler(MessageHandler((filters.TEXT | filters.CAPTION) & ~filters.COMMAND, on_text))
    log.info("bot is running; press Ctrl+C to stop")
    app.run_polling(allowed_updates=Update.ALL_TYPES)


if __name__ == "__main__":
    main()
