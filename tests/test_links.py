"""Reading shared Google Maps links (docs/architecture/bot.md, section 5).

The iPhone fixture is the author's real share of 2026-12-16 with the start replaced
by a public point (Cais do Sodré) and its geocode token re-encoded.
"""

import pytest

from stroller import links

DEST = (38.698207, -9.199362)  # Augusto Lisboa, Belém
START = (38.7060, -9.1446)  # Cais do Sodré

IPHONE_ROUTE = (
    "https://maps.google.com/maps?geocode="
    + links.encode_geocode_token(*START)
    + ";Fd98TgId_qBz_ylHzZNUqMseDTEgaKOuir0sGQ%3D%3D"
    "&daddr=Augusto+Lisboa+-+Bel%C3%A9m,+Cal%C3%A7ada+da+Ajuda,+Lisbon,+Portugal"
    "&saddr=38.7060,-9.1446&dirflg=w&ftid=0xd1ecba85493cd47:0x192cbd8aaea36820"
    "&lucs=,94231188&g_ep=CAISEjI2&skid=acfde091&g_st=ic"
)


def close(p, q, eps=1e-5):
    return abs(p.lat - q[0]) < eps and abs(p.lon - q[1]) < eps


def test_geocode_token_decodes_the_real_destination():
    lat, lon = links.decode_geocode_token("Fd98TgId_qBz_ylHzZNUqMseDTEgaKOuir0sGQ==")
    assert (round(lat, 6), round(lon, 6)) == DEST


def test_geocode_token_round_trip():
    assert links.decode_geocode_token(links.encode_geocode_token(38.7123, -9.1501)) == (
        38.7123,
        -9.1501,
    )


@pytest.mark.parametrize("bad", ["", "not base64!", "AAAA"])
def test_bad_geocode_token_is_none(bad):
    assert links.decode_geocode_token(bad) is None


def test_iphone_route_gives_both_points():
    p = links.parse(IPHONE_ROUTE)
    assert p.kind == "route"
    assert close(p.start, START)
    assert close(p.dest, DEST)
    assert p.dest.name.startswith("Augusto Lisboa")
    assert p.mode == "walk"
    assert p.stops_dropped == 0


def test_route_with_stop_keeps_start_and_end():
    url = "https://maps.google.com/maps?saddr=38.70,-9.14&daddr=38.71,-9.15+to:38.72,-9.16&dirflg=d"
    p = links.parse(url)
    assert close(p.start, (38.70, -9.14)) and close(p.dest, (38.72, -9.16))
    assert p.stops_dropped == 1 and p.mode == "car"


def test_route_from_my_location_has_unknown_start():
    p = links.parse("https://maps.google.com/maps?saddr=My+Location&daddr=38.71,-9.15&dirflg=w")
    assert p.kind == "route" and not p.start.known and p.start.is_my_location
    assert close(p.dest, (38.71, -9.15))


def test_dir_form_reads_data_coordinates_longitude_first():
    url = (
        "https://www.google.com/maps/dir/Cais+do+Sodr%C3%A9/LX+Factory/@38.705,-9.162,15z/"
        "data=!3m1!4b1!4m14!4m13!1m5!1m1!1s0x1:0x2!2m2!1d-9.1446!2d38.706"
        "!1m5!1m1!1s0x3:0x4!2m2!1d-9.1785!2d38.7034!3e2"
    )
    p = links.parse(url)
    assert p.kind == "route" and p.mode == "walk"
    assert close(p.start, (38.706, -9.1446)) and close(p.dest, (38.7034, -9.1785))
    assert p.start.name == "Cais do Sodré"


def test_dir_form_without_data_uses_coordinate_segments():
    p = links.parse("https://www.google.com/maps/dir/38.70,-9.14/38.71,-9.15/")
    assert close(p.start, (38.70, -9.14)) and close(p.dest, (38.71, -9.15))


def test_api1_link():
    p = links.parse(
        "https://www.google.com/maps/dir/?api=1&origin=38.70,-9.14&destination=38.71,-9.15&travelmode=walking"
    )
    assert p.kind == "route" and close(p.dest, (38.71, -9.15)) and p.mode == "walk"


def test_our_own_link_round_trips():
    url = links.google_link(START, DEST, [(38.70, -9.16)])
    assert url.startswith(
        "https://maps.google.com/?saddr=38.706000,-9.144600&daddr=38.700000,-9.160000+to:"
    )
    p = links.parse(url)
    assert close(p.start, START) and close(p.dest, DEST) and p.stops_dropped == 1


def test_place_uses_pin_not_view():
    url = (
        "https://www.google.com/maps/place/Jardim+da+Estrela/@38.70,-9.10,17z/"
        "data=!3m1!4b1!4m6!3m5!1s0x1:0x2!8m2!3d38.7135!4d-9.1597!16s%2Fg%2F1"
    )
    p = links.parse(url)
    assert (
        p.kind == "place"
        and close(p.dest, (38.7135, -9.1597))
        and p.dest.name == "Jardim da Estrela"
    )


def test_query_place_by_name_needs_geocoding():
    p = links.parse("https://maps.google.com/?q=LX+Factory&ftid=0x1:0x2")
    assert p.kind == "place" and not p.dest.known and p.dest.name == "LX Factory"


def test_not_google_is_unreadable():
    assert links.parse("https://www.openstreetmap.org/directions").kind == "unreadable"


@pytest.mark.parametrize(
    ("url", "ok"),
    [
        ("https://maps.google.com/maps?q=1", True),
        ("https://www.google.pt/maps/place/x", True),
        ("https://www.google.co.uk/maps/dir/a/b", True),
        ("https://www.google.com/search?q=maps", False),
        ("https://google.com.evil.example/maps", False),
        ("https://maps.google.com.evil.example/", False),
    ],
)
def test_maps_hosts(url, ok):
    assert links.is_maps_link(url) is ok


def test_find_url_in_shared_message():
    text = "Cais do Sodré to Augusto Lisboa\nhttps://maps.app.goo.gl/wVKbBU53Carram?g_st=ic"
    assert links.find_maps_url(text) == "https://maps.app.goo.gl/wVKbBU53Carram?g_st=ic"
    assert links.find_maps_url("see https://example.com") is None


def fake_get(table):
    calls = []

    def get(url):
        calls.append(url)
        return table[url]

    get.calls = calls
    return get


def test_expand_stops_at_first_maps_url():
    get = fake_get({"https://maps.app.goo.gl/abc": (302, IPHONE_ROUTE)})
    assert links.expand("https://maps.app.goo.gl/abc", get) == IPHONE_ROUTE
    assert get.calls == ["https://maps.app.goo.gl/abc"]


def test_expand_reads_consent_continue():
    consent = "https://consent.google.com/m?continue=https://maps.google.com/maps?saddr%3D1,2%26daddr%3D3,4&gl=PT"
    get = fake_get({"https://maps.app.goo.gl/abc": (302, consent)})
    assert (
        links.expand("https://maps.app.goo.gl/abc", get)
        == "https://maps.google.com/maps?saddr=1,2&daddr=3,4"
    )


def test_expand_refuses_foreign_hosts():
    get = fake_get({"https://maps.app.goo.gl/abc": (302, "https://evil.example/x")})
    assert links.expand("https://maps.app.goo.gl/abc", get) is None
    assert get.calls == ["https://maps.app.goo.gl/abc"]


def test_expand_gives_up_after_max_hops():
    table = {f"https://goo.gl/{i}": (302, f"https://goo.gl/{i + 1}") for i in range(10)}
    get = fake_get(table)
    assert links.expand("https://goo.gl/0", get) is None
    assert len(get.calls) == links.MAX_HOPS + 1


def test_expand_dead_link():
    assert links.expand("https://goo.gl/x", fake_get({"https://goo.gl/x": (404, None)})) is None


def test_lisbon_box():
    assert links.in_lisbon(links.Point(*DEST))
    assert not links.in_lisbon(links.Point(41.15, -8.61))  # Porto
    assert not links.in_lisbon(links.Point(name="x"))
