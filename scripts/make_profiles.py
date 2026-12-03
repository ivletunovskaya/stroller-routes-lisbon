"""Write the stair-free router profiles config/stroller-up<limit>.json from thresholds.toml.

Run after changing the [slope] section of config/thresholds.toml, then add a matching
"stroller_up<limit>" profile to config/graphhopper.yml for any new limit and rebuild
the graph (delete data/graph-cache and start GraphHopper again).
"""

import json

from stroller.config import CONFIG_DIR, load_thresholds, stroller_model


def main() -> None:
    t = load_thresholds()
    for limit in t.uphill_limits:
        path = CONFIG_DIR / f"stroller-up{limit}.json"
        path.write_text(json.dumps(stroller_model(limit, t), indent=2) + "\n")
        print(f"wrote {path.relative_to(CONFIG_DIR.parent)}")


if __name__ == "__main__":
    main()
