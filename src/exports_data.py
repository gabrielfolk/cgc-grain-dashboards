"""Build dashboard/exports/data.json for the Exports: CGC vs StatCan page, month by month.

Two monthly counts of the same exports:
    CGC      Exports of Canadian grain from licensed facilities (monthly open data): port terminal exports, country
             elevator shipments straight to export, and container exports (from licensed and unlicensed
             facilities, counted from Aug 2015), by grain, grade and destination country.
    StatCan  Canadian International Merchandise Trade, customs basis, total exports (domestic exports plus
             re-exports), HS8 by destination country, from the CIMT web application's bulk files. The same
             source as StatCan's supply and disposition exports: crop-year sums agree with 32-10-0013 within
             about 1%.

    gap = (StatCan − CGC) ÷ StatCan    the share of exports CGC's monthly report does not see

split by destination: to the United States (where trucks and rail go) and elsewhere.

The page starts with the 2015-16 crop year, the first with CGC's container exports. Crops are matched as below
(HS = the customs codes). CGC grain of US or other foreign origin is left out; "Canadian and imported origin"
lots (CIO) are kept, as customs counts them as exports too. Dry beans are left out: CGC's "Beans" ran above
customs' total for every dry-bean code from 2024-25 on, and what CGC includes in it is not documented.

Run after src/external.py has cached both sources:
    python src/exports_data.py
"""

from __future__ import annotations

import datetime as dt
import json
from pathlib import Path

import numpy as np
import pandas as pd

import external
import inputs
from grain_data import GRAINS

ROOT = Path(__file__).resolve().parent.parent
OUT_PATH = ROOT / "dashboard" / "exports" / "data.json"
FIRST = pd.Timestamp(2015, 8, 1)  # CGC's monthly report counts container exports from Aug 2015
YEARS_BACK = 5

# page crop -> (customs HS6 codes, CGC grain names)
CROPS = {
    "wheat": (["100191", "100199"], ["Wheat"]),
    "canola": (["120510", "120590"], ["Canola"]),
    "durum": (["100111", "100119"], ["Amber Durum", "CIO ADurum"]),
    "barley": (["100310", "100390"], ["Barley"]),
    "peas": (["071310"], ["Peas", "Split Peas", "CIO Peas"]),
    "lentils": (["071340"], ["Lentil", "CIO Lentil"]),
    "oats": (["100410", "100490"], ["Oat"]),
    "soybeans": (["120110", "120190"], ["Soybeans"]),
    "corn": (["100510", "100590"], ["Corn"]),
    "flaxseed": (["120400"], ["Flaxseed"]),
    "rye": (["100210", "100290"], ["Rye"]),
    "canaryseed": (["100830"], ["Canaryseed"]),
    "chickpeas": (["071320"], ["Chick Peas"]),
    "mustard": (["120750"], ["Mustard Seed"]),
}
CGC_EXITS = {"TERMINALS": "terminals", "PRIMARY": "elevators", "CONTAINER": "containers"}
# CGC destination names that differ from the customs country list (matched on letters only otherwise).
# Not matched, so shown as CGC only: "West Africa" and "Not Specified" (regions, not countries), and "Congo"
# (customs has both Congos and CGC does not say which).
CGC_COUNTRY_ALIASES = {
    "Cape Verde": "CV", "China P. R.": "CN", "China P.R.": "CN", "Czech Republic": "CZ", "Ivory Coast": "CI",
    "Republic of Korea": "KR", "South Korea": "KR", "Russia": "RU", "St. Lucia": "LC", "Swaziland": "SZ",
    "Tanzania": "TZ", "United States": "US",
}
# shorter names for the page than the customs list's formal ones
SHORT_NAMES = {"US": "United States", "KR": "South Korea", "KP": "North Korea", "TZ": "Tanzania", "RU": "Russia",
               "IR": "Iran", "VE": "Venezuela", "SY": "Syria", "CD": "Congo (DRC)", "CG": "Congo (Republic)",
               "TW": "Taiwan", "VN": "Vietnam", "BO": "Bolivia", "MD": "Moldova", "LA": "Laos"}
MIN_DEST_KT = 0.05  # destinations below this in both sources and both years are left out of a period


def _norm(s: str) -> str:
    import unicodedata
    return "".join(ch for ch in unicodedata.normalize("NFKD", s).encode("ascii", "ignore").decode().lower() if ch.isalpha())


def country_codes(cgc_names, cimt_names: dict) -> dict:
    """CGC destination name -> customs country code, or None when it has no single match."""
    by_name = {_norm(n): k for k, n in cimt_names.items()}
    return {n: CGC_COUNTRY_ALIASES.get(n.strip()) or by_name.get(_norm(n)) for n in cgc_names}


def destinations(sc: pd.DataFrame, cg: pd.DataFrame, both: pd.Timestamp, names: dict) -> tuple[dict, list]:
    """Exports by destination country, per crop and period: {crop: {period: [[name, code, sc, cgc, sc_ly, cgc_ly]]}}
    (kt), where a period is "12m" (the 12 months to `both`, against the 12 before) or a crop year ("2025-26": the
    full year, or for the current one August to `both`, against the same months a year earlier). Customs rows
    carry the country code; CGC destinations with no customs match carry their own name and no code."""
    first_cy, last_cy = FIRST.year, crop_year_of(both)
    periods = {"12m": (both - pd.DateOffset(months=11), both)}
    for y in range(first_cy, last_cy + 1):
        periods[f"{y}-{str(y + 1)[2:]}"] = (pd.Timestamp(y, 8, 1), min(pd.Timestamp(y + 1, 7, 1), both))
    sc_k = sc.groupby(["crop", "month", "country"])["tonnes"].sum() / 1000
    cg_k = cg.groupby(["crop", "month", "dest"])["Ktonnes"].sum()
    out = {k: {} for k in CROPS}
    for name, (a, b) in periods.items():
        la, lb = a - pd.DateOffset(years=1), b - pd.DateOffset(years=1)
        def window(s, lo, hi):
            m = s.index.get_level_values("month")
            return s[(m >= lo) & (m <= hi)].groupby(level=[0, 2]).sum()
        parts = [window(sc_k, a, b), window(cg_k, a, b), window(sc_k, la, lb) if la >= FIRST else None,
                 window(cg_k, la, lb) if la >= FIRST else None]
        frame = pd.concat({i: p for i, p in enumerate(parts) if p is not None}, axis=1)
        for k in CROPS:
            if k not in frame.index.get_level_values(0):
                continue
            f = frame.loc[k]
            rows = []
            for dest, r in f.iterrows():
                v = [None if (i not in r.index or pd.isna(r.get(i))) else round(float(r[i]), 1) for i in range(4)]
                if max((x or 0) for x in v) < MIN_DEST_KT:
                    continue
                code = dest if dest in names else None
                label = SHORT_NAMES.get(dest, names.get(dest, dest)) if code else f"{dest} (CGC only)"
                if code is None:
                    v[0] = v[2] = None  # no customs figure for a CGC-only destination
                rows.append([label, code, *v])
            rows.sort(key=lambda r: -max(r[2] or 0, r[3] or 0))
            out[k][name] = rows
    return out, list(periods)


def ym(t: pd.Timestamp) -> str:
    return f"{t:%Y-%m}"


def crop_year_of(t: pd.Timestamp) -> int:
    return t.year if t.month >= 8 else t.year - 1


def monthly() -> tuple:
    """{crop: {series: [kt per month]}} for months FIRST .. the later source's latest month (None past a
    source's own latest month), the month list, each source's latest month, and exports by destination
    country (see destinations()) with its period names."""
    sc = external.cimt_exports()
    cg = external.cgc_monthly_exports()
    sc_last, cg_last = sc["month"].max(), cg["month"].max()
    months = list(pd.date_range(FIRST, max(sc_last, cg_last), freq="MS"))
    hs_crop = {h: k for k, (hs, _) in CROPS.items() for h in hs}
    grain_crop = {g: k for k, (_, gs) in CROPS.items() for g in gs}
    sc = sc.assign(crop=sc["hs8"].str[:6].map(hs_crop), us=sc["country"] == "US").dropna(subset=["crop"])
    names = external.cimt_countries()
    codes = country_codes(cg["Destination"].unique(), names)
    cg = cg.assign(crop=cg["Grain"].map(grain_crop), us=cg["Destination"].str.strip() == "United States",
                   exit=cg["Elevator"].map(CGC_EXITS),
                   dest=[codes[n] or n.strip() for n in cg["Destination"]]).dropna(subset=["crop"])
    unknown = set(cg["Elevator"]) - set(CGC_EXITS)
    if unknown:
        raise ValueError(f"CGC monthly exports: unknown exit types {unknown}")

    def series(df: pd.DataFrame, value: str, scale: float, last: pd.Timestamp) -> dict:
        s = (df.groupby(["crop", "month"])[value].sum() / scale)
        return {k: [None if m > last else round(float(s.get((k, m), 0.0)), 2) for m in months] for k in CROPS}

    out = {k: {} for k in CROPS}
    parts = {
        "sc": series(sc, "tonnes", 1000, sc_last), "sc_us": series(sc[sc["us"]], "tonnes", 1000, sc_last),
        "cgc": series(cg, "Ktonnes", 1, cg_last), "cgc_us": series(cg[cg["us"]], "Ktonnes", 1, cg_last),
        **{f"cgc_{v}": series(cg[cg["exit"] == v], "Ktonnes", 1, cg_last) for v in CGC_EXITS.values()},
    }
    for name, by_crop in parts.items():
        for k, v in by_crop.items():
            out[k][name] = v
    dest, periods = destinations(sc, cg, min(sc_last, cg_last), names)
    return out, months, sc_last, cg_last, dest, periods


# ---------------------------------------------------------------- insights (built from the numbers each refresh)

def _kt(v: float) -> str:
    return f"{v / 1e3:.2f} Mt" if abs(v) >= 1000 else f"{v:,.0f} kt"


def _pct(v: float, d: int = 0) -> str:
    return ("+" if v > 0 else "−" if v < 0 else "±") + f"{abs(100 * v):.{d}f}%"


def _month(t: pd.Timestamp) -> str:
    return f"{inputs.MONTHS[t.month - 1]} {t.year}"


def insights(S: dict, months: list, sc_last: pd.Timestamp, cg_last: pd.Timestamp, labels: dict) -> list[dict]:
    idx = {m: i for i, m in enumerate(months)}
    both = min(sc_last, cg_last)
    cy = crop_year_of(both)
    start = pd.Timestamp(cy, 8, 1)

    def total(k: str, name: str, a: pd.Timestamp, b: pd.Timestamp) -> float | None:
        if a < FIRST:
            return None
        v = S[k][name][idx[a]: idx[b] + 1]
        return None if any(x is None for x in v) else sum(v)

    out = []
    # cards 1-3: the 12 months to the latest month both sources have (stable early in a crop year, when a
    # month or two of timing differences would dominate); card 4: crop year to date against the same months
    year_ago = both - pd.DateOffset(months=11)
    span = f"12 months to {_month(both)}"
    cy_span = f"{inputs.MONTHS[7]}–{inputs.MONTHS[both.month - 1]} {cy}-{str(cy + 1)[2:]}" if both != start else _month(both)
    rows = []
    for k in CROPS:
        s, c = total(k, "sc", year_ago, both), total(k, "cgc", year_ago, both)
        su, cu = total(k, "sc_us", year_ago, both), total(k, "cgc_us", year_ago, both)
        ys, yc = total(k, "sc", start, both), total(k, "cgc", start, both)
        hist = []
        for y in range(cy - YEARS_BACK, cy):
            a = pd.Timestamp(y, 8, 1)
            b = a + pd.DateOffset(months=(both.year - start.year) * 12 + both.month - start.month)
            hs, hc = total(k, "sc", a, b), total(k, "cgc", a, b)
            if hs and hc is not None:
                hist.append((hs - hc) / hs)
        rows.append({"k": k, "s": s, "c": c, "su": su, "cu": cu, "ys": ys, "yc": yc, "hist": hist})

    # 1. the most tonnes CGC does not see, crop year to date
    r = max(rows, key=lambda r: r["s"] - r["c"])
    out.append({"kicker": f"Largest gap · {span}", "crop": r["k"],
                "head": f"{labels[r['k']]}: customs counted {_kt(r['s'] - r['c'])} more than CGC",
                "text": f"StatCan {_kt(r['s'])} against CGC {_kt(r['c'])}: "
                        f"{100 * (r['s'] - r['c']) / r['s']:.0f}% of exports outside CGC's monthly count."})

    # 2. the gap by destination, all crops: to the US against everywhere else
    gap = sum(r["s"] - r["c"] for r in rows)
    gap_us = sum(r["su"] - r["cu"] for r in rows)
    other = gap - gap_us
    top = max(rows, key=lambda r: r["su"] - r["cu"])
    us_s, us_c = sum(r["su"] for r in rows), sum(r["cu"] for r in rows)
    out.append({"kicker": f"Where the gap goes · {span}", "crop": top["k"],
                "head": f"To the US, customs counts {_kt(gap_us)} more than CGC" if gap_us >= 0 else
                        f"To the US, CGC counts {_kt(-gap_us)} more than customs",
                "text": f"All crops to the US: customs {_kt(us_s)}, CGC {_kt(us_c)}; grain to the US moves by truck and "
                        f"rail outside the licensed system. Other destinations: "
                        + (f"customs {_kt(other)} above CGC. " if other >= 0 else f"CGC {_kt(-other)} above customs. ")
                        + f"Largest US gap: {labels[top['k']].lower()}, {_kt(top['su'] - top['cu'])}."})

    # 3. the big crops: how close the two counts are
    big = sorted([r for r in rows if r["s"] >= 300], key=lambda r: -r["s"])
    if big:
        close = [r for r in big if abs(r["s"] - r["c"]) / r["s"] <= 0.05]
        out.append({"kicker": f"Big crops · {span}", "crop": big[0]["k"],
                    "head": f"{len(close)} of {len(big)} crops over 300 kt agree within 5%",
                    "text": ", ".join(f"{labels[r['k']]} {_pct((r['s'] - r['c']) / r['s'], 1)}" for r in big)
                            + " (customs above CGC, as a share of customs)."})

    # 4. a gap outside its own range of the previous years, same months
    best = None
    for r in rows:
        if len(r["hist"]) < YEARS_BACK or not r["ys"] or r["ys"] < 20:
            continue
        g, lo, hi, avg = (r["ys"] - r["yc"]) / r["ys"], min(r["hist"]), max(r["hist"]), float(np.mean(r["hist"]))
        if (g > hi or g < lo) and (best is None or abs(g - avg) > best[0]):
            best = (abs(g - avg), r, g, lo, hi, avg)
    if best:
        _, r, g, lo, hi, avg = best
        out.append({"kicker": f"Outside its range · {cy_span}", "crop": r["k"],
                    "head": f"{labels[r['k']]}: gap {100 * g:.0f}%, {'wider' if g > hi else 'narrower'} than any of "
                            f"the last {YEARS_BACK} years",
                    "text": f"Customs {_kt(r['ys'])}, CGC {_kt(r['yc'])}. Same months, {cy - YEARS_BACK}-{str(cy - YEARS_BACK + 1)[2:]} to {cy - 1}-{str(cy)[2:]}: "
                            f"average {100 * avg:.0f}%, range {100 * lo:.1f}% to {100 * hi:.1f}% (this year {100 * g:.1f}%)."})

    # 5. customs' month ahead of CGC's report
    if sc_last > cg_last:
        i, ly = idx[sc_last], idx.get(sc_last - pd.DateOffset(years=1))
        tops = sorted(CROPS, key=lambda k: -(S[k]["sc"][i] or 0))[:4]
        parts = [f"{labels[k]} {_kt(S[k]['sc'][i])}" + (f" ({_pct(S[k]['sc'][i] / S[k]['sc'][ly] - 1)} y/y)"
                 if ly is not None and S[k]["sc"][ly] else "") for k in tops]
        out.append({"kicker": f"Customs, {_month(sc_last)} · ahead of CGC's report", "crop": tops[0],
                    "head": f"{_month(sc_last)} customs exports: {_kt(sum(S[k]['sc'][i] or 0 for k in CROPS))} across these crops",
                    "text": "; ".join(parts) + f". CGC's monthly report runs to {_month(cg_last)}."})
    return out


# ---------------------------------------------------------------- page data

def main() -> None:
    S, months, sc_last, cg_last, dest, periods = monthly()
    labels = {k: GRAINS[k]["title"].removesuffix(" Pipeline") for k in CROPS}
    data = {
        "meta": {
            "generated": dt.date.today().isoformat(),
            "crops": [{"key": k, "label": labels[k], "hs": CROPS[k][0], "cgc": CROPS[k][1]} for k in CROPS],
            "months": [ym(m) for m in months],
            "statcan_last": ym(sc_last), "cgc_last": ym(cg_last),
            "years_back": YEARS_BACK,
            "inputs": [f"CGC Exports of Canadian grain from licensed facilities, monthly, to {_month(cg_last)}",
                       f"StatCan Canadian International Merchandise Trade, customs-based total exports, to {_month(sc_last)}"],
        },
        "series": S,
        "destinations": dest,
        "dest_periods": periods,
        "insights": insights(S, months, sc_last, cg_last, labels),
    }
    OUT_PATH.parent.mkdir(parents=True, exist_ok=True)
    text = json.dumps(data, separators=(",", ":"), allow_nan=False)
    OUT_PATH.write_text(text)
    print(f"Wrote {OUT_PATH.relative_to(ROOT)} ({len(text) / 1e3:.0f} KB): {ym(months[0])} to {ym(months[-1])}; "
          f"StatCan to {ym(sc_last)}, CGC to {ym(cg_last)}")


if __name__ == "__main__":
    main()
