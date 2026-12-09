"""Build dashboard/exports/data.json for the Exports: CGC vs StatCan page.

Two counts of the same exports:
    CGC      Grain Statistics Weekly: what leaves through the licensed handling system, namely port terminal
             exports (Western Canadian grades and Canada Eastern grades) plus shipments from licensed country
             elevators straight to export destinations or container loaders.
    StatCan  supply and disposition tables (32-10-0013; corn 32-10-0014). StatCan takes its export figures from
             Canadian International Merchandise Trade, customs basis (survey 5223 data sources), so they count
             every export: by truck or rail to the US, containers loaded by processors and dealers outside the
             licensed system, and Ontario and Quebec grain. Exports for the latest month are estimated.

StatCan publishes exports three times a year, cumulative from the start of the crop year: to Dec 31, Mar 31 and
Jul 31 (Aug–Jul crops), or to Dec 31, Mar 31 and Aug 31 for soybeans and corn, whose StatCan crop year runs
Sep–Aug. CGC's crop-year totals are weekly (weeks end on Sundays, Aug–Jul), so the CGC figure for a StatCan period
is interpolated by date between the two weeks around its end, and for Sep–Aug crops the window is the CGC total
to the period end less the total to Aug 31.

    gap = (StatCan − CGC) ÷ StatCan    the share of exports CGC's weekly data does not see

For the current crop year the page also puts CGC's crop year to date on StatCan's basis:

    StatCan-basis estimate = CGC to date × StatCan ÷ CGC for the StatCan period the latest week falls in, with
                             two ratios: the previous five years' average, and last year's

both backtested year by year (each year uses only the years before it), against CGC as it is (ratio 1). Neither
ratio wins for every crop, so the page shows both rather than picking one per crop on its test-year score.

Run after src/ingest.py:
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
from db import EASTERN_GRADE, connect
from grain_data import DIRECT_EXPORT_REGIONS, GRAINS

ROOT = Path(__file__).resolve().parent.parent
OUT_PATH = ROOT / "dashboard" / "exports" / "data.json"
S_AND_D, CORN = "32100013", "32100014"

# page crop key -> StatCan crop in 32-10-0013 (corn: 32-10-0014). Dry beans are not in StatCan's supply and
# disposition tables. Wheat is wheat excluding durum, as on the wheat page.
STATCAN = {
    "wheat": "Wheat, excluding durum", "canola": "Canola", "durum": "Durum wheat", "barley": "Barley",
    "peas": "Dry peas", "lentils": "Lentils", "oats": "Oats", "soybeans": "Soybeans", "corn": "Corn",
    "flaxseed": "Flaxseed", "rye": "Rye", "canaryseed": "Canary seed", "chickpeas": "Chickpeas", "mustard": "Mustard seed",
}
SEP_AUG = {"soybeans", "corn"}  # StatCan crop year September to August
# Crops whose table rows split exports into grain and product exports: the grain line is compared. For the
# other crops the table has only total exports, which is the grain (seed) itself.
GRAIN_LINE = {"Wheat, excluding durum", "Durum wheat", "Barley", "Oats", "Rye"}
PERIODS = {"12": "dec", "03": "mar", "07": "full", "08": "full"}
PERIOD_END = {"dec": (12, 31), "mar": (3, 31)}  # full year: Jul 31, or Aug 31 for Sep–Aug crops
COMPONENTS = ("west", "east", "direct")
YEARS_BACK = 5
MIN_BACKTEST = 4  # years of backtest needed before an error is shown


# ---------------------------------------------------------------- CGC side

def cgc_cumulative(con) -> pd.DataFrame:
    """Crop-year-to-date exports by grain and week, split three ways (kt):
        west    port terminal exports, Western Canadian grades
        east    port terminal exports, Canada Eastern grades (Ontario and Quebec wheat and corn)
        direct  licensed country elevator shipments straight to export destinations or container loaders
    """
    grains = ", ".join(f"'{GRAINS[k]['grain']}'" for k in STATCAN)
    df = con.execute(f"""
        select crop_year, grain_week, any_value(week_ending) week_ending, grain,
               coalesce(sum(ktonnes) filter (where worksheet = 'Terminal Exports' and not {EASTERN_GRADE}), 0) west,
               coalesce(sum(ktonnes) filter (where worksheet = 'Terminal Exports' and {EASTERN_GRADE}), 0) east,
               coalesce(sum(ktonnes) filter (where worksheet = 'Primary Shipment Distribution'
                   and metric = 'Shipment Distribution' and region in {DIRECT_EXPORT_REGIONS}), 0) direct
        from gsw where period = 'Crop Year' and grain in ({grains})
          and (worksheet = 'Terminal Exports' or worksheet = 'Primary Shipment Distribution')
        group by crop_year, grain_week, grain
    """).df()
    # every crop and week of the report, so a crop with no exports one week still has a row
    weeks = con.execute("select crop_year, grain_week, any_value(week_ending) week_ending from gsw "
                        "where period = 'Crop Year' group by all").df()
    full = weeks.merge(pd.DataFrame({"grain": [GRAINS[k]["grain"] for k in STATCAN]}), how="cross")
    df = full.merge(df.drop(columns="week_ending"), on=["crop_year", "grain_week", "grain"], how="left").fillna(0)
    return df.sort_values(["grain", "week_ending"])


class Cgc:
    """CGC exports to any date, interpolated between week-end totals within the crop year."""

    def __init__(self, df: pd.DataFrame):
        self.by = {k: g for k, g in df.groupby(["grain", "crop_year"])}
        self.last_date = df["week_ending"].max()

    def to(self, grain: str, d: pd.Timestamp) -> dict | None:
        """Crop-year-to-date exports at date d (crop year Aug 1–Jul 31 containing d), by component."""
        y = d.year if d.month >= 8 else d.year - 1
        s = self.by.get((grain, f"{y}-{y + 1}"))
        if s is None or s["week_ending"].max() < d - pd.Timedelta(days=3):
            return None  # not reported to this date yet (a few days' slack for the crop year's last week)
        start = pd.Timestamp(y, 8, 1)
        x = np.r_[start.value, s["week_ending"].values.astype("datetime64[ns]").astype("int64")]
        return {c: float(np.interp(d.value, x, np.r_[0.0, s[c].values])) for c in COMPONENTS}

    def window(self, grain: str, start_year: int, end: pd.Timestamp, sep_aug: bool) -> dict | None:
        """Exports from the StatCan crop year's start (Aug 1, or Sep 1 for Sep–Aug crops) to `end`."""
        if not sep_aug:
            return self.to(grain, end)
        sep = pd.Timestamp(start_year, 8, 31)
        before = self.to(grain, sep)
        if before is None:
            return None
        if end.year == start_year + 1 and end.month == 8:  # Sep–Aug: rest of the Aug–Jul year, plus August
            jul, aug = self.to(grain, pd.Timestamp(start_year + 1, 7, 31)), self.to(grain, end)
            if jul is None or aug is None:
                return None
            return {c: jul[c] - before[c] + aug[c] for c in COMPONENTS}
        now = self.to(grain, end)
        return None if now is None else {c: now[c] - before[c] for c in COMPONENTS}


# ---------------------------------------------------------------- StatCan side

def statcan_exports() -> pd.DataFrame:
    """(crop, start_year, period, kt) from the supply and disposition tables."""
    sd = external.statcan(S_AND_D)
    line = sd["Supply and disposition of grains"]
    keep = ((line == "Grain exports") & sd["Type of crop"].isin(GRAIN_LINE)) | \
           ((line == "Total exports") & ~sd["Type of crop"].isin(GRAIN_LINE))
    sd = sd[keep & (sd["GEO"] == "Canada")][["REF_DATE", "Type of crop", "VALUE"]].rename(columns={"Type of crop": "name"})
    corn = external.statcan(CORN)
    corn = corn[(corn["GEO"] == "Canada") & (corn["Supply and disposition of corn"] == "Total exports")]
    corn = corn[["REF_DATE"]].assign(name="Corn", VALUE=corn["VALUE"])
    rows = []
    names = {v: k for k, v in STATCAN.items()}
    for r in pd.concat([sd, corn]).dropna(subset=["VALUE"]).itertuples():
        crop = names.get(r.name)
        year, month = int(str(r.REF_DATE)[:4]), str(r.REF_DATE)[5:7]
        if crop is None or month not in PERIODS:
            continue
        first_month = 9 if crop in SEP_AUG else 8
        start = year if int(month) >= first_month else year - 1
        rows.append((crop, start, PERIODS[month], float(r.VALUE)))
    return pd.DataFrame(rows, columns=["crop", "start", "period", "statcan"])


def period_end(crop: str, start: int, period: str) -> pd.Timestamp:
    if period == "full":
        return pd.Timestamp(start + 1, 8, 31) if crop in SEP_AUG else pd.Timestamp(start + 1, 7, 31)
    m, d = PERIOD_END[period]
    return pd.Timestamp(start if m >= 8 else start + 1, m, d)


def crop_year(start: int) -> str:
    return f"{start}-{str(start + 1)[2:]}"


# ---------------------------------------------------------------- comparison, estimate and backtest

def compare(cgc: Cgc, sc: pd.DataFrame, first_year: int) -> pd.DataFrame:
    rows = []
    for r in sc.itertuples():
        if r.start < first_year:
            continue
        c = cgc.window(GRAINS[r.crop]["grain"], r.start, period_end(r.crop, r.start, r.period), r.crop in SEP_AUG)
        if c is None:
            continue
        rows.append({"crop": r.crop, "start": r.start, "period": r.period, "statcan": r.statcan, **c,
                     "cgc": sum(c.values())})
    return pd.DataFrame(rows)


def prior_ratio(cmp: pd.DataFrame, crop: str, period: str, start: int, n: int) -> float | None:
    """Average StatCan ÷ CGC ratio for a crop and period over the n crop years before `start` (all n needed)."""
    h = cmp[(cmp["crop"] == crop) & (cmp["period"] == period) & (cmp["start"] < start) & (cmp["start"] >= start - n)]
    h = h[h["cgc"] > 0]
    if len(h) < n:
        return None
    return float((h["statcan"] / h["cgc"]).mean())


def backtest(cmp: pd.DataFrame, crop: str, period: str) -> dict | None:
    """Median absolute error (%) of StatCan exports predicted from CGC: 5-yr average ratio, last year's ratio,
    and CGC unadjusted, each year using only the years before it."""
    errs = {"avg5": [], "last": [], "none": []}
    years = []
    for r in cmp[(cmp["crop"] == crop) & (cmp["period"] == period)].itertuples():
        a5, l1 = prior_ratio(cmp, crop, period, r.start, YEARS_BACK), prior_ratio(cmp, crop, period, r.start, 1)
        if a5 is None or l1 is None or r.statcan <= 0:
            continue
        years.append(r.start)
        for k, ratio in (("avg5", a5), ("last", l1), ("none", 1.0)):
            errs[k].append(abs(r.cgc * ratio / r.statcan - 1))
    if len(years) < MIN_BACKTEST:
        return None
    med = {k: round(100 * float(np.median(v)), 1) for k, v in errs.items()}
    return {**med, "n": len(years), "first": crop_year(min(years)), "last_year": crop_year(max(years))}


def current(cgc: Cgc, cmp: pd.DataFrame, cy_start: int) -> dict:
    """This crop year to CGC's latest week, and the StatCan-basis estimate, per crop."""
    d = cgc.last_date
    out = {}
    for crop in STATCAN:
        sep_aug = crop in SEP_AUG
        if sep_aug and d < pd.Timestamp(cy_start, 9, 1):
            continue  # StatCan's Sep–Aug year has not started
        start = cy_start
        now = cgc.window(GRAINS[crop]["grain"], start, d, sep_aug)
        if now is None:
            continue
        # the StatCan period the latest week falls in: its ratio converts the total so far
        period = next(p for p in ("dec", "mar", "full") if d <= period_end(crop, start, p))
        ratio = prior_ratio(cmp, crop, period, start, YEARS_BACK)
        ratio_ly = prior_ratio(cmp, crop, period, start, 1)
        tot = sum(now.values())
        ly = cgc.window(GRAINS[crop]["grain"], start - 1, d - pd.DateOffset(years=1), sep_aug)
        out[crop] = {
            **{c: round(v, 1) for c, v in now.items()}, "cgc": round(tot, 1),
            "cgc_ly": round(sum(ly.values()), 1) if ly else None,
            "from": f"{start}-{'09-01' if sep_aug else '08-01'}",
            "period": period, "ratio": None if ratio is None else round(ratio, 4),
            "estimate": None if ratio is None else round(tot * ratio, 1),
            "ratio_ly": None if ratio_ly is None else round(ratio_ly, 4),
            "estimate_ly": None if ratio_ly is None else round(tot * ratio_ly, 1),
            "backtest": backtest(cmp, crop, period),
        }
    return out


# ---------------------------------------------------------------- insights (built from the numbers each refresh)

PERIOD_TEXT = {"dec": "to Dec 31", "mar": "to Mar 31", "full": "full year"}


def _kt(v: float) -> str:
    return f"{v / 1e3:.2f} Mt" if abs(v) >= 1000 else f"{v:,.0f} kt"


def _pct(v: float, d: int = 0) -> str:
    s = f"{abs(100 * v):.{d}f}%"
    return ("+" if v > 0 else "−" if v < 0 else "±") + s


def insights(cmp: pd.DataFrame, cur: dict, labels: dict, latest: tuple[int, str]) -> list[dict]:
    start, period = latest
    when = f"{crop_year(start)} {PERIOD_TEXT[period]}"
    last = cmp[(cmp["start"] == start) & (cmp["period"] == period)].copy()
    last["gap"] = (last["statcan"] - last["cgc"]) / last["statcan"]
    out = []

    # 1. the most exports outside the licensed system, in tonnes
    if len(last):
        r = last.assign(diff=last["statcan"] - last["cgc"]).sort_values("diff").iloc[-1]
        out.append({"kicker": f"Largest gap · {when}", "crop": r.crop,
                    "head": f"{labels[r.crop]}: StatCan counted {_kt(r.statcan - r.cgc)} more exports than CGC",
                    "text": f"StatCan {_kt(r.statcan)} against CGC {_kt(r.cgc)}: {100 * r.gap:.0f}% of "
                            f"StatCan's count left outside the licensed handling system."})

    # 2. the big crops: how close the two counts are
    big = last[last["statcan"] >= 2000].sort_values("statcan", ascending=False)
    if len(big):
        worst = big.loc[big["gap"].abs().idxmax()]
        close = big[big["gap"].abs() <= 0.05]
        head = (f"{len(close)} of {len(big)} crops over 2 Mt agree within 5%" if len(close) else
                f"No crop over 2 Mt agrees within 5%")
        text = ", ".join(f"{labels[r.crop]} {_pct(r.gap, 1)}" for r in big.itertuples()) + \
               f" (StatCan above CGC, as a share of StatCan). Widest: {labels[worst.crop].lower()}."
        out.append({"kicker": f"Big crops · {when}", "crop": worst.crop, "head": head, "text": text})

    # 3. the gap that moved most against its own five-year average
    best = None
    for r in last.itertuples():
        h = cmp[(cmp["crop"] == r.crop) & (cmp["period"] == period) & (cmp["start"] < start) & (cmp["start"] >= start - YEARS_BACK)]
        if len(h) < YEARS_BACK or r.statcan < 50:
            continue
        g5 = float(((h["statcan"] - h["cgc"]) / h["statcan"]).mean())
        lo, hi = float(((h["statcan"] - h["cgc"]) / h["statcan"]).min()), float(((h["statcan"] - h["cgc"]) / h["statcan"]).max())
        if (r.gap > hi or r.gap < lo) and (best is None or abs(r.gap - g5) > best[0]):
            best = (abs(r.gap - g5), r, g5, lo, hi)
    if best:
        _, r, g5, lo, hi = best
        word = "wider" if r.gap > g5 else "narrower"
        out.append({"kicker": f"Outside its range · {when}", "crop": r.crop,
                    "head": f"{labels[r.crop]}: gap {100 * r.gap:.0f}%, {word} than any of the last {YEARS_BACK} years",
                    "text": f"Five-year average {100 * g5:.0f}% (range {100 * lo:.0f}% to {100 * hi:.0f}%). "
                            f"StatCan {_kt(r.statcan)}, CGC {_kt(r.cgc)}."})

    # 4. this crop year: the largest tonnage CGC's count leaves out, on StatCan's basis
    est = [(k, v) for k, v in cur.items() if v.get("estimate") and v.get("estimate_ly")]
    if est:
        k, v = max(est, key=lambda kv: (kv[1]["estimate"] + kv[1]["estimate_ly"]) / 2 - kv[1]["cgc"])
        lo, hi = sorted((v["estimate"], v["estimate_ly"]))
        bt = v.get("backtest")
        err = (f" Median backtest error {bt['avg5']:.0f}% and {bt['last']:.0f}%, against {bt['none']:.0f}% for CGC "
               f"unadjusted ({bt['n']} years).") if bt else ""
        out.append({"kicker": "This crop year · CGC to date on StatCan's basis", "crop": k,
                    "head": f"{labels[k]}: {_kt(v['cgc'])} through CGC, {_kt(lo)} to {_kt(hi)} on StatCan's basis",
                    "text": f"CGC's total since {inputs.day(v['from'])} times StatCan ÷ CGC for the period "
                            f"{PERIOD_TEXT[v['period']]}: {v['ratio']:.2f}, the {YEARS_BACK}-year average, and "
                            f"{v['ratio_ly']:.2f}, last year's.{err}"})
    return out


# ---------------------------------------------------------------- page data

def main() -> None:
    con = connect()
    df = cgc_cumulative(con)
    cgc = Cgc(df)
    years = sorted(df["crop_year"].unique())
    first_year, cy_start = int(years[0][:4]), int(years[-1][:4])
    sc = statcan_exports()
    cmp = compare(cgc, sc, first_year)
    latest_week, week_ending = con.execute(
        "select grain_week, week_ending from gsw where crop_year = ? order by grain_week desc limit 1", [years[-1]]).fetchone()

    labels = {k: GRAINS[k]["title"].removesuffix(" Pipeline") for k in STATCAN}
    order = list(STATCAN)
    # the latest StatCan period any crop has (all Aug–Jul crops share it)
    key = cmp.assign(o=cmp["period"].map({"dec": 0, "mar": 1, "full": 2}))
    latest = key.sort_values(["start", "o"]).iloc[-1]
    latest = (int(latest["start"]), str(latest["period"]))
    cur = current(cgc, cmp, cy_start)

    series = {}
    for r in cmp.itertuples():
        series.setdefault(r.crop, {}).setdefault(crop_year(r.start), {})[r.period] = {
            "statcan": round(r.statcan, 1), "cgc": round(r.cgc, 1), **{c: round(getattr(r, c), 1) for c in COMPONENTS}}

    data = {
        "meta": {
            "generated": dt.date.today().isoformat(),
            "crops": [{"key": k, "label": labels[k], "sep_aug": k in SEP_AUG} for k in order],
            "latest": {"crop_year": crop_year(latest[0]), "period": latest[1]},
            "current_year": crop_year(cy_start),
            "latest_week": latest_week,
            "week_ending": week_ending.date().isoformat(),
            "years_back": YEARS_BACK,
            "inputs": [inputs.cgc(latest_week, week_ending.date().isoformat()),
                       inputs.statcan("StatCan supply and disposition, exports", S_AND_D, CORN)],
        },
        "series": series,
        "current": cur,
        "insights": insights(cmp, cur, labels, latest),
    }
    OUT_PATH.parent.mkdir(parents=True, exist_ok=True)
    text = json.dumps(data, separators=(",", ":"), allow_nan=False)
    OUT_PATH.write_text(text)
    print(f"Wrote {OUT_PATH.relative_to(ROOT)} ({len(text) / 1e3:.0f} KB): {len(cmp)} crop periods, "
          f"latest StatCan period {crop_year(latest[0])} {latest[1]}")


if __name__ == "__main__":
    main()
