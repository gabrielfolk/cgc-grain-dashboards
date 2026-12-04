"""Build dashboard/production/data.json for the Production Estimates page, and keep the archive of StatCan's
production estimates as they were released.

StatCan overwrites each harvest's estimate in table 32-10-0359 (August model, November survey, then two years
of revisions), so the table alone cannot show how an estimate moved. reference/statcan_production_estimates.csv
keeps them, from two sources:
    daily     Canada production by crop from Table 1 of each release in The Daily, 2015 on (--backfill). These
              are the figures as first published, in thousands of tonnes.
    snapshot  every province and Canada, production, harvested area and bushels, copied from the table each time
              a build finds a release newer than the last one recorded for the current harvest and the numbers
              have changed. The weekly refresh commits the file.

    python src/production_data.py              # snapshot if new, then build the page data
    python src/production_data.py --backfill   # re-read The Daily releases (one-off; rewrites the daily rows)
    python src/production_data.py --snapshot FILE --released YYYY-MM-DD   # record a saved copy of the table
"""

from __future__ import annotations

import argparse
import datetime as dt
import io
import json
import re
import time
from pathlib import Path

import numpy as np
import pandas as pd
import requests

import external
import inputs
from grain_data import GRAINS

ROOT = Path(__file__).resolve().parent.parent
OUT_PATH = ROOT / "dashboard" / "production" / "data.json"
ARCHIVE = ROOT / "reference" / "statcan_production_estimates.csv"
TABLE = "32100359"
DAILY = "https://www150.statcan.gc.ca/n1"

# page crop -> (StatCan name in the table, series used for the release history). The Daily's Table 1 has
# fall rye only, so rye's history uses fall rye; wheat is all wheat less durum, as on the wheat page.
CROPS = {
    "canola": ("Canola (rapeseed)", "Canola (rapeseed)"),
    "wheat": ("Wheat, all excluding durum wheat", "Wheat, all excluding durum wheat"),
    "durum": ("Wheat, durum", "Wheat, durum"),
    "barley": ("Barley", "Barley"),
    "oats": ("Oats", "Oats"),
    "peas": ("Peas, dry", "Peas, dry"),
    "lentils": ("Lentils", "Lentils"),
    "soybeans": ("Soybeans", "Soybeans"),
    "corn": ("Corn for grain", "Corn for grain"),
    "flaxseed": ("Flaxseed", "Flaxseed"),
    "rye": ("Rye, all", "Rye, fall remaining"),
    "beans": ("Beans, all dry (white and coloured)", "Beans, all dry (white and coloured)"),
    "canaryseed": ("Canary seed", "Canary seed"),
    "chickpeas": ("Chick peas", "Chick peas"),
    "mustard": ("Mustard seed", "Mustard seed"),
}
# The Daily's Table 1 row names -> table names (footnote digits and case vary by year)
DAILY_NAMES = {
    "total wheat": "Wheat, all", "durum wheat": "Wheat, durum", "spring wheat": "Wheat, spring",
    "winter wheat": "Wheat, winter remaining", "barley": "Barley", "canary seed": "Canary seed",
    "canola": "Canola (rapeseed)", "chick peas": "Chick peas", "corn for grain": "Corn for grain",
    "dry beans": "Beans, all dry (white and coloured)", "dry field peas": "Peas, dry",
    "fall rye": "Rye, fall remaining", "flaxseed": "Flaxseed", "lentils": "Lentils", "mixed grains": "Mixed grains",
    "mustard seed": "Mustard seed", "oats": "Oats", "soybeans": "Soybeans", "sunflower seed": "Sunflower seed",
}
PROVINCES = ["Manitoba", "Saskatchewan", "Alberta", "British Columbia", "Ontario", "Quebec"]
WEST = ["Manitoba", "Saskatchewan", "Alberta", "British Columbia"]
GEOS = ["Canada", "West", "Manitoba", "Saskatchewan", "Alberta", "Ontario", "Quebec"]
MEASURES = {"Production (metric tonnes)": "production_t", "Harvested area (acres)": "harvested_ac",
            "Seeded area (acres)": "seeded_ac", "Production (bushels)": "production_kbu"}
COLUMNS = ["harvest_year", "released", "release", "geo", "crop", *MEASURES.values(), "source"]
RELEASE_NAMES = {8: "July model-based", 9: "August model-based", 10: "September survey", 12: "November survey"}
NOVEMBER_2026 = "/daily-quotidien/261204/dq261204b-eng.htm"  # seeds the November chain on a first backfill
FIRST_HISTORY = 2015  # The Daily's Table 1 is a separate, parseable page from 2015
NOV = 12              # release month of the November survey


def release_name(released: str) -> str:
    m = pd.Timestamp(released).month
    return RELEASE_NAMES.get(m, f"{inputs.MONTHS[m - 1]} revision")


# ---------------------------------------------------------------- archive: The Daily backfill

def _daily_label(title: str) -> str:
    """'Model-based principal field crop estimates, August 31, 2020' -> 'August model-based';
    'Production of principal field crops, November 2015' -> 'November survey'."""
    t = re.sub(r"\s+", " ", title.replace("&#160;", " "))
    month = next((m for m in ("July", "August", "September", "November") if m in t), None)
    if "Model-based" in t:
        return f"{month or 'August'} model-based"
    return f"{month} survey" if month else t


def backfill(seeds: list[str]) -> pd.DataFrame:
    """Follow The Daily's 'Previous release' links back from the seed releases and read the release year's
    column of each Table 1. Returns Canada rows in the archive's columns."""
    s = requests.Session()
    s.headers["User-Agent"] = external.UA["User-Agent"]
    seen, queue, rows = set(), list(seeds), []
    while queue:
        path = queue.pop(0)
        if path in seen:
            continue
        seen.add(path)
        page = s.get(DAILY + path, timeout=60).text
        title = re.search(r"<h1[^>]*>(.*?)</h1>", page, re.S)
        title = re.sub(r"<[^>]+>", "", title.group(1)).strip() if title else ""
        queue += [p for p in re.findall(r'href="([^"]+)"[^>]*>\s*Previous release', page)
                  if p.startswith("/daily-quotidien/") and int(p.split("/")[2][:2]) >= FIRST_HISTORY % 100 - 1]
        tab = re.search(r'href="(t001[a-z]?-eng\.htm)"', page)
        day = path.split("/")[2]
        released = f"20{day[:2]}-{day[2:4]}-{day[4:6]}"
        if not tab or ("field crop" not in title.lower()):
            continue
        t = pd.read_html(io.StringIO(s.get(f"{DAILY}/daily-quotidien/{day}/{tab.group(1)}", timeout=60).text), flavor="lxml")[0]
        year_cols = [c for c in t.columns if re.fullmatch(r"\d{4}", str(c))]
        col = max(year_cols)
        scale = 1000 if "thousand" in str(t.iloc[0][col]).lower() else 1
        for name, v in zip(t.iloc[1:, 0], t.iloc[1:][col]):
            key = re.sub(r"[\d\s]+$", "", str(name)).strip().lower()
            num = re.sub(r"[^\d.]", "", str(v))
            if key in DAILY_NAMES and num:
                rows.append({"harvest_year": int(col), "released": released, "release": _daily_label(title), "geo": "Canada",
                             "crop": DAILY_NAMES[key], "production_t": float(num) * scale,
                             "source": f"{DAILY}{path}"})
        print(f"{released} {_daily_label(title)} {col}: {len(rows)} rows so far", flush=True)
        time.sleep(0.4)
    return pd.DataFrame(rows, columns=COLUMNS)


# ---------------------------------------------------------------- archive: snapshots of the table

def snapshot_rows(table: pd.DataFrame, released: str, harvest_year: int) -> pd.DataFrame:
    """The harvest year's rows for every province and Canada, in the archive's columns."""
    t = table[(table["REF_DATE"].astype(str) == str(harvest_year)) & table["GEO"].isin(["Canada", *PROVINCES])
              & table["Harvest disposition"].isin(MEASURES) & table["Type of crop"].isin(_snapshot_crops())]
    w = t.pivot_table(index=["GEO", "Type of crop"], columns="Harvest disposition", values="VALUE", aggfunc="first")
    w = w.rename(columns=MEASURES).reset_index().rename(columns={"GEO": "geo", "Type of crop": "crop"})
    w = w.dropna(subset=["production_t"])
    w.insert(0, "harvest_year", harvest_year)
    w.insert(1, "released", released)
    w.insert(2, "release", release_name(released))
    w["source"] = f"snapshot of {inputs.table_id(TABLE)}"
    return w.reindex(columns=COLUMNS)


def _snapshot_crops() -> set:
    return {c for pair in CROPS.values() for c in pair} | {"Wheat, all"}


def load_archive() -> pd.DataFrame:
    if not ARCHIVE.exists():
        return pd.DataFrame(columns=COLUMNS)
    return pd.read_csv(ARCHIVE, dtype={"released": str})


def save_archive(a: pd.DataFrame) -> None:
    a = a.sort_values(["harvest_year", "released", "source", "geo", "crop"])
    ARCHIVE.write_text(a.to_csv(index=False, float_format="%.0f"))


def record_snapshot(table: pd.DataFrame, released: str, harvest_year: int) -> bool:
    """Append the table's current estimates for the harvest if they differ from the last snapshot of it."""
    a = load_archive()
    new = snapshot_rows(table, released, harvest_year)
    snaps = a[(a["harvest_year"] == harvest_year) & a["source"].str.startswith("snapshot")]
    if len(snaps):
        last = snaps[snaps["released"] == snaps["released"].max()]
        key = ["geo", "crop"]
        m = new.merge(last, on=key, how="outer", suffixes=("", "_old"))
        if released <= last["released"].max() or np.allclose(m["production_t"].fillna(-1), m["production_t_old"].fillna(-1)):
            return False
    save_archive(pd.concat([a, new], ignore_index=True))
    print(f"Recorded the {release_name(released)} estimates ({released}) for the {harvest_year} harvest")
    return True


# ---------------------------------------------------------------- page data

def _wide(rows: pd.DataFrame) -> dict:
    """{geo: {crop: {production_t, harvested_ac, seeded_ac, production_kbu}}}, with West = MB + SK + AB + BC."""
    out = {}
    for (geo, crop), r in rows.set_index(["geo", "crop"]).iterrows():
        out.setdefault(geo, {})[crop] = {k: (None if pd.isna(r.get(k)) else float(r[k])) for k in MEASURES.values()}
    west = {}
    for geo in WEST:
        for crop, v in out.get(geo, {}).items():
            w = west.setdefault(crop, {k: 0.0 for k in MEASURES.values()})
            for k in MEASURES.values():
                w[k] = None if w[k] is None or v[k] is None else w[k] + v[k]
    out["West"] = west
    return out


def _measures(rec: dict | None) -> dict | None:
    """Production (kt), harvested area (M ac), yield (bu/ac) and seeded area (M ac) from one geo-crop record."""
    if not rec or not rec.get("production_t"):
        return None
    ac, kbu = rec.get("harvested_ac"), rec.get("production_kbu")
    return {"kt": rec["production_t"] / 1e3,
            "harv": ac / 1e6 if ac else None,
            "seeded": rec["seeded_ac"] / 1e6 if rec.get("seeded_ac") else None,
            # bu/ac where StatCan publishes bushels; lb/ac for pulses, canaryseed and mustard, which it does not
            "yield": kbu * 1e3 / ac if ac and kbu else rec["production_t"] * external.LB_PER_T / ac if ac else None,
            "lb": not kbu}


def table_series(table: pd.DataFrame, first: int, last: int) -> dict:
    """{crop key: {geo: {year: measures}}} from the table as it stands (each year's latest estimate)."""
    t = table[table["Harvest disposition"].isin(MEASURES) & table["GEO"].isin(["Canada", *PROVINCES])]
    t = t.assign(year=t["REF_DATE"].astype(str).str[:4].astype(int))
    t = t[(t["year"] >= first) & (t["year"] <= last) & t["Type of crop"].isin(_snapshot_crops())]
    out = {k: {g: {} for g in GEOS} for k in CROPS}
    for y, rows in t.groupby("year"):
        w = rows.pivot_table(index=["GEO", "Type of crop"], columns="Harvest disposition", values="VALUE", aggfunc="first")
        wide = _wide(w.rename(columns=MEASURES).reset_index().rename(columns={"GEO": "geo", "Type of crop": "crop"}))
        for k, (name, _) in CROPS.items():
            for g in GEOS:
                m = _measures(wide.get(g, {}).get(name))
                if m:
                    out[k][g][str(y)] = {a: (round(b, 4) if isinstance(b, float) else b) for a, b in m.items()}
    return out


def release_history(archive: pd.DataFrame, table: pd.DataFrame, cur: int) -> dict:
    """Canada, per crop and harvest year: the estimates as published in The Daily, in release order, and the
    table's value today ('latest'; final once two years of revisions are done)."""
    d = archive[archive["source"].str.contains("daily-quotidien", na=False) & (archive["geo"] == "Canada")]
    d = d.pivot_table(index=["harvest_year", "released", "release"], columns="crop", values="production_t", aggfunc="first")
    if "Wheat, all" in d and "Wheat, durum" in d:
        d["Wheat, all excluding durum wheat"] = d["Wheat, all"] - d["Wheat, durum"]
    now = table[(table["GEO"] == "Canada") & (table["Harvest disposition"] == "Production (metric tonnes)")]
    now = now.assign(year=now["REF_DATE"].astype(str).str[:4].astype(int)).pivot_table(index="year", columns="Type of crop", values="VALUE")
    out = {}
    for k, (_, hist) in CROPS.items():
        out[k] = {}
        for (y, released, release), row in d.iterrows():
            v = row.get(hist)
            if pd.isna(v):
                continue
            rec = out[k].setdefault(str(y), {"releases": []})
            rec["releases"].append({"released": released, "release": release, "kt": round(v / 1e3, 1)})
        for y, rec in out[k].items():
            v = now[hist].get(int(y)) if hist in now else None
            rec["latest"] = None if v is None or pd.isna(v) else round(v / 1e3, 1)
            rec["final"] = int(y) <= cur - 2
    return out


def insights(series: dict, prev: dict, hist: dict, harvest: int, prev_label: str, record_area: dict) -> list[dict]:
    """Short generated notes for the top of the page: what moved most since the last estimate, and where."""
    y, ly = str(harvest), str(harvest - 1)
    labels = {k: GRAINS[k]["title"].removesuffix(" Pipeline") for k in CROPS}
    moves = []
    for k in CROPS:
        now, was = series[k]["Canada"].get(y), prev.get(k, {}).get("Canada")
        if now and was and was["kt"] >= 100:
            moves.append((now["kt"] / was["kt"] - 1, now["kt"] - was["kt"], k))
    out = []
    if moves:
        moves.sort()
        for p, dkt, k in [moves[0], moves[-1]]:
            pre_nov = [r for yr, r in hist[k].items() if int(yr) < harvest and _pre_to_nov(r) is not None]
            revs = [_pre_to_nov(r) for r in pre_nov]
            bigger = [v for v in revs if abs(v) >= abs(p)]
            context = (f"Largest November revision for {labels[k].lower()} since at least {FIRST_HISTORY}."
                       if revs and not bigger else
                       f"A revision this large in {len(bigger)} of {len(revs)} earlier years."
                       if revs else "")
            provs = sorted(((series[k][g].get(y, {}).get("kt", 0) - prev[k].get(g, {}).get("kt", 0), g)
                            for g in ("Manitoba", "Saskatchewan", "Alberta", "Ontario", "Quebec")
                            if prev[k].get(g) and series[k][g].get(y)), key=lambda t: -abs(t[0]))
            where = (f" {provs[0][1]} {_kt(provs[0][0])}" + (f", {provs[1][1]} {_kt(provs[1][0])}." if len(provs) > 1 else ".")) if provs else ""
            out.append({"kicker": f"{labels[k]} · vs {prev_label}", "crop": k,
                        "head": f"{labels[k]} {'cut' if p < 0 else 'raised'} {abs(p) * 100:.1f}% to {series[k]['Canada'][y]['kt'] / 1e3:.2f} Mt",
                        "text": f"{_kt(dkt)} from the {prev_label} estimate.{where} {context}".strip()})
    # area or yield: the crop whose y/y change is most one-sided
    best = None
    for k in CROPS:
        a, b = series[k]["Canada"].get(y), series[k]["Canada"].get(ly)
        if not (a and b and a["harv"] and b["harv"] and a["yield"] and b["yield"]) or b["kt"] < 500:
            continue
        da, dy = np.log(a["harv"] / b["harv"]), np.log(a["yield"] / b["yield"])
        if np.sign(da) != np.sign(dy) and abs(da + dy) > 0.03:
            if best is None or abs(da - dy) > best[0]:
                best = (abs(da - dy), k, a, b)
    if best:
        _, k, a, b = best
        out.append({"kicker": f"{labels[k]} · {harvest} vs {harvest - 1}", "crop": k,
                    "head": f"{labels[k]}: {'record area, ' if a['harv'] * 1e6 >= record_area.get(k, np.inf) else ''}"
                            f"area {_pct(a['harv'] / b['harv'] - 1)}, yield {_pct(a['yield'] / b['yield'] - 1)}",
                    "text": f"Production {_pct(a['kt'] / b['kt'] - 1)} to {a['kt'] / 1e3:.2f} Mt: harvested area {a['harv']:.2f} M ac, "
                            f"yield {a['yield']:,.1f} {'lb' if a['lb'] else 'bu'}/ac against {b['yield']:,.1f} in {harvest - 1}."})
    # history: the most one-sided pattern among the large crops, November against the in-season estimate,
    # and the final (revised) figure against November
    big = [k for k in CROPS if np.mean([r["latest"] or 0 for r in hist[k].values()]) >= 1000]
    for what, rev, years in (("pre", _pre_to_nov, "in-season"), ("final", _nov_to_final, "final")):
        best = None
        for k in big:
            v = [rev(r) for yr, r in hist[k].items() if int(yr) < harvest and rev(r) is not None]
            if len(v) < 6:
                continue
            up, down = sum(x > 0.005 for x in v), sum(x < -0.005 for x in v)
            score = (max(up, down) / len(v), abs(float(np.median(v))))
            if best is None or score > best[0]:
                best = (score, k, v, up, down)
        if not best or best[0][0] < 0.75:
            continue
        _, k, v, up, down = best
        n, med, word = len(v), float(np.median(v)), "above" if up > down else "below"
        span = f"{FIRST_HISTORY}–{harvest - 1 if what == 'pre' else harvest - 2}"
        if what == "pre":
            now = _pre_to_nov(hist[k].get(y, {"releases": []}))
            head = f"{labels[k]}: November came in {word} the last in-season estimate in {max(up, down)} of {n} years"
            text = (f"Median revision {_pct(med)}, {span}." + (f" This year {_pct(now)}." if now is not None else "")
                    + " Every crop and year in the revision history below.")
        else:
            nov = series[k]["Canada"].get(y, {}).get("kt")
            head = f"{labels[k]}: the final figure ended {word} the November survey in {max(up, down)} of {n} years"
            text = (f"Median revision {_pct(med)} once StatCan's two years of revisions were done ({span})."
                    + (f" The same revision on this year's {nov / 1e3:.2f} Mt would make {nov * (1 + med) / 1e3:.2f} Mt." if nov else ""))
        out.append({"kicker": f"{'November vs in-season' if what == 'pre' else 'Final vs November'} · history", "crop": k, "head": head, "text": text})
    return out


def _nov_to_final(rec: dict) -> float | None:
    """Change from the November survey to the table's value once revisions are done (two years on)."""
    nov = [r for r in rec["releases"] if int(r["released"][5:7]) == NOV]
    if not rec.get("final") or not nov or not rec.get("latest") or not nov[0]["kt"]:
        return None
    return rec["latest"] / nov[0]["kt"] - 1


def record_area(table: pd.DataFrame) -> dict:
    """Largest Canadian harvested area on record (acres), per crop, over the whole table."""
    t = table[(table["GEO"] == "Canada") & (table["Harvest disposition"] == "Harvested area (acres)")]
    mx = t.groupby("Type of crop")["VALUE"].max()
    return {k: float(mx[name]) for k, (name, _) in CROPS.items() if name in mx}


def _pre_to_nov(rec: dict) -> float | None:
    """Change from the last estimate released before the November survey to the November survey."""
    rel = rec["releases"]
    nov = [r for r in rel if int(r["released"][5:7]) == NOV]
    pre = [r for r in rel if int(r["released"][5:7]) < NOV]
    if not nov or not pre or not pre[-1]["kt"]:
        return None
    return nov[0]["kt"] / pre[-1]["kt"] - 1


def _kt(v: float) -> str:
    return ("+" if v > 0 else "−" if v < 0 else "±") + (f"{abs(v):,.0f} kt" if abs(v) >= 10 else f"{abs(v):.1f} kt")


def _pct(v: float) -> str:
    return ("+" if v > 0 else "−" if v < 0 else "±") + f"{abs(v) * 100:.1f}%"


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--backfill", action="store_true", help="re-read The Daily's releases into the archive")
    ap.add_argument("--snapshot", help="a saved copy of table 32-10-0359 (CSV) to record as a snapshot")
    ap.add_argument("--released", help="release date of the saved copy (YYYY-MM-DD), with --snapshot")
    args = ap.parse_args()

    table = external.statcan(TABLE)
    harvest = external.production_year()
    if args.backfill:
        a = load_archive()
        seeds = sorted({s.replace(DAILY, "") for s in a["source"] if "daily-quotidien" in str(s)}, reverse=True)
        if not seeds:
            v = pd.read_csv(external.VINTAGES)
            seeds = [NOVEMBER_2026] + [s.replace(DAILY, "") for s in v["source"]]
        d = backfill(seeds)
        save_archive(pd.concat([a[~a["source"].str.contains("daily-quotidien", na=False)], d], ignore_index=True))
    if args.snapshot:
        saved = pd.read_csv(args.snapshot, low_memory=False)
        record_snapshot(saved, args.released, int(saved["REF_DATE"].astype(str).str[:4].astype(int).max()))
    released = external.statcan_released(TABLE)
    if released:
        record_snapshot(table, released, harvest)

    a = load_archive()
    snaps = a[(a["harvest_year"] == harvest) & a["source"].str.startswith("snapshot")]
    dates = sorted(snaps["released"].unique())
    if len(dates) < 2:
        raise SystemExit(f"Need two estimates of the {harvest} harvest in {ARCHIVE.name}; have {dates}")
    cur_date, prev_date = dates[-1], dates[-2]
    prev_wide = _wide(snaps[snaps["released"] == prev_date])
    prev = {k: {g: m for g in GEOS if (m := _measures(prev_wide.get(g, {}).get(name)))} for k, (name, _) in CROPS.items()}
    series = table_series(table, harvest - 10, harvest)
    hist = release_history(a, table, harvest)
    prev_label = release_name(prev_date).replace(" model-based", " model").replace(" survey", " survey")

    data = {
        "meta": {
            "harvest": harvest, "generated": dt.date.today().isoformat(),
            "current": {"released": cur_date, "release": release_name(cur_date)},
            "previous": {"released": prev_date, "release": release_name(prev_date)},
            "geos": GEOS, "first_history": FIRST_HISTORY,
            "crops": [{"key": k, "label": GRAINS[k]["title"].removesuffix(" Pipeline"), "page": k} for k in CROPS],
            "inputs": [
                inputs.production("StatCan area, yield and production"),
                f"StatCan's releases in The Daily, {FIRST_HISTORY} to {harvest} (Table 1, Canada)",
                f"Earlier estimates of the {harvest} harvest: snapshots of 32-10-0359 taken at each release",
            ],
        },
        "series": series,
        "previous": prev,
        "history": hist,
        "insights": insights(series, prev, hist, harvest, prev_label, record_area(table)),
    }
    OUT_PATH.parent.mkdir(parents=True, exist_ok=True)
    text = json.dumps(data, separators=(",", ":"), allow_nan=False)
    OUT_PATH.write_text(text)
    print(f"Wrote {OUT_PATH.relative_to(ROOT)} ({len(text) / 1e3:.0f} KB): {release_name(cur_date)} {cur_date} "
          f"vs {release_name(prev_date)} {prev_date}, {len(hist['canola'])} years of release history")


if __name__ == "__main__":
    main()
