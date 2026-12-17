"""Turn the facts about one trip into the bot's reply (docs/architecture/bot.md, 2.3).

Templates only, in Russian, for the first version. Every number in the text comes
from the facts; nothing is invented here.
"""

from __future__ import annotations

from dataclasses import dataclass, field


@dataclass
class Way:
    minutes: float
    up: float | None  # steepest 15 m climb, percent; None outside the terrain model
    stairs: list[str] = field(default_factory=list)  # street staircase names, "" if unnamed
    link: str = ""


@dataclass
class Trip:
    kind: (
        int  # 1 fine, 2 better way, 3 gentler way as a question, 4 no stair-free way, 5 cannot help
    )
    google: Way | None = None
    better: Way | None = None
    gentlest: Way | None = None
    held: bool | None = None  # does the link keep Google on our way; None if not checked
    problem: str | None = None  # outside_lisbon | router_down | google_down | no_route
    baseline: str = "google"  # "google": Google's own route; "foot": the router's ordinary walk
    stops_dropped: int = 0
    shared_mode: str = "walk"


@dataclass
class Reply:
    text: str
    buttons: list[tuple[str, str]]  # (label, url)
    ask_gentler: bool = False  # add a "show the gentler way" button


PROBLEMS = {
    "outside_lisbon": "Я пока знаю только Лиссабон, а эта точка за его пределами.",
    "router_down": (
        "Не могу сейчас проверить маршруты: маршрутизатор не отвечает. Попробуйте через пару минут."
    ),
    "google_down": (
        "Не могу сейчас проверить путь Google. "
        "Непроверенную ссылку присылать не буду, попробуйте позже."
    ),
    "no_route": (
        "Не нашла пешего пути между этими точками. "
        "Проверьте, что обе точки на улице, а не внутри здания или парка."
    ),
    "same_place": "Начало и конец маршрута совпадают.",
}


def _minutes(m: float) -> str:
    m = max(round(m), 1)
    if m < 60:
        return f"{m} мин"
    return f"{m // 60} ч {m % 60:02d} мин"


def _climb(up: float | None) -> str:
    return "уклон не измерен" if up is None else f"самый крутой подъём {round(up)}%"


def _stairs(names: list[str]) -> str:
    # OSM often splits one stair street into several ways with the same name:
    # each name counts once, each unnamed way counts on its own.
    named = list(dict.fromkeys(n for n in names if n))
    total = len(named) + sum(1 for n in names if not n)
    if not named:
        return "лестница" if total == 1 else f"лестницы ({total})"
    shown = ", ".join(named[:2])
    rest = total - len(named[:2])
    more = f" и ещё {rest}" if rest else ""
    return ("лестница: " if total == 1 else "лестницы: ") + shown + more


def _extra(way: Way, base: Way) -> str:
    d = round(way.minutes - base.minutes)
    return f"+{d} мин" if d > 0 else "столько же по времени" if d == 0 else f"{d} мин"


def compose(trip: Trip) -> Reply:
    if trip.kind == 5:
        return Reply(PROBLEMS.get(trip.problem or "", "Не получилось проверить маршрут."), [])

    g = trip.google
    who = "Google" if trip.baseline == "google" else "обычного пешего маршрута"
    lines: list[str] = []
    buttons: list[tuple[str, str]] = []
    ask = False

    if trip.kind == 1:
        lines.append(f"✅ Путь {who} подходит: лестниц нет, {_climb(g.up)}, {_minutes(g.minutes)}.")
        lines.append("Более пологого пути я не нашла.")
        buttons.append(("Открыть в Google Maps", g.link))

    elif trip.kind == 2:
        b = trip.better
        if g.stairs:
            lines.append(f"⚠️ На пути {who} есть {_stairs(g.stairs)}.")
            lines.append(
                f"✅ Путь без лестниц: {_minutes(b.minutes)} ({_extra(b, g)}), {_climb(b.up)}."
            )
        else:
            lines.append(f"Путь {who}: {_minutes(g.minutes)}, {_climb(g.up)}.")
            lines.append(
                f"✅ Есть путь положе: {_minutes(b.minutes)} ({_extra(b, g)}), {_climb(b.up)}."
            )
        buttons.append(("Открыть путь без лестниц" if g.stairs else "Открыть пологий путь", b.link))

    elif trip.kind == 3:
        b = trip.better
        lines.append(f"Путь {who}: {_minutes(g.minutes)}, лестниц нет, {_climb(g.up)}.")
        lines.append(
            f"Есть путь положе ({_climb(b.up)}), но он дольше: "
            f"{_minutes(b.minutes)} ({_extra(b, g)})."
        )
        buttons.append(
            (f"Открыть путь {'Google' if trip.baseline == 'google' else 'обычный'}", g.link)
        )
        ask = True

    elif trip.kind == 4:
        lines.append(
            f"😕 Пути совсем без лестниц я не нашла. На пути {who} есть {_stairs(g.stairs)}."
        )
        lines.append("Если лестница тяжёлая, может помочь трамвай, автобус или такси.")
        buttons.append(("Открыть в Google Maps", g.link))

    if trip.kind == 2 and trip.gentlest is not None:
        gw = trip.gentlest
        lines.append(f"Ещё положе: {_minutes(gw.minutes)} ({_extra(gw, g)}), {_climb(gw.up)}.")
        buttons.append(("Самый пологий путь", gw.link))

    if trip.kind in (2, 3) and trip.held is False:
        lines.append(
            "⚠️ Google Maps может свернуть с этого пути на коротком участке: "
            "смотрите на ступеньки по дороге."
        )
    if trip.kind in (2, 3):
        lines.append("Точки по пути в ссылке нужны, чтобы Google шёл именно так.")
    if trip.baseline == "foot":
        lines.append(
            "(Сравниваю с обычным пешим маршрутом: проверка пути самого Google не подключена.)"
        )
    if trip.stops_dropped:
        lines.append("Промежуточные остановки я пропустила и проверила путь от начала до конца.")
    if trip.shared_mode not in ("walk", "unknown"):
        lines.append("Вы прислали маршрут не пешком, я проверила пеший.")
    return Reply("\n".join(lines), buttons, ask)


def compose_gentler(trip: Trip) -> Reply:
    """The answer to "show the gentler way" after a kind 3 question."""
    b, g = trip.better, trip.google
    text = f"Пологий путь: {_minutes(b.minutes)} ({_extra(b, g)}), {_climb(b.up)}."
    if trip.held is False:
        text += "\n⚠️ Google Maps может свернуть с этого пути на коротком участке."
    return Reply(text, [("Открыть пологий путь", b.link)])
