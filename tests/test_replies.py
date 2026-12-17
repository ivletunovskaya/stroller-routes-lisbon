import re

from stroller.replies import Trip, Way, compose, compose_gentler

G = Way(minutes=12.4, up=14.2, stairs=["Calçada do Duque"], link="https://g")
B = Way(minutes=18.0, up=6.1, stairs=[], link="https://b")


def numbers(text):
    return re.findall(r"\d+", text)


def test_kind1_fine():
    r = compose(Trip(kind=1, google=Way(9, 8.4, [], "https://g")))
    assert "✅" in r.text and "8%" in r.text and "9 мин" in r.text
    assert r.buttons == [("Открыть в Google Maps", "https://g")]


def test_kind2_stairs_then_stair_free_way():
    r = compose(Trip(kind=2, google=G, better=B, held=True))
    assert "Calçada do Duque" in r.text
    assert "18 мин (+6 мин)" in r.text and "6%" in r.text
    assert r.buttons[0][1] == "https://b"
    assert "свернуть" not in r.text


def test_stair_street_split_into_several_ways_is_named_once():
    g = Way(10, 14, ["Calçada do Duque", "Calçada do Duque", "", "Escadinhas X"], "https://g")
    r = compose(Trip(kind=2, google=g, better=B, held=True))
    assert r.text.count("Calçada do Duque") == 1
    assert "лестницы: Calçada do Duque, Escadinhas X и ещё 1" in r.text
    one = Way(10, 14, ["Calçada do Duque", "Calçada do Duque"], "https://g")
    assert "лестница: Calçada do Duque." in compose(Trip(kind=2, google=one, better=B)).text
    two = Way(10, 14, ["Calçada do Duque", "Calçada do Duque", ""], "https://g")
    assert "лестницы: Calçada do Duque и ещё 1." in compose(Trip(kind=2, google=two, better=B)).text


def test_kind2_unheld_link_is_flagged():
    r = compose(Trip(kind=2, google=G, better=B, held=False))
    assert "⚠️ Google Maps может свернуть" in r.text


def test_kind3_is_a_question():
    g = Way(7, 11, [], "https://g")
    b = Way(72, 7, [], "https://b")
    r = compose(Trip(kind=3, google=g, better=b))
    assert r.ask_gentler and r.buttons == [("Открыть путь Google", "https://g")]
    assert "+65 мин" in r.text or "1 ч 12 мин" in r.text
    assert "https://b" in compose_gentler(Trip(kind=3, google=g, better=b)).buttons[0][1]


def test_kind4_no_stair_free_way():
    r = compose(Trip(kind=4, google=G))
    assert "без лестниц я не нашла" in r.text and "Calçada do Duque" in r.text


def test_kind5_problem():
    r = compose(Trip(kind=5, problem="outside_lisbon"))
    assert "Лиссабон" in r.text and r.buttons == []


def test_no_invented_numbers():
    trip = Trip(kind=2, google=G, better=B, held=True)
    allowed = {"12", "14", "18", "6", "1"}  # minutes, climbs, extra, 15 m window not shown
    assert set(numbers(compose(trip).text)) <= allowed


def test_foot_baseline_is_said():
    r = compose(Trip(kind=1, google=Way(9, 8, [], "https://g"), baseline="foot"))
    assert "обычного пешего" in r.text
