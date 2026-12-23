"""Build dashboard/margins/data.json for the Producer Margins page.

Deliveries for the crops that have a margin (from the overview's build), the margins
from src/margins.py; and dashboard/margins/costs.json, the cost budgets for SK, AB and MB
from src/crop_costs.py (reference/crop_costs.csv). Run after src/ingest.py:
    python src/margins_data.py
"""

from __future__ import annotations

import json
from pathlib import Path

import crop_costs
import dashboard_data
import inputs
import margins

ROOT = Path(__file__).resolve().parent.parent
OUT_PATH = ROOT / "dashboard" / "margins" / "data.json"
COSTS_PATH = ROOT / "dashboard" / "margins" / "costs.json"   # its own file: the page loads it alongside data.json


def main() -> None:
    d = dashboard_data.build()
    cur = d["meta"]["current_year"]
    m = margins.build(now_harvest=int(cur[:4]))
    costs = crop_costs.page_data()
    grains = [g for g in d["grains"] if g in {c["grain"] for c in m["crops"]}]
    pick = lambda table: {g: table[g] for g in grains if g in table}
    meta = {**d["meta"], "inputs": [
        d["meta"]["inputs"][0],  # CGC week (deliveries)
        inputs.guide(margins.ZONE, m["meta"]["first_year"], m["meta"]["last_year"]),
        inputs.statcan("StatCan farm prices", "32100077"),
        inputs.production("StatCan yields and production"),
        *[f"{v['name']} {v['source']}, {v['first']}–{v['last']}" for k, v in costs["provinces"].items() if k != "SK"],
    ]}
    data = {
        "meta": meta,
        "grains": grains,
        "years": d["years"],
        "deliveries": pick(d["deliveries"]),
        "production": pick(d["production"]),
        "margins": m,
    }
    OUT_PATH.parent.mkdir(parents=True, exist_ok=True)
    text = json.dumps(data, separators=(",", ":"), allow_nan=False)
    OUT_PATH.write_text(text)
    ctext = json.dumps(costs, separators=(",", ":"), allow_nan=False)
    COSTS_PATH.write_text(ctext)
    print(f"Wrote {COSTS_PATH.relative_to(ROOT)} ({len(ctext) / 1e3:.0f} KB, {len(costs['series'])} cost series)")
    print(f"Wrote {OUT_PATH.relative_to(ROOT)} ({len(text) / 1e3:.0f} KB, {len(grains)} grains, margins {m['meta']['first_year']}-{m['meta']['last_year']})")


if __name__ == "__main__":
    main()
