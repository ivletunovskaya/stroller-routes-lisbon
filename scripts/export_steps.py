"""Write the street staircases of Lisbon to data/street-stairs.geojson.

Reads data/lisbon-steps.geojson (made by scripts/fetch_osm.sh) and drops staircases
that are not on a street: inside buildings and stations (`indoor`, `level`) and
escalators (`conveying`). Routes pass right above or beside those, and counting them
as route stairs gave false alarms in the risk check.

Each kept feature carries its OSM way id ("w123") and name, so a stair found on a
route can be named in a reply.
"""

import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
SOURCE = ROOT / "data" / "lisbon-steps.geojson"
TARGET = ROOT / "data" / "street-stairs.geojson"


def is_street_stair(props: dict) -> bool:
    return not (props.get("indoor") or "level" in props or "conveying" in props)


def main() -> None:
    if not SOURCE.exists():
        sys.exit(f"{SOURCE.relative_to(ROOT)} is missing: run scripts/fetch_osm.sh first")
    features = json.loads(SOURCE.read_text())["features"]
    kept = []
    for f in features:
        props = f.get("properties") or {}
        if f["geometry"]["type"] != "LineString" or not is_street_stair(props):
            continue
        osm_id = str(props.get("@id") or f.get("id") or "")
        kept.append({
            "type": "Feature",
            "geometry": f["geometry"],
            "properties": {"osm_id": osm_id, "name": props.get("name") or ""},
        })
    TARGET.write_text(json.dumps({"type": "FeatureCollection", "features": kept}))
    print(f"{len(kept)} street staircases of {len(features)} -> {TARGET.relative_to(ROOT)}")


if __name__ == "__main__":
    main()
