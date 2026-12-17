"""Read the Google Maps links a parent shares, and build the links the bot sends back.

How shared links look is described in docs/architecture/bot.md, section 5. Everything
here is plain code with no network access: expanding a short link takes a `get`
function, so the caller decides how to fetch and tests can fake it.
"""

from __future__ import annotations

import base64
import re
import struct
from collections.abc import Callable
from dataclasses import dataclass, field
from urllib.parse import parse_qs, unquote, unquote_plus, urlsplit

# Google's country domains: google.com, google.pt, google.co.uk, google.com.br.
_TLD = r"(com|[a-z]{2}|com?\.[a-z]{2})"
_MAPS_HOST = re.compile(rf"^(www\.|maps\.)?google\.{_TLD}$")
_CONSENT_HOST = re.compile(rf"^consent\.google\.{_TLD}$")
_SHORT_HOSTS = {"maps.app.goo.gl", "goo.gl"}
MAX_HOPS = 5

# Lisbon and its riverside (lat_min, lon_min, lat_max, lon_max).
LISBON_BOX = (38.68, -9.25, 38.80, -9.08)

# What a start or stop is called when it is the phone's own position.
_MY_LOCATION = {
    "",
    "my location",
    "your location",
    "current location",
    "minha localização",
    "sua localização",
    "localização atual",
    "моё местоположение",
    "мое местоположение",
    "ваше местоположение",
}

_LATLNG = re.compile(r"^\s*(-?\d{1,2}\.\d+)\s*,\s*(-?\d{1,3}\.\d+)\s*$")
_URL_IN_TEXT = re.compile(r"https?://[^\s<>\"']+")


@dataclass
class Point:
    lat: float | None = None
    lon: float | None = None
    name: str = ""

    @property
    def known(self) -> bool:
        return self.lat is not None and self.lon is not None

    @property
    def is_my_location(self) -> bool:
        return not self.known and self.name.strip().lower() in _MY_LOCATION


@dataclass
class Parsed:
    kind: str  # "route" | "place" | "unreadable"
    start: Point | None = None  # None for a place
    dest: Point | None = None
    stops_dropped: int = 0
    mode: str = "unknown"  # walk | car | bike | transit | unknown
    stops: list[Point] = field(default_factory=list)


UNREADABLE = Parsed("unreadable")


# ---------- finding and expanding the link ----------


def host_of(url: str) -> str:
    return (urlsplit(url).hostname or "").lower()


def is_short_link(url: str) -> bool:
    return host_of(url) in _SHORT_HOSTS


def is_maps_link(url: str) -> bool:
    parts = urlsplit(url)
    host = (parts.hostname or "").lower()
    if not _MAPS_HOST.match(host):
        return False
    # maps.google.com serves maps on any path; www.google.com only under /maps.
    return host.startswith("maps.") or parts.path == "/maps" or parts.path.startswith("/maps/")


def find_maps_url(text: str, entity_urls: list[str] | None = None) -> str | None:
    """The first Google Maps link in a message: from its link entities, then its text."""
    candidates = list(entity_urls or []) + _URL_IN_TEXT.findall(text or "")
    for url in candidates:
        url = url.rstrip(").,;")
        if is_short_link(url) or is_maps_link(url):
            return url
    return None


def expand(url: str, get: Callable[[str], tuple[int, str | None]]) -> str | None:
    """Follow redirects of a short link until it becomes a Google Maps link.

    `get(url)` makes one request without following redirects and returns the status
    and the Location header. Only Google's short-link, Maps and consent hosts are
    visited, at most MAX_HOPS times; the Maps page itself is never fetched.
    """
    for _ in range(MAX_HOPS + 1):
        if is_maps_link(url):
            return url
        host = host_of(url)
        if _CONSENT_HOST.match(host):
            target = parse_qs(urlsplit(url).query).get("continue", [None])[0]
            return target if target and is_maps_link(target) else None
        if host not in _SHORT_HOSTS:
            return None
        status, location = get(url)
        if status not in (301, 302, 303, 307, 308) or not location:
            return None
        url = location
    return None


# ---------- reading the link ----------


def _read_varint(b: bytes, i: int) -> tuple[int, int]:
    shift = value = 0
    while True:
        byte = b[i]
        i += 1
        value |= (byte & 0x7F) << shift
        shift += 7
        if not byte & 0x80:
            return value, i


def decode_geocode_token(token: str) -> tuple[float, float] | None:
    """One `geocode=` token: base64 of a protobuf with lat and lng × 1e6 in fields 2 and 3."""
    token = token.strip()
    if not token:
        return None
    try:
        b = base64.urlsafe_b64decode(token + "=" * (-len(token) % 4))
        i, found = 0, {}
        while i < len(b):
            key, i = _read_varint(b, i)
            fid, wire = key >> 3, key & 7
            if wire == 0:
                _, i = _read_varint(b, i)
            elif wire == 1:
                i += 8
            elif wire == 2:
                n, i = _read_varint(b, i)
                i += n
            elif wire == 5:
                found[fid] = struct.unpack("<i", b[i : i + 4])[0]
                i += 4
            else:
                return None
    except (ValueError, IndexError, struct.error):
        return None
    if 2 in found and 3 in found:
        return found[2] / 1e6, found[3] / 1e6
    return None


def encode_geocode_token(lat: float, lon: float) -> str:
    """The inverse of decode_geocode_token, for test fixtures."""
    raw = (
        b"\x15"
        + struct.pack("<i", round(lat * 1e6))
        + b"\x1d"
        + struct.pack("<i", round(lon * 1e6))
    )
    return base64.urlsafe_b64encode(raw).decode()


def _point_from_text(text: str) -> Point:
    text = text.strip()
    m = _LATLNG.match(text)
    if m:
        return Point(float(m.group(1)), float(m.group(2)))
    return Point(name=text)


def _route(stops: list[Point], mode: str) -> Parsed:
    if len(stops) < 2:
        return UNREADABLE
    return Parsed("route", stops[0], stops[-1], max(len(stops) - 2, 0), mode, stops)


_DIRFLG = {"w": "walk", "d": "car", "r": "transit", "b": "bike"}
_TRAVELMODE = {"walking": "walk", "driving": "car", "transit": "transit", "bicycling": "bike"}
_DATA_MODE = {"0": "car", "1": "bike", "2": "walk", "3": "transit"}


def _parse_saddr(q: dict[str, list[str]]) -> Parsed:
    """Form 1: maps?saddr=…&daddr=A+to:B&geocode=tok;tok (what the iPhone shares)."""
    saddr = q.get("saddr", [""])[0]
    daddr = q.get("daddr", [""])[0]
    texts = [saddr] + [t for t in re.split(r"\s*\+?to:\s*", daddr) if t.strip()]
    tokens = q.get("geocode", [""])[0].split(";") if "geocode" in q else []
    stops = []
    for i, text in enumerate(texts):
        p = _point_from_text(text)
        if not p.known and i < len(tokens):
            coords = decode_geocode_token(tokens[i])
            if coords:
                p = Point(coords[0], coords[1], p.name)
        stops.append(p)
    mode = _DIRFLG.get(q.get("dirflg", [""])[0], "unknown")
    if not daddr.strip():
        return UNREADABLE
    return _route(stops, mode)


def _tokens(data: str) -> list[tuple[int, str, str]]:
    return [(int(f), t, v) for f, t, v in re.findall(r"!(\d+)([a-z])([^!]*)", data)]


def _tree(tokens: list[tuple[int, str, str]], i: int, count: int) -> tuple[list, int]:
    """Nest `!<field>m<n>` messages: n is the number of tokens inside, at any depth."""
    out, end = [], i + count
    while i < end and i < len(tokens):
        fid, typ, val = tokens[i]
        i += 1
        if typ == "m":
            n = int(val or 0)
            children, _ = _tree(tokens, i, n)
            out.append((fid, "m", children))
            i += n
        else:
            out.append((fid, typ, val))
    return out, i


def _child(node: list, fid: int, typ: str = "m"):
    return [v for f, t, v in node if f == fid and t == typ]


def _data_stops(data: str, n_stops: int) -> list[tuple[float, float] | None]:
    """Coordinates per stop from the `data=` blob of a /maps/dir/ link (lng comes first)."""
    tokens = _tokens(data)
    root, _ = _tree(tokens, 0, len(tokens))
    for outer in _child(root, 4):
        for block in _child(outer, 4):
            stops = []
            for stop in _child(block, 1):
                coords = None
                for pos in _child(stop, 2):
                    lng, lat = _child(pos, 1, "d"), _child(pos, 2, "d")
                    if lng and lat:
                        coords = (float(lat[0]), float(lng[0]))
                stops.append(coords)
            if len(stops) == n_stops:
                return stops
    pairs = re.findall(r"!1d(-?\d+\.\d+)!2d(-?\d+\.\d+)", data)
    if len(pairs) == n_stops:
        return [(float(lat), float(lng)) for lng, lat in pairs]
    return [None] * n_stops


def _parse_dir(path: str) -> Parsed:
    """Form 2: /maps/dir/<A>/<B>/@view/data=…"""
    rest = path.split("/maps/dir/", 1)[1]
    segments, data = [], ""
    for seg in rest.split("/"):
        if seg.startswith("data="):
            data = seg[5:]
        elif seg.startswith("@") or seg == "":
            continue
        else:
            segments.append(unquote_plus(seg))
    stops = [_point_from_text(s) for s in segments]
    coords_per_stop = _data_stops(data, len(stops)) if data else [None] * len(stops)
    for p, coords in zip(stops, coords_per_stop, strict=True):
        if coords and not p.known:
            p.lat, p.lon = coords
    m = re.search(r"!3e(\d)", data)
    return _route(stops, _DATA_MODE.get(m.group(1), "unknown") if m else "unknown")


def _parse_api1(q: dict[str, list[str]]) -> Parsed:
    texts = [q.get("origin", [""])[0]]
    texts += [w for w in q.get("waypoints", [""])[0].split("|") if w.strip()]
    texts.append(q.get("destination", [""])[0])
    if not texts[-1].strip():
        return UNREADABLE
    mode = _TRAVELMODE.get(q.get("travelmode", [""])[0], "unknown")
    return _route([_point_from_text(t) for t in texts], mode)


def _place(p: Point) -> Parsed:
    return Parsed("place", None, p) if (p.known or p.name) else UNREADABLE


def parse(url: str) -> Parsed:
    """Start, destination and stops of an expanded Google Maps link."""
    if not is_maps_link(url):
        return UNREADABLE
    parts = urlsplit(url)
    q = parse_qs(parts.query)
    path = unquote(parts.path)
    if "daddr" in q:
        return _parse_saddr(q)
    if "/maps/dir/" in path and q.get("api") == ["1"] or "destination" in q:
        return _parse_api1(q)
    if "/maps/dir/" in path:
        return _parse_dir(parts.path)
    if "/maps/place/" in parts.path:
        name = unquote_plus(parts.path.split("/maps/place/", 1)[1].split("/")[0])
        pins = re.findall(r"!3d(-?\d+\.\d+)!4d(-?\d+\.\d+)", parts.path + "?" + parts.query)
        if pins:
            return _place(Point(float(pins[-1][0]), float(pins[-1][1]), name))
        return _place(_point_from_text(name))
    if "q" in q:
        p = _point_from_text(q["q"][0])
        if not p.known and "geocode" in q:
            coords = decode_geocode_token(q["geocode"][0].split(";")[0])
            if coords:
                p = Point(coords[0], coords[1], p.name)
        return _place(p)
    if "/maps/search/" in parts.path:
        return _place(
            _point_from_text(unquote_plus(parts.path.split("/maps/search/", 1)[1].split("/")[0]))
        )
    return UNREADABLE


def in_lisbon(p: Point) -> bool:
    lat_min, lon_min, lat_max, lon_max = LISBON_BOX
    return p.known and lat_min <= p.lat <= lat_max and lon_min <= p.lon <= lon_max


# ---------- the links the bot sends ----------


def google_link(start: tuple[float, float], end: tuple[float, float], waypoints=()) -> str:
    """A walking route link in the saddr/daddr form, the one the iPhone app opens
    (docs/research/spike-results.md, Finding 12). Points are (lat, lon)."""
    fmt = lambda p: f"{p[0]:.6f},{p[1]:.6f}"  # noqa: E731
    daddr = "+to:".join([fmt(w) for w in waypoints] + [fmt(end)])
    return f"https://maps.google.com/?saddr={fmt(start)}&daddr={daddr}&dirflg=w"
