"""Which OpenStreetMap staircases are on a street."""


def is_street_stair(tags: dict) -> bool:
    """False for stairs inside buildings and stations, and for escalators.

    Routes pass right above or beside those, and counting them as route stairs gave
    false alarms in the risk check. Tags are compared by value: `indoor=no`,
    `conveying=no` and `level=0` describe ordinary street stairs.
    """
    if tags.get("indoor", "no") != "no":
        return False
    if tags.get("conveying", "no") != "no":
        return False
    return tags.get("level", "0") == "0"
