"""External data: StatCan tables, Yahoo Finance futures and FX, CGC harvest-quality pages.

Everything is downloaded once and cached under data/raw/external/. Scripts read the cache;
`--refresh` re-downloads it.

Canola forecast (src/canola_forecast.py). Everything here is looked up "as of" a date, so a
backtest only sees what had been published by then:
    production_known(harvest_year, as_of)  canola production expected at that date (t)
    prices_as_of(as_of)                    price features at that date
Sources:
    StatCan 32-10-0359  area, yield and production by crop year
    StatCan 32-10-0077  monthly farm price, canola, Saskatchewan (CAD/t)
    reference/statcan_canola_vintages.csv  StatCan's in-season production estimates as released
    Yahoo Finance weekly closes: ZL=F soybean oil (US cents/lb), ZM=F soybean meal (USD/short ton),
                                 ZS=F soybeans (US cents/bu), CAD=X (CAD per USD)
There is no free history for ICE canola futures, so canola's own price comes from StatCan's
farm price. That series is published about two months after the month ends, so it is lagged
to its approximate release date.

Other pages:
    statcan(table)          any StatCan table by id (feed page, margins, crop pages)
    yahoo_weekly(symbol)    any Yahoo Finance weekly series (feed page: ZC=F CBOT corn)
    western_production()    production summed over the western provinces (crop pages)
    cgc_grade_distribution  CGC harvest-sample grades for CWRS and CWAD (not used on a page yet)
    open_csv(name)          other open-data CSVs (feed model), cached like the StatCan tables:
                              aafc_red_meat  AAFC weekly federally inspected red meat slaughter, by class
                              aafc_poultry   AAFC weekly poultry slaughter, by region (head, eviscerated weight)
                              ers_cattle     USDA ERS monthly US cattle trade, by country and class
    cgc_monthly_exports()   CGC monthly exports from licensed facilities, by grain, grade, exit and destination
    cimt_exports()          StatCan monthly customs-based exports at HS8 by destination (grain codes only)

    python src/external.py --refresh   # re-download every cached StatCan table and Yahoo series
    python src/external.py --markets   # re-download the Yahoo series only (quick; for the weekly refresh)
"""

from __future__ import annotations

import argparse
import datetime as dt
import io
import json
import re
import zipfile
from functools import lru_cache
from pathlib import Path

import numpy as np
import pandas as pd
import requests

ROOT = Path(__file__).resolve().parent.parent
RAW = ROOT / "data" / "raw" / "external"
VINTAGES = ROOT / "reference" / "statcan_canola_vintages.csv"
UA = {"User-Agent": "Mozilla/5.0"}

STATCAN_TABLES = {"production": "32100359", "prices": "32100077"}
OPEN_CSV = {
    "aafc_red_meat": "https://od-do.agr.gc.ca/WeeklyRedMeatSlaughter_AbattageAnimauxViandeRougeHebdomadaire.csv",
    "aafc_poultry": "https://od-do.agr.gc.ca/WeeklyPoultrySlaughter_AbattageVolailleHebdomadaire.csv",
    "ers_cattle": "https://www.ers.usda.gov/media/29545/cattle-monthly-us-trade-head.csv",
}
YAHOO = {"soyoil": "ZL=F", "soymeal": "ZM=F", "soybeans": "ZS=F", "usdcad": "CAD=X"}
DECEMBER_RELEASE = (12, 4)      # StatCan's November survey, published in early December
FARM_PRICE_LAG_DAYS = 52        # month M's farm price is usable ~52 days after month end
LB_PER_T = 2204.62
BU_SOY_PER_T = 36.744
SHORT_TON_PER_T = 1.10231


def _statcan_csv(table: str, refresh: bool) -> pd.DataFrame:
    path = RAW / f"{table}.csv"
    if refresh or not path.exists():
        RAW.mkdir(parents=True, exist_ok=True)
        meta = requests.get(f"https://www150.statcan.gc.ca/t1/wds/rest/getFullTableDownloadCSV/{table}/en", timeout=60).json()
        resp = requests.get(meta["object"], timeout=300)
        z = zipfile.ZipFile(io.BytesIO(resp.content))
        path.write_bytes(z.read(f"{table}.csv"))
        released = _record_release(table)
        built = resp.headers.get("Last-Modified")
        if released and built and pd.Timestamp(released).date() > pd.to_datetime(built).date():
            _patch_from_vectors(table, path, built)
    return pd.read_csv(path, low_memory=False)


VECTOR_BATCH = 300


def _patch_from_vectors(table: str, path: Path, built: str) -> None:
    """StatCan rebuilds a table's full CSV zip some hours after a release (32-10-0359 on 2026-12-04: the
    November production estimates were out at 8:30 but the zip was still the Oct 9 build). When the zip
    is older than the table's release, take the latest three periods of every series active in the last
    two periods from the per-series API and write them over the cached CSV, adding a period it lacks."""
    d = pd.read_csv(path, low_memory=False, dtype={"REF_DATE": str})
    refs = sorted(d["REF_DATE"].unique())
    active = d.loc[d["REF_DATE"].isin(refs[-2:]), "VECTOR"].dropna().unique()
    fmt = {4: lambda r: r[:4], 7: lambda r: r[:7]}.get(len(refs[-1]), lambda r: r[:10])
    points = []
    for i in range(0, len(active), VECTOR_BATCH):
        ids = [int(v[1:]) for v in active[i:i + VECTOR_BATCH]]
        r = requests.post("https://www150.statcan.gc.ca/t1/wds/rest/getDataFromVectorsAndLatestNPeriods",
                          json=[{"vectorId": v, "latestN": 3} for v in ids], timeout=300)
        for o in r.json():
            if o.get("status") == "SUCCESS":
                points += [(f"v{o['object']['vectorId']}", fmt(p["refPer"]), p["value"])
                           for p in o["object"]["vectorDataPoint"] if p.get("releaseTime")]
    if not points:
        print(f"WARNING: StatCan {table}: the download is the {built} build, older than the table's release, "
              "and the per-series API returned nothing; the cache has the old data")
        return
    new = pd.DataFrame(points, columns=["VECTOR", "REF_DATE", "v"]).drop_duplicates(["VECTOR", "REF_DATE"], keep="last")
    key = ["VECTOR", "REF_DATE"]
    d = d.merge(new, on=key, how="left", indicator=True)
    hit = d["_merge"] == "both"
    d.loc[hit, "VALUE"] = d.loc[hit, "v"]
    d.loc[hit, "STATUS"] = np.where(d.loc[hit, "v"].isna(), "..", None)
    d = d.drop(columns=["v", "_merge"])
    missing = new.merge(d[key], on=key, how="left", indicator=True).query("_merge == 'left_only'")
    if len(missing):  # a period the old zip did not have: copy each series' latest row
        tmpl = d.sort_values("REF_DATE").drop_duplicates("VECTOR", keep="last").set_index("VECTOR")
        add = tmpl.loc[missing["VECTOR"]].reset_index()
        add["REF_DATE"], add["VALUE"] = missing["REF_DATE"].values, missing["v"].values
        add["STATUS"] = np.where(add["VALUE"].isna(), "..", None)
        d = pd.concat([d, add], ignore_index=True)
    d.to_csv(path, index=False)
    print(f"WARNING: StatCan {table}: the full-table download was still the {built} build after the table's "
          f"release; {int(hit.sum()) + len(missing)} values in the latest periods were taken from the per-series API")


RELEASES = RAW / "statcan_releases.json"  # {table: date StatCan last updated it, as of our download}


def _record_release(table: str) -> str | None:
    """Ask StatCan when it last updated a table (getCubeMetadata releaseTime) and save it. None if the call fails."""
    try:
        r = requests.post("https://www150.statcan.gc.ca/t1/wds/rest/getCubeMetadata",
                          json=[{"productId": int(table)}], timeout=60)
        released = r.json()[0]["object"]["releaseTime"][:10]
    except (requests.RequestException, ValueError, KeyError, IndexError, TypeError):
        return None
    rel = json.loads(RELEASES.read_text()) if RELEASES.exists() else {}
    rel[table] = released
    RELEASES.write_text(json.dumps(rel, indent=1, sort_keys=True))
    return released


def statcan_released(table: str) -> str | None:
    """Date (YYYY-MM-DD) StatCan last updated a cached table, as of the download. A table's date moves with any
    update to it, including releases about other series in the same table."""
    rel = json.loads(RELEASES.read_text()) if RELEASES.exists() else {}
    return rel.get(table) or _record_release(table)  # tables cached before dates were recorded


def _yahoo_weekly(symbol: str, refresh: bool) -> pd.Series:
    path = RAW / f"yahoo_{symbol.replace('=', '_')}.json"
    if refresh or not path.exists():
        RAW.mkdir(parents=True, exist_ok=True)
        url = f"https://query1.finance.yahoo.com/v8/finance/chart/{symbol}?period1=1356998400&period2={int(dt.datetime.now().timestamp())}&interval=1wk"
        text = requests.get(url, headers=UA, timeout=60).text
        try:  # Yahoo answers a refused or rate-limited request with an error page or empty result
            ok = bool(json.loads(text)["chart"]["result"][0]["timestamp"])
        except (ValueError, KeyError, IndexError, TypeError):
            ok = False
        if not ok:
            if not path.exists():
                raise RuntimeError(f"Yahoo {symbol}: no data returned and nothing cached")
            print(f"WARNING: Yahoo {symbol}: no data returned, keeping the cached series")
        else:
            path.write_text(text)
    res = json.loads(path.read_text())["chart"]["result"][0]
    s = pd.Series(res["indicators"]["quote"][0]["close"], index=pd.to_datetime(res["timestamp"], unit="s").normalize())
    return s.dropna()


@lru_cache(maxsize=None)
def load(refresh: bool = False) -> dict:
    prod = _statcan_csv(STATCAN_TABLES["production"], refresh)
    canola = prod[(prod["GEO"] == "Canada") & prod["Type of crop"].str.startswith("Canola")]
    table = canola.pivot_table(index="REF_DATE", columns="Harvest disposition", values="VALUE", aggfunc="first")
    crop = pd.DataFrame({
        "production_t": table["Production (metric tonnes)"],
        "seeded_ha": table["Seeded area (hectares)"],
        "yield_kg_ha": table["Average yield (kilograms per hectare)"],
    })

    prices = _statcan_csv(STATCAN_TABLES["prices"], refresh)
    sk = prices[(prices["GEO"] == "Saskatchewan") & prices["Farm products"].str.startswith("Canola")]
    month_end = pd.to_datetime(sk["REF_DATE"]) + pd.offsets.MonthEnd(0)
    farm = pd.Series(sk["VALUE"].to_numpy(), index=month_end + pd.Timedelta(days=FARM_PRICE_LAG_DAYS)).sort_index()

    vint = pd.read_csv(VINTAGES, parse_dates=["released"])
    markets = pd.DataFrame({k: _yahoo_weekly(sym, refresh) for k, sym in YAHOO.items()}).sort_index().ffill()
    return {"crop": crop, "farm_price": farm, "vintages": vint, "markets": markets}


WESTERN = ["Manitoba", "Saskatchewan", "Alberta", "British Columbia"]


def western_production() -> pd.DataFrame:
    """Production (t) by StatCan crop name and harvest year, summed over the western provinces
    (the region CGC's weekly data covers). The latest year is StatCan's latest estimate."""
    prod = _statcan_csv(STATCAN_TABLES["production"], refresh=False)
    p = prod[(prod["Harvest disposition"] == "Production (metric tonnes)") & prod["GEO"].isin(WESTERN)]
    return p.pivot_table(index="REF_DATE", columns="Type of crop", values="VALUE", aggfunc="sum")


def production_known(harvest_year: int, as_of: pd.Timestamp) -> tuple[float, str]:
    """Canola production (t) StatCan had published for a harvest by `as_of`.

    From early December: the final table value (the November survey is within a few
    percent of the final revision, so this is a small look-ahead). Before that: the latest
    in-season estimate released by then. Before any estimate: seeded area x the average
    yield of the previous five harvests.
    """
    d = load()
    if as_of >= pd.Timestamp(harvest_year, *DECEMBER_RELEASE) and harvest_year in d["crop"].index:
        return float(d["crop"].loc[harvest_year, "production_t"]), "November survey"
    v = d["vintages"]
    v = v[(v["harvest_year"] == harvest_year) & (v["released"] <= as_of)]
    if len(v):
        row = v.sort_values("released").iloc[-1]
        return float(row["production_mt"]) * 1e6, row["release"]
    crop = d["crop"]
    prior_yield = crop.loc[harvest_year - 5:harvest_year - 1, "yield_kg_ha"].mean()
    return float(crop.loc[harvest_year, "seeded_ha"] * prior_yield / 1000), "area x trend yield"


def estimate_released(harvest_year: int, release: str) -> str | None:
    """Release date (YYYY-MM-DD) of a named canola estimate, e.g. "August model-based" or "November survey":
    the in-season vintages file, else the production estimates archive (which src/production_data.py adds each
    new release to, so the weekly refresh runs it first). None for "area x trend yield" or an unknown release."""
    v = load()["vintages"]
    v = v[(v["harvest_year"] == harvest_year) & (v["release"] == release)]
    if len(v):
        return v["released"].max().date().isoformat()
    path = ROOT / "reference" / "statcan_production_estimates.csv"
    if not path.exists():
        return None
    a = pd.read_csv(path)
    a = a[(a["harvest_year"] == harvest_year) & (a["release"] == release) & (a["geo"] == "Canada")
          & (a["crop"] == "Canola (rapeseed)")]
    return str(a["released"].max()) if len(a) else None


def prices_as_of(as_of: pd.Timestamp) -> dict:
    """Price features using only data published by `as_of`."""
    d = load()
    m = d["markets"].loc[:as_of]
    if len(m) < 60:
        return {}
    last, ago4, ago13 = m.iloc[-1], m.iloc[-5], m.iloc[-14]
    year = m.iloc[-157:]  # ~3 years for "normal" levels
    usd_t = lambda r: pd.Series({
        "oil": r["soyoil"] / 100 * LB_PER_T,
        "meal": r["soymeal"] * SHORT_TON_PER_T,
        "soy": r["soybeans"] / 100 * BU_SOY_PER_T,
    })
    now = usd_t(last)
    # soybean crush oil share: value of the oil in a bushel over oil + meal (11 lb oil, 44 lb meal)
    oil_share = lambda r: (r["soyoil"] / 100 * 11) / (r["soyoil"] / 100 * 11 + r["soymeal"] / 2000 * 44)
    farm = d["farm_price"].loc[:as_of]
    canola = float(farm.iloc[-1]) if len(farm) else np.nan
    # canola crush margin proxy (CAD/t seed): 43% oil at soyoil value, 57% meal at 75% of soymeal value
    product = lambda r: (0.43 * r["soyoil"] / 100 * LB_PER_T + 0.57 * 0.75 * r["soymeal"] * SHORT_TON_PER_T) * r["usdcad"]
    margin = product(last) - canola
    margin_hist = year.apply(product, axis=1) - farm.reindex(year.index, method="ffill").to_numpy()
    return {
        "soyoil_ret13": float(np.log(last["soyoil"] / ago13["soyoil"])),
        "oil_share": float(oil_share(last)),
        "oil_share_chg13": float(oil_share(last) - oil_share(ago13)),
        "fx_ret4": float(np.log(last["usdcad"] / ago4["usdcad"])),
        "canola_vs_soy": float(np.log(canola / (now["soy"] * last["usdcad"]))),
        "margin_vs_3y": float((margin - np.nanmean(margin_hist)) / (np.nanstd(margin_hist) or 1)),
        "canola_price": canola,
        "margin_proxy": float(margin),
    }


# ---------------------------------------------------------------- feed grains page

@lru_cache(maxsize=None)
def statcan_latest(table: str) -> str:
    """The latest REF_DATE in a cached table (downloaded first if it is not cached yet)."""
    if not (RAW / f"{table}.csv").exists():
        _statcan_csv(table, refresh=False)
    return str(pd.read_csv(RAW / f"{table}.csv", usecols=["REF_DATE"])["REF_DATE"].astype(str).max())


@lru_cache(maxsize=None)
def production_year() -> int:
    """The latest harvest with a production estimate in 32-10-0359. Not the table's latest year: from the
    November survey on, it also holds the next harvest's fall-seeded winter wheat and rye area."""
    p = _statcan_csv(STATCAN_TABLES["production"], refresh=False)
    p = p[(p["Harvest disposition"] == "Production (metric tonnes)") & p["VALUE"].notna()]
    return int(p["REF_DATE"].astype(str).str[:4].astype(int).max())


def statcan(table: str, refresh: bool = False) -> pd.DataFrame:
    """Any StatCan table by id (e.g. "32100013"), downloaded once and cached."""
    return _statcan_csv(table, refresh)


def yahoo_weekly(symbol: str, refresh: bool = False) -> pd.Series:
    """Weekly closes for a Yahoo Finance symbol (e.g. "ZC=F" CBOT corn, US cents/bu)."""
    return _yahoo_weekly(symbol, refresh)


CGC_QUALITY = "https://www.grainscanada.gc.ca/en/grain-research/export-quality/cereals/wheat/western"
CGC_CLASSES = {"cwrs": "canada-western-red-spring", "cwad": "canada-western-amber-durum"}


def open_csv(name: str, refresh: bool = False) -> pd.DataFrame:
    """One of the OPEN_CSV files, downloaded once and cached as data/raw/external/<name>.csv.
    On refresh, a failed download keeps the cached copy (with a WARNING, which the weekly refresh
    puts in its summary), so one source being down doesn't stop the refresh; with no cached copy
    it still fails."""
    path = RAW / f"{name}.csv"
    if refresh or not path.exists():
        try:
            r = requests.get(OPEN_CSV[name], headers=UA, timeout=120)
            r.raise_for_status()
            path.write_bytes(r.content)
        except requests.RequestException as e:
            if not path.exists():
                raise
            age = (dt.datetime.now() - dt.datetime.fromtimestamp(path.stat().st_mtime)).days
            print(f"WARNING: {name}: download failed ({e}); using the cached copy from {age} days ago")
    return pd.read_csv(path, encoding="utf-8-sig")


CGC_MONTHLY_EXPORTS = ("https://www.canada.ca/content/dam/cgc-ccg/documents/statistiques-statistics/"
                       "exports-grain-licensed-facilities/exports-grain-licensed-facilities.csv")
CIMT_ZIP = "https://www150.statcan.gc.ca/n1/pub/71-607-x/2021004/zip/CIMT-CICM_Tot_Exp_{year}.zip"
# HS6 codes kept from StatCan's customs exports: cereals, oilseeds and pulses the exports page compares
CIMT_HS6 = {
    "100111", "100119", "100191", "100199", "100210", "100290", "100310", "100390", "100410", "100490",
    "100510", "100590", "100830", "120110", "120190", "120400", "120510", "120590", "120750",
    "071310", "071320", "071331", "071332", "071333", "071334", "071335", "071339", "071340", "071350",
}
CIMT_FIRST_YEAR = 2013


def cgc_monthly_exports(refresh: bool = False) -> pd.DataFrame:
    """CGC's monthly Exports of Canadian grain from licensed facilities (open data, Jan 2013 on): one row per
    month, grain, grade, exit (TERMINALS by port, PRIMARY = country elevators direct, CONTAINER = container
    loaders, licensed or not) and destination country, in thousand tonnes. Revised in place by CGC, so it is
    re-downloaded on refresh; a failed download keeps the cached copy (with a WARNING)."""
    path = RAW / "cgc_monthly_exports.csv"
    if refresh or not path.exists():
        try:
            r = requests.get(CGC_MONTHLY_EXPORTS, headers=UA, timeout=120)
            r.raise_for_status()
            if not r.content.startswith(b"Year,Month"):
                raise ValueError("not the expected CSV (CGC may have moved the file)")
            RAW.mkdir(parents=True, exist_ok=True)
            path.write_bytes(r.content)
        except (requests.RequestException, ValueError) as e:
            if not path.exists():
                raise
            print(f"WARNING: CGC monthly exports: download failed ({e}); using the cached copy")
    d = pd.read_csv(path, encoding="latin-1")
    d["month"] = pd.to_datetime(d["Year"].astype(str) + " " + d["Month"].str.strip(), format="%Y %B")
    return d


def _cimt_year(year: int) -> pd.DataFrame:
    """One calendar year of StatCan's customs-based total exports (domestic exports plus re-exports) at HS8, by
    destination country, for the CIMT_HS6 codes: ym, hs8, country, tonnes, value (C$)."""
    r = requests.get(CIMT_ZIP.format(year=year), headers=UA, timeout=300)
    r.raise_for_status()
    z = zipfile.ZipFile(io.BytesIO(r.content))
    name = next(n for n in z.namelist() if "ODPFN017" in n)  # HS8 by country (ODPFN019 is HS6, 021 HS2)
    # the country code list that comes with each year's file from 2019 (fixed width: code, number, valid from,
    # valid to, names); the latest year's list is kept
    cty = next((n for n in z.namelist() if "CtyDesc" in n), None)
    rows = []
    for line in (z.read(cty).decode("latin-1").splitlines() if cty else []):
        m = re.match(r"^(\S{2})\s+\d+\s+\d{6}\s+(\d{6})\s+(.*?)\s{2,}", line)
        if m:
            rows.append(m.groups())
    if rows:
        names = pd.DataFrame(rows, columns=["code", "end", "name"]).sort_values("end").drop_duplicates("code", keep="last")
        (RAW / "cimt").mkdir(parents=True, exist_ok=True)
        names[["code", "name"]].to_csv(RAW / "cimt" / "countries.csv", index=False)
    d = pd.read_csv(z.open(name), dtype=str)
    d.columns = ["ym", "hs8", "country", "state", "value", "qty", "uom"]
    d = d[d["hs8"].str[:6].isin(CIMT_HS6)].copy()
    qty = pd.to_numeric(d["qty"])
    d["tonnes"] = np.where(d["uom"] == "KGM", qty / 1000, np.where(d["uom"] == "TNE", qty, np.nan))
    if d["tonnes"].isna().any():
        raise ValueError(f"CIMT {year}: unexpected units {sorted(d.loc[d['tonnes'].isna(), 'uom'].unique())}")
    d["value"] = pd.to_numeric(d["value"])
    return d.groupby(["ym", "hs8", "country"], as_index=False)[["tonnes", "value"]].sum()


def cimt_exports(refresh: bool = False) -> pd.DataFrame:
    """StatCan's monthly customs-based exports (Canadian International Merchandise Trade, bulk CSV from the
    CIMT web application, 71-607-X) for the grain HS codes, Jan 2013 to the latest month. Each calendar year
    is one zip, cached as data/raw/external/cimt/<year>.csv; on refresh the current and previous years are
    re-downloaded (StatCan revises them), and data/raw/external/cimt_grain_exports.csv is rewritten (the file
    the weekly refresh watches for changes). A failed download keeps the cached year (with a WARNING)."""
    folder = RAW / "cimt"
    folder.mkdir(parents=True, exist_ok=True)
    this = dt.date.today().year
    for y in range(CIMT_FIRST_YEAR, this + 1):
        p = folder / f"{y}.csv"
        if p.exists() and not (refresh and y >= this - 1) and (folder / "countries.csv").exists():
            continue
        try:
            _cimt_year(y).to_csv(p, index=False)
        except (requests.RequestException, zipfile.BadZipFile, StopIteration, ValueError) as e:
            if y == this and not p.exists():
                continue  # the new year's file may not be out yet
            if not p.exists():
                raise
            print(f"WARNING: CIMT {y}: download failed ({e}); using the cached copy")
    parts = [pd.read_csv(p, dtype={"ym": str, "hs8": str}) for p in sorted(folder.glob("[0-9]*.csv"))]
    d = pd.concat(parts, ignore_index=True).sort_values(["ym", "hs8", "country"])
    combined = RAW / "cimt_grain_exports.csv"
    text = d.to_csv(index=False)
    if not combined.exists() or combined.read_text() != text:
        combined.write_text(text)
    d["month"] = pd.to_datetime(d["ym"], format="%Y%m")
    return d


def cimt_countries() -> dict[str, str]:
    """CIMT country code (ISO 3166 alpha-2, plus StatCan's own for unknown and high seas) -> English name,
    from the code list cached with the latest year's file."""
    path = RAW / "cimt" / "countries.csv"
    if not path.exists():
        cimt_exports()
    d = pd.read_csv(path, keep_default_na=False)  # "NA" is Namibia
    return dict(zip(d["code"], d["name"]))


def cgc_grade_distribution(cls: str, years: range, refresh: bool = False) -> pd.DataFrame:
    """Share of CGC Harvest Sample Program samples by grade, per harvest year.

    From CGC's annual "degrading factors" pages (Canada Western Red Spring and Canada
    Western Amber Durum). Returns rows (year, grade, pct, samples). Years without a
    page (or with CGC's soft-404 page) are skipped.
    """
    cache = RAW / "cgc_quality"
    cache.mkdir(parents=True, exist_ok=True)
    rows = []
    for year in years:
        path = cache / f"{cls}_{year}.html"
        if refresh or not path.exists():
            try:
                r = requests.get(f"{CGC_QUALITY}/{year}/{CGC_CLASSES[cls]}/degrading-factors.html", headers=UA, timeout=60)
                path.write_text(r.text if r.ok else "")
            except requests.RequestException:
                continue
        html = path.read_text()
        if "% of total" not in html:
            continue
        table = next(t for t in pd.read_html(io.StringIO(html)) if t.iloc[:, 0].astype(str).str.contains("% of total").any())
        table = table.set_index(table.columns[0])
        for grade in table.columns:
            rows.append({"year": year, "grade": str(grade), "pct": float(table.loc["% of total", grade]),
                         "samples": float(table.loc["Number of samples", grade])})
    return pd.DataFrame(rows)


COMTRADE = "https://comtradeapi.un.org/public/v1/preview/C/A/HS"  # free preview: one year per call, rate-limited
COMTRADE_MAX_AGE_DAYS = 30  # annual data: re-download at most monthly


def _comtrade_one(params: dict, alt_qty: bool = False) -> dict | None:
    """One Comtrade preview call (total over modes and customs procedures): {kg, usd}, or None if not published.
    alt_qty: when net weight is missing, use the alternate quantity (kg for HS chapter 23 meals)."""
    import time
    for _ in range(6):
        r = requests.get(COMTRADE, params=params, timeout=60)
        if r.status_code == 429:
            time.sleep(4)
            continue
        r.raise_for_status()
        rows = [x for x in r.json().get("data", []) if x.get("partner2Code") in (0, None)
                and x.get("motCode") in (0, None) and x.get("customsCode") in ("C00", None)]
        kg = (rows[0].get("netWgt") or (rows[0].get("altQty") if alt_qty else None)) if rows else None
        return {"kg": kg, "usd": rows[0]["primaryValue"]} if kg else None
    raise RuntimeError(f"Comtrade: rate-limited ({params})")


def comtrade_canada_us(hs: str, first_year: int, refresh: bool = False) -> dict:
    """Annual trade in one HS code from UN Comtrade, calendar years first_year to last year:
    {year: {"to_us": {kg, usd}, "to_world": {kg, usd}, "us_reported": {kg, usd}}}. Canada's exports to the US
    and to the world (Canada reporting), and US imports from Canada (US reporting, a cross-check).
    Cached in data/raw/external/comtrade_<hs>.json; years not yet published are retried on refresh.
    If a download fails, the cached copy is kept."""
    import time
    path = RAW / f"comtrade_{hs}.json"
    cached = json.loads(path.read_text()) if path.exists() else {}
    age = (dt.datetime.now().timestamp() - path.stat().st_mtime) / 86400 if path.exists() else None
    last = dt.date.today().year - 1
    missing = [y for y in range(first_year, last + 1) if str(y) not in cached or not all(cached[str(y)].values())]
    if not (refresh and (age is None or age > COMTRADE_MAX_AGE_DAYS)) and not missing:
        return {int(y): v for y, v in cached.items()}
    years = range(first_year, last + 1) if refresh and (age is None or age > COMTRADE_MAX_AGE_DAYS) else missing
    out = dict(cached)
    try:
        for y in years:
            rec = {}
            for key, rep, par, flow in (("to_us", "124", "842", "X"), ("to_world", "124", "0", "X"), ("us_reported", "842", "124", "M")):
                rec[key] = _comtrade_one({"reporterCode": rep, "partnerCode": par, "flowCode": flow, "cmdCode": hs, "period": str(y)})
                time.sleep(1.2)
            out[str(y)] = rec
    except (requests.RequestException, RuntimeError, ValueError) as e:
        print(f"WARNING: Comtrade {hs}: {e}; keeping the cached years")
    RAW.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(out, indent=1, sort_keys=True))
    return {int(y): v for y, v in out.items()}


def comtrade_canada_world(hs: str, first_year: int, refresh: bool = False) -> dict:
    """Canada's annual exports to and imports from the world in one HS code (UN Comtrade, Canada
    reporting), calendar years first_year to last year: {year: {"exports": {kg, usd}, "imports": {kg, usd}}}.
    Cached in data/raw/external/comtradeworld_<hs>.json, refreshed like comtrade_canada_us()."""
    import time
    path = RAW / f"comtradeworld_{hs}.json"
    cached = json.loads(path.read_text()) if path.exists() else {}
    age = (dt.datetime.now().timestamp() - path.stat().st_mtime) / 86400 if path.exists() else None
    last = dt.date.today().year - 1
    missing = [y for y in range(first_year, last + 1) if str(y) not in cached or not all(cached[str(y)].values())]
    stale = refresh and (age is None or age > COMTRADE_MAX_AGE_DAYS)
    if not stale and not missing:
        return {int(y): v for y, v in cached.items()}
    out = dict(cached)
    try:
        for y in (range(first_year, last + 1) if stale else missing):
            rec = {}
            for key, flow in (("exports", "X"), ("imports", "M")):
                rec[key] = _comtrade_one({"reporterCode": "124", "partnerCode": "0", "flowCode": flow, "cmdCode": hs, "period": str(y)}, alt_qty=True)
                time.sleep(1.2)
            out[str(y)] = rec
    except (requests.RequestException, RuntimeError, ValueError) as e:
        print(f"WARNING: Comtrade {hs}: {e}; keeping the cached years")
    RAW.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(out, indent=1, sort_keys=True))
    return {int(y): v for y, v in out.items()}


def refresh_cache(markets_only: bool = False) -> None:
    """Re-download every StatCan table and Yahoo series in the cache (whichever script first
    fetched it), plus the canola forecast's own inputs. Each script only downloads what is
    missing, so without this, cached tables never update."""
    symbols = {p.stem.removeprefix("yahoo_")[::-1].replace("_", "=", 1)[::-1] for p in RAW.glob("yahoo_*.json")} | set(YAHOO.values())
    for sym in sorted(symbols):
        s = _yahoo_weekly(sym, refresh=True)
        print(f"Yahoo {sym}: to {s.index.max().date()}")
    if markets_only:
        return
    for name in OPEN_CSV:
        d = open_csv(name, refresh=True)
        print(f"{name}: {len(d)} rows")
    d = cgc_monthly_exports(refresh=True)
    print(f"CGC monthly exports: to {d['month'].max():%Y-%m}")
    d = cimt_exports(refresh=True)
    print(f"StatCan CIMT exports: to {d['month'].max():%Y-%m}")
    for p in RAW.glob("comtrade_*.json"):
        hs = p.stem.removeprefix("comtrade_")
        d = comtrade_canada_us(hs, min(int(y) for y in json.loads(p.read_text())), refresh=True)
        print(f"Comtrade {hs}: to {max(d)}")
    for p in RAW.glob("comtradeworld_*.json"):
        hs = p.stem.removeprefix("comtradeworld_")
        d = comtrade_canada_world(hs, min(int(y) for y in json.loads(p.read_text())), refresh=True)
        print(f"Comtrade world {hs}: to {max(d)}")
    tables = {p.stem for p in RAW.glob("[0-9]*.csv")} | set(STATCAN_TABLES.values())
    for t in sorted(tables):
        d = _statcan_csv(t, refresh=True)
        print(f"StatCan {t[:2]}-{t[2:4]}-{t[4:8]}: to {d['REF_DATE'].astype(str).max()}")


if __name__ == "__main__":
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--refresh", action="store_true", help="re-download every cached StatCan table and Yahoo series")
    ap.add_argument("--markets", action="store_true", help="re-download the Yahoo series only")
    args = ap.parse_args()
    if args.refresh or args.markets:
        refresh_cache(markets_only=args.markets and not args.refresh)
    load.cache_clear()
    d = load()
    print(d["crop"].tail(6).round(0).to_string())
    print("markets:", d["markets"].index.min().date(), "..", d["markets"].index.max().date())
    today = pd.Timestamp.today().normalize()
    print("production known today:", production_known(today.year if today.month >= 8 else today.year - 1, today))
    print("prices today:", {k: round(v, 3) for k, v in prices_as_of(today).items()})
