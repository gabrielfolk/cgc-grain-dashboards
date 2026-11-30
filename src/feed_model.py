"""Feed demand model: grain fed by livestock, estimated from animal numbers and feeding rates.

StatCan's "animal feed, waste and dockage" is the residual of its supply and disposition
balance: whatever isn't exported, processed, seeded or left in stock. This model builds feed
use from the demand side instead, the way StatCan's own Livestock Feed Requirements Study did:

    grain fed = animals (by class and province) x grain fed per animal

Feeding rates
    StatCan, Livestock Feed Requirements Study 1999-2001 (catalogue 23-501-X, Table 7): grain fed
    per animal by class and province, by ingredient (wheat, oats, barley, corn, ...), from
    provincial livestock specialists, the Animal Nutrition Association of Canada and feed mills.
    Saved in reference/statcan_livestock_feed_1999.csv. It is the latest edition (January 2003),
    so classes whose feeding has changed are updated from current published guides:
      feedlot cattle   Manitoba Agriculture, Cost of Production: Beef Feedlot Finishing (2026):
                       18.5 lb/day rolled barley, applied to fed cattle marketed (see Cattle on feed)
      backgrounding    Manitoba Agriculture, Cost of Production: Beef Backgrounding (2026): 5 to
                       8 lb/day barley (500 to 900 lb), applied per head on feeder and stocker
                       operations per day
      hogs             Manitoba Agriculture, Cost of Production: Swine Farrow-Finish (2025):
                       279.3 kg of feed per pig grown 26 to 123 kg, 33.2 kg in the nursery, sows
                       3.0 kg/day dry and 6.5 kg/day lactating. Each stage's 1999 rate is scaled
                       by the guide's amount over Manitoba's 1999 amount.
      dairy cows       the 1999 rate scaled by milk sold per cow against 1999 (StatCan
                       32-10-0113 and 32-10-0130). Alberta's Dairy Cost Study finds milk per kg of
                       concentrate flat at 2.2 litres from 1997 to 2019 (Alberta Agriculture,
                       "Explained in Brief: Dairy Feed Costs", 2021), so concentrate rises with milk.
      broilers, turkeys  the 1999 rate per kilogram of meat produced (StatCan 32-10-0117), so
                       heavier birds need more feed
      western bulls and replacement heifers  Manitoba Agriculture, Cost of Production 2027 (cow-calf
                       and replacement heifer guides): 7 lb/day barley for 120 days per bull, 6.5 lb/day
                       for 224 days per heifer, at each class's 1999 grain mix
    Other classes (beef cows, eastern bulls and heifers, layers, sheep, veal calves) use the
    1999 rate. Horses, other poultry and fish are left out (no current counts; under 0.4 Mt).

Finishing weights
    Grain per head finished moves with carcass weight (StatCan 32-10-0125 cattle, 32-10-0126 hogs,
    average cold dressed weight): feedlot cattle against the average over the model's years (the
    days on feed are calibrated on that average), finishing pigs against 2025, the year of the
    Manitoba hog guide. Heavier finished animals eat more.

Forage
    When hay is short, cows and backgrounders get grain instead. The caller passes the extra
    barley-equivalent grain for the West (feed_data.hay_shortfall(): hay below normal per beef cow
    x 0.19 t of barley per t of hay short, from Saskatchewan Agriculture's winter-feeding
    rations); it is fed at the western cattle mix and reported as its own livestock group.

Co-products
    Distillers' grains and corn gluten feed from ethanol and corn processing replace grain in
    rations. The caller passes the barley-equivalent tonnes to net out of each region's grain
    energy (feed_data.coproducts()); the livestock-group figures stay gross. Wheat millfeeds and
    bakery waste are not netted out.

Cattle on feed
    Grain fed to finishing cattle = fed cattle marketed x days on feed x 18.5 lb/day.
    Fed cattle marketed = (slaughter + live international exports, StatCan 32-10-0139, by
    province, July to June) x the steer and heifer share of slaughter (FED_SHARE, AAFC federally
    inspected slaughter). Days on feed: West DAYS_ON_FEED_WEST (Canfax for the Beef Cattle Research
    Council, 2017: calf-feds and yearlings, weighted by CALF_FED_SHARE, 45% in 2021 per the National
    Beef Sustainability Assessment); East the region's average of cattle on feeding operations
    x 365 / fed cattle marketed, over the years with both. The year-to-year change follows marketings. For a crop year whose
    marketings aren't published yet, last year's marketings move with the July 1 cattle on feed.

Grain mix
    Each class keeps its 1999 provincial mix of wheat, oats, barley and corn, except western
    feedlot and backgrounding cattle, which follow the Manitoba guides (barley) with a share of
    wheat and corn (see WEST_CATTLE_MIX); in those rations wheat also responds more to price, up to
    40% of the ration (feedlot_shift()). The mix then shifts each crop year with relative price
    and availability:
        share_i  proportional to  base_share_i x price_i ^ -sigma x availability_i ^ alpha
    price_i = energy-adjusted price over its average (West: Alberta barley, durum and oats,
    Saskatchewan and Manitoba non-milling wheat, and US corn delivered to southern Alberta; East:
    Ontario farm prices); availability_i = supply over its average (West only; see
    feed_data.availability()). sigma and alpha are passed in (both assumptions, 1.0; neither is
    fitted on any agency's feed figures). The West's corn is then set to the western corn crop
    plus US imports into the West where published (see demand()), because the 1999 rations
    predate Manitoba's corn crop.

Durum
    Durum and wheat trade independently, so durum is its own grain. The 1999 study reports
    wheat only (durum included), so in the West each class's wheat is split into wheat and durum
    at durum's median share of the wheat and durum grown in the West (see demand()), and durum then
    shifts on its own price and availability (Alberta durum). No durum is grown or fed in the East.

Regions: West = MB, SK, AB, BC; East = ON, QC and the Atlantic provinces.
Crop year Aug-Jul: inventories average July 1 of the first year and January 1 of the second;
annual flows (pig crop, poultry meat, milk) use the calendar year the crop year starts in.
"""

from __future__ import annotations

import copy
from functools import lru_cache
from pathlib import Path

import numpy as np
import pandas as pd

import external

ROOT = Path(__file__).resolve().parent.parent
COEFFS = ROOT / "reference" / "statcan_livestock_feed_1999.csv"

WEST = ["Manitoba", "Saskatchewan", "Alberta", "British Columbia"]
EAST = ["Ontario", "Quebec", "New Brunswick", "Nova Scotia", "Prince Edward Island", "Newfoundland and Labrador"]
PROVINCES = WEST + EAST
FEED_GRAINS = ["barley", "wheat", "durum", "oats", "corn"]
STUDY_GRAINS = ["barley", "wheat", "oats", "corn"]  # the 1999 study's columns; its wheat includes durum

LB = 0.45359237 / 1000          # tonnes per pound
FEEDLOT_BARLEY_LB_DAY = 18.5     # Manitoba feedlot finishing guide, 2026
BACKGROUND_BARLEY_LB_DAY = 6.5   # Manitoba backgrounding guide, 2026: 5, 6, 7 and 8 lb/day by weight band
BACKGROUND_DAYS = 160            # same guide: 500 to 900 lb over 160 days, over winter
# Veal calf slaughter by province, 1999 (study table 6), to split Canada's calf slaughter
VEAL_SHARE_1999 = {"Newfoundland and Labrador": 0.6, "Prince Edward Island": 1.1, "Nova Scotia": 4.1, "New Brunswick": 2.8,
                   "Quebec": 221.9, "Ontario": 130.8, "Manitoba": 9.9, "Saskatchewan": 12.2, "Alberta": 19.3, "British Columbia": 9.1}
# Manitoba farrow-finish guide (2025) against Manitoba's 1999 rates, complete feed per head
HOG_FACTORS = {
    "Feeder Pigs": 279.3 / 256.0,           # kg per pig grown 26-123 kg / 1999 feeder pig
    "Weaner Pigs": 33.2 / 59.0,             # nursery feed per pig / 1999 weaner
    "Sows & Bred Gilts": (6.5 * 50 + 3.0 * 315) / 1019.0,  # ~50 lactating days a year
}
# Western feedlot and backgrounding grain mix: barley-based (Manitoba guides; Western Canadian
# finishing diets are typically over 80% barley grain), with some wheat and corn
WEST_CATTLE_MIX = {"barley": 0.85, "wheat": 0.08, "corn": 0.07, "oats": 0.0}  # wheat includes durum
# Western feedlots swap wheat for barley more readily than other feeders: wheat can replace barley
# grain in finishing diets but should be held to about 40% of the diet against digestive upsets
# (Beef Cattle Research Council / Canfax, Feed Grains & Feed Efficiency review, 2017, citing Lardy and
# Dhuyvetter 2016; a commercial Alberta trial fed 80% wheat). So in western feedlot and backgrounding
# rations wheat and durum move against the other grains with a higher price elasticity, an assumption,
# and are capped at 40% of the grain ration.
FEEDLOT_WHEAT_SIGMA = 4.0
FEEDLOT_WHEAT_CAP = 0.40
# Western days on feed (Canfax, same review, Table 8): calf-feds 550 to 1,325 lb over 238 days and
# yearlings 850 to 1,400 lb over 153 days, weighted by the calf-fed share of fed cattle, 45% in 2021
# (Canfax from Alberta and Saskatchewan placement weights, in the National Beef Sustainability
# Assessment, 2023; the 2017 review had 35%): 0.45 x 238 + 0.55 x 153 = 191.25.
# The East keeps days derived from StatCan's cattle-on-feed inventories (days_on_feed()).
CALF_FED_SHARE = 0.45
DAYS_ON_FEED_WEST = CALF_FED_SHARE * 238 + (1 - CALF_FED_SHARE) * 153
# Western bulls and replacement heifers: Manitoba Agriculture, Cost of Production guides, 2027
# (September 2026). Bulls: 7 lb of barley a day for 120 days (cow-calf guides). Replacement heifers:
# 6.5 lb of barley a day for 224 days, weaning (550 lb) to bred (1,200 lb). Each class keeps its 1999
# provincial grain mix, scaled to the guide's barley-equivalent amount per head. Western beef cows keep
# the 1999 provincial rates (97 to 198 kg barley-equivalent in the Prairies), which the same guides
# bracket (131 kg on the hay ration, 184 kg on the silage ration); west_cow_t sets one rate instead.
WEST_COW_GUIDE_T = (0.131, 0.184)
WEST_BULL_BARLEY_T = 7.0 * 120 * 0.45359237 / 1000
WEST_HEIFER_BARLEY_T = 6.5 * 224 * 0.45359237 / 1000
# East (Ontario/Quebec) feedlots: the 1999 Ontario finished-cattle mix
SIGMA = 1.0   # default substitution elasticity between grains on energy-adjusted price
# Steers and heifers as a share of cattle slaughter: AAFC federally inspected slaughter, January 1
# to June 7, 2025 (West 984,649 steers and heifers, 163,245 cows and bulls; East 254,965 and 53,634)
FED_SHARE = {"west": 0.858, "east": 0.826}
HOG_GUIDE_YEAR = 2025  # the Manitoba farrow-finish guide's year: finishing feed is scaled from that year's carcass weight
ENERGY = {"barley": 1.00, "wheat": 1.08, "durum": 1.06, "oats": 0.85, "corn": 1.12}



# StatCan livestock tables the model reads (inventories, pig crop and finishing, poultry and egg production,
# milk, sheep, calves, cattle supply and disposition, hog meat); listed on the page's Inputs line.
LIVESTOCK_TABLES = ("32100130", "32100160", "32100200", "32100117", "32100121", "32100113", "32100129", "32100125",
                    "32100139", "32100126")


def crop_year_label(y0: int) -> str:
    return f"{y0}-{y0 + 1}"


# ------------------------------------------------------------------ coefficients

def coefficients() -> dict:
    """{province: {subclass: {grain: t per head}}} for the study's four grains (1999 study).
    Suppressed provincial values (layers, turkeys) fall back to the Canada rate."""
    c = pd.read_csv(COEFFS)
    out: dict = {}
    canada = {r.subclass: r for r in c[c.province == "Canada"].itertuples()}
    for r in c.itertuples():
        src = r if not pd.isna(r.complete) else canada[r.subclass]
        out.setdefault(r.province, {})[r.subclass] = {g: float(getattr(src, g)) for g in STUDY_GRAINS} | {"complete": float(src.complete)}
    return out


# ------------------------------------------------------------------ animal numbers

def _semiannual(df: pd.DataFrame, value_filter, geo_col="GEO") -> dict:
    """{province: {(year, 'jan'|'jul'): value}} from a table with a Survey date column."""
    d = df[value_filter(df)]
    out: dict = {}
    for geo, y, s, v in zip(d[geo_col], d["REF_DATE"], d["Survey date"], d["VALUE"]):
        if pd.isna(v):
            continue
        out.setdefault(geo, {})[(int(y), "jan" if s.startswith("At January") else "jul")] = float(v)
    return out


def crop_year_avg(series: dict, y0: int) -> float | None:
    """Average of July 1 (first year) and January 1 (second year); July alone if January isn't out."""
    v = [series.get((y0, "jul")), series.get((y0 + 1, "jan"))]
    v = [x for x in v if x is not None]
    return sum(v) / len(v) if v else None


def populations(years: list[int]) -> dict:
    """Animals by crop year (keyed by its first calendar year) and province.

    Inventories ('000 head): crop-year average of July 1 and January 1. Flows: pig crop and pigs
    finished in the province ('000 head), chicken and turkey meat (t), average layers ('000);
    the latest calendar year available up to the crop year's first year. Also returns, per crop
    year, the dairy milk factor and Canada's veal calf slaughter."""
    cat = external.statcan("32100130")
    hog_inv = external.statcan("32100160")
    hog_sd = external.statcan("32100200")
    poultry = external.statcan("32100117")
    eggs = external.statcan("32100121")
    milk = external.statcan("32100113")
    sheep = external.statcan("32100129")
    calves = external.statcan("32100125")
    cattle_sd = external.statcan("32100139")
    hogs_meat = external.statcan("32100126")

    def cattle(livestock, farm_type):
        return _semiannual(cat, lambda d: (d["Livestock"] == livestock) & (d["Farm type"] == farm_type))

    inventories = {
        "Beef Cows": cattle("Beef cows", "On all cattle operations"),
        "Dairy Cows": cattle("Dairy cows", "On all cattle operations"),
        "Bulls": cattle("Bulls, 1 year and over", "On all cattle operations"),
        "Beef Rep Heifers": cattle("Heifers for beef replacement", "On all cattle operations"),
        "Dairy Heifers": cattle("Heifers for dairy replacement", "On all cattle operations"),
        "Rams & Ewes": _semiannual(sheep, lambda d: d["Livestock"] == "Sheep, 1 year or older"),
        "Sows & Bred Gilts": _semiannual(hog_inv, lambda d: d["Livestock"] == "Sows and gilts, 6 months and over"),
        "Boars": _semiannual(hog_inv, lambda d: d["Livestock"] == "Boars, 6 months and over"),
    }
    for kind, ft in (("feedlot", "On feeding operations"), ("background", "On feeder and stocker operations")):
        inventories[kind] = {}
        for lv in ("Steers, 1 year and over", "Heifers for slaughter", "Calves, under 1 year"):
            for geo, s in cattle(lv, ft).items():
                for k, v in s.items():
                    inventories[kind].setdefault(geo, {})[k] = inventories[kind].get(geo, {}).get(k, 0.0) + v

    # ---- flows on crop-year windows (August to July, or July to June for half-yearly tables).
    # Where a crop year isn't published yet, the latest complete 12 months, moved by AAFC's weekly
    # slaughter where that is more current (hogs, poultry).
    cal = {}
    cs = calves[(calves["Livestock"] == "Calves") & (calves["Livestock estimates"] == "Total slaughter") & (calves["GEO"] == "Canada")]
    cal.update({("Canada", "calf slaughter", int(y)): float(v) for y, v in zip(cs["REF_DATE"], cs["VALUE"]) if not pd.isna(v)})

    def latest(geo, item, y):
        """(value, year) for calendar year y, or the latest of the two years before it."""
        for yy in (y, y - 1, y - 2):
            if (geo, item, yy) in cal:
                return cal[(geo, item, yy)], yy
        return None, None

    # half-yearly tables (hogs, cattle): {(geo, item, year, is_july_to_december): value}
    def halves(table, col):
        return {(g, i, int(y), sd.startswith("July")): float(v) for g, i, y, sd, v in
                zip(table["GEO"], table[col], table["REF_DATE"], table["Survey date"], table["VALUE"]) if not pd.isna(v)}
    hh = halves(hog_sd, "Supply and disposition of hogs")
    ch = halves(cattle_sd[cattle_sd["Supply and disposition of cattle"].isin(["Slaughter of cattle", "International exports of cattle"])],
                "Supply and disposition of cattle")

    def window(h, geo, item, y0, fallback=False):
        """July y0 to June y0 + 1 from half-years; with fallback, the latest complete July-June
        window before it. Returns (value, first year of the window)."""
        for yy in ([y0] + ([y0 - 1, y0 - 2] if fallback else [])):
            a, b = h.get((geo, item, yy, True)), h.get((geo, item, yy + 1, False))
            if a is not None and b is not None:
                return a + b, yy
        return None, None

    # monthly tables (milk, layers): {(geo, "YYYY-MM"): value}
    ms = milk[milk["Dairy distribution"] == "Milk sold off farms, total"]
    milk_m = {(g, r): float(v) for g, r, v in zip(ms["GEO"], ms["REF_DATE"], ms["VALUE"]) if not pd.isna(v)}
    lay = eggs[eggs["Production and disposition"] == "Average number of layers"]
    lay_m = {(g, r): float(v) for g, r, v in zip(lay["GEO"], lay["REF_DATE"], lay["VALUE"]) if not pd.isna(v)}

    def months(y0):
        return [f"{y0}-{m:02d}" for m in range(8, 13)] + [f"{y0 + 1}-{m:02d}" for m in range(1, 8)]

    def monthly(m, geo, y0, how):
        """Aug y0 - Jul y0 + 1, or the latest complete 12 months before it. (value, last month)."""
        have = sorted(r for g, r in m if g == geo)
        for end in [months(y0)[-1]] + [r for r in reversed(have) if r < months(y0)[-1]][:12]:
            y, mo = int(end[:4]), int(end[5:])
            ms12 = [f"{y - (1 if k > mo - 1 else 0)}-{((mo - 1 - k) % 12) + 1:02d}" for k in range(12)]
            vals = [m.get((geo, r)) for r in ms12]
            if all(v is not None for v in vals):
                return (sum(vals) if how == "sum" else sum(vals) / 12), end
        return None, None

    def milk_per_cow(y0):
        kl, end = monthly(milk_m, "Canada", y0, "sum")
        cows = crop_year_avg(inventories["Dairy Cows"]["Canada"], int(end[:4]) - (0 if int(end[5:]) >= 8 else 1)) if kl else None
        return (kl / cows if cows else None), end

    milk_1999 = milk_per_cow(1999)[0]

    def carcass(table, livestock, estimate):
        t = table[(table["Livestock"] == livestock) & (table["Livestock estimates"] == estimate) & (table["GEO"] == "Canada")]
        return {int(y): float(v) for y, v in zip(t["REF_DATE"].astype(str).str[:4], t["VALUE"]) if not pd.isna(v)}
    weights = {"cattle": carcass(calves, "Cattle", "Average cold dressed weight"), "hogs": carcass(hogs_meat, "Hogs", "Average cold weight")}

    def crop_year_weight(kind, y0):
        """Average of calendar years y0 and y0 + 1 where published, else the latest year before."""
        w = weights[kind]
        v = [w[y] for y in (y0, y0 + 1) if y in w]
        if v:
            return sum(v) / len(v)
        prior = [y for y in w if y <= y0 + 1]
        return w[max(prior)] if prior else None

    # poultry meat (StatCan, calendar years, by province; Atlantic published only as a total since
    # 2011, split at New Brunswick's and Nova Scotia's 2010 shares) put on crop years with AAFC's
    # weekly slaughter by region: crop year = StatCan's calendar year x AAFC crop year / AAFC
    # calendar year
    pw = poultry[(poultry["Production and disposition"] == "Production, total") & (poultry["Estimates"] == "Weight (kilograms)")]
    pmeat = {(g, c, int(y)): float(v) for g, c, y, v in zip(pw["GEO"], pw["Commodity"], pw["REF_DATE"], pw["VALUE"]) if not pd.isna(v)}
    for com in ("Chicken (including stewing hen)", "Turkey"):
        nb, ns = pmeat.get(("New Brunswick", com, 2010)), pmeat.get(("Nova Scotia", com, 2010))
        for (g, c, y), v in list(pmeat.items()):
            if g == "Atlantic" and c == com and nb and ns and ("Nova Scotia", com, y) not in pmeat:
                pmeat[("Nova Scotia", com, y)], pmeat[("New Brunswick", com, y)] = v * ns / (nb + ns), v * nb / (nb + ns)
    aafc = aafc_weekly()

    def poultry_meat(p, com, y0):
        """(t, label): crop year Aug y0 - Jul y0 + 1."""
        kind = "Chicken" if com.startswith("Chicken") else "Turkey"
        region = aafc_region(p, kind)
        years = [y for (g, c, y) in pmeat if g == p and c == com]
        if not years:
            return None, None
        base = min(y0 + 1, max(years))
        v = pmeat[(p, com, base)]
        wk = aafc["poultry"].get((kind, region))
        if wk is None:
            return v, str(base)
        num, end = crop_year_weekly(wk, y0)
        den = wk[(wk.index >= f"{base}-01-01") & (wk.index <= f"{base}-12-31")].sum()
        return (v * num / den if num and den else v), (f"{base} x AAFC to {end}" if end else str(base))

    hog_week = aafc["hogs"]
    out: dict = {}
    for y0 in years:
        rec: dict = {}
        for p in PROVINCES:
            a = {k: crop_year_avg(s.get(p, {}), y0) for k, s in inventories.items()}
            # backgrounding is a winter program: cattle on feeder and stocker operations at January 1
            bg = inventories["background"].get(p, {})
            a["background"] = bg.get((y0 + 1, "jan"), bg.get((y0, "jan")))
            # hogs: July-June window; if not published, the latest window x AAFC slaughter growth
            pc, hy = window(hh, p, "Pig crop", y0, fallback=True)
            scale = 1.0
            if pc is not None and hy != y0:
                num, _ = crop_year_weekly(hog_week, y0)
                den = hog_week[(hog_week.index >= f"{hy}-07-01") & (hog_week.index <= f"{hy + 1}-06-30")].sum()
                scale = num / den if num and den else 1.0
            a["Weaner Pigs"] = pc * scale if pc is not None else None
            if pc is not None:
                g = lambda item: window(hh, p, item, hy)[0] or 0.0
                a["Feeder Pigs"] = (pc + g("Interprovincial imports of hogs") - g("Interprovincial exports of hogs")
                                    - g("International exports of hogs") - g("Deaths and condemnations of hogs")) * scale
            a["Chickens t"], plab = poultry_meat(p, "Chicken (including stewing hen)", y0)
            a["Turkeys t"], _ = poultry_meat(p, "Turkey", y0)
            a["Layers"], _ = monthly(lay_m, p, y0, "mean")
            sl, _ = window(ch, p, "Slaughter of cattle", y0)
            ex, _ = window(ch, p, "International exports of cattle", y0)
            a["cattle_slaughter"], a["cattle_exports"] = sl, ex
            reg = "west" if p in WEST else "east"
            fshare = fed_share(reg, y0, aafc)
            xshare = export_slaughter_share(y0)
            a["fed_marketed"] = (sl + ex * xshare) * fshare if sl is not None and ex is not None else None
            a["feedlot_jul"] = inventories["feedlot"].get(p, {}).get((y0, "jul"))
            rec[p] = a
        mpc, mend = milk_per_cow(y0)
        calf, _ = latest("Canada", "calf slaughter", y0)
        cattle_dates = sorted(k for k in inventories["Beef Cows"]["Canada"] if k[0] in (y0, y0 + 1) and k != (y0, "jan"))
        _, hy = window(hh, "Canada", "Pig crop", y0, fallback=True)
        _, hog_end = crop_year_weekly(hog_week, y0)
        rec["_meta"] = {"milk_factor": mpc / milk_1999 if mpc else None, "calf_slaughter": calf,
                        "inventory_dates": [f"{y}-{'01' if s == 'jan' else '07'}" for y, s in cattle_dates],
                        "hog_period": f"Jul {hy}-Jun {hy + 1}" + ("" if hy == y0 else f", moved by AAFC hog slaughter to {hog_end}") if hy else None,
                        "poultry_period": poultry_meat("Ontario", "Chicken (including stewing hen)", y0)[1],
                        "milk_period": f"12 months to {mend}" if mend else None,
                        "fed_share": {r: round(fed_share(r, y0, aafc), 4) for r in ("west", "east")},
                        "export_slaughter_share": round(export_slaughter_share(y0), 4),
                        "cattle_weight": crop_year_weight("cattle", y0), "hog_weight": crop_year_weight("hogs", y0),
                        "hog_weight_guide": weights["hogs"].get(HOG_GUIDE_YEAR)}
        out[y0] = rec
    return out


# ------------------------------------------------------------------ AAFC and USDA weekly / monthly

AAFC_REGION = {"Alberta": "AB", "British Columbia": "BC", "Saskatchewan": "SK/MB", "Manitoba": "SK/MB", "Ontario": "ON", "Quebec": "QC",
               "New Brunswick": "Atl", "Nova Scotia": "Atl", "Prince Edward Island": "Atl", "Newfoundland and Labrador": "Atl"}


def aafc_region(p: str, kind: str) -> str:
    """AAFC's poultry reporting region for a province (turkeys: the West is one region)."""
    r = AAFC_REGION[p]
    return "West/Ouest" if kind == "Turkey" and r in ("AB", "BC", "SK/MB") else r


@lru_cache(maxsize=1)
def aafc_weekly() -> dict:
    """AAFC weekly slaughter: {"hogs": Series (market hogs, federally inspected, Canada),
    "cattle": DataFrame (head by class), "poultry": {(kind, region): Series eviscerated kg}},
    indexed by week-ending date."""
    r = external.open_csv("aafc_red_meat")
    r["d"] = pd.to_datetime(r["EndDt_DtFin"])
    hogs = r[(r["MjrCmdtyEn_PrdtPrncplAn"] == "Hogs") & (r["CtgryEn_CtgrieAn"] == "Market Hogs")].groupby("d")["NumHd_NmbTetes"].sum()
    cattle = r[r["MjrCmdtyEn_PrdtPrncplAn"] == "Cattle"].pivot_table(index="d", columns="CtgryEn_CtgrieAn", values="NumHd_NmbTetes", aggfunc="sum")
    p = external.open_csv("aafc_poultry")
    p["d"] = pd.to_datetime(p["EndDt_DtFin"])
    poultry = {(k, reg): g.groupby("d")["EviWt_PdsEvi"].sum() for (k, reg), g in p.groupby(["MjrCmdtyEn_PrdtPrncplAn", "Org_Region"])}
    return {"hogs": hogs, "cattle": cattle, "poultry": poultry}


def crop_year_weekly(s: pd.Series, y0: int) -> tuple[float | None, str | None]:
    """Sum over the weeks ending August 1, y0 to July 31, y0 + 1; if that isn't complete, the
    latest 52 weeks. Returns (sum, last week-ending date)."""
    if s is None or s.empty:
        return None, None
    w = s[(s.index >= f"{y0}-08-01") & (s.index <= f"{y0 + 1}-07-31")]
    if len(w) >= 52:
        return float(w.sum()), str(w.index.max().date())
    last = s.index.max()
    w = s[s.index > last - pd.Timedelta(days=364)]
    return float(w.sum()), str(last.date())


def fed_share(region: str, y0: int, aafc: dict) -> float:
    """Steers and heifers' share of cattle slaughter in a crop year (July to June): the region's
    AAFC reference share (FED_SHARE, January 1 to June 7, 2025) moved by the national share in
    AAFC's weekly federally inspected slaughter against the same reference period."""
    c = aafc["cattle"]
    share = lambda w: (w["Steers"].sum() + w["Heifers"].sum()) / w[["Steers", "Heifers", "Cows", "Bulls"]].sum().sum()
    ref = share(c[(c.index >= "2025-01-01") & (c.index <= "2025-06-07")])
    w = c[(c.index >= f"{y0}-07-01") & (c.index <= f"{y0 + 1}-06-30")]
    if len(w) < 40:
        w = c[c.index > c.index.max() - pd.Timedelta(days=364)]
    return FED_SHARE[region] * share(w) / ref


@lru_cache(maxsize=None)
def export_slaughter_share(y0: int) -> float:
    """Share of Canada's live cattle exports that go to the US for immediate slaughter (the rest is
    feeder and breeding cattle), July y0 to June y0 + 1, from USDA ERS US imports from Canada; the
    latest 12 months where the window isn't complete."""
    e = external.open_csv("ers_cattle")
    e = e[(e["GEOGRAPHY_DESC"] == "Canada") & (e["TRADE_FLOW"] == "Imports")]
    e = e.assign(m=pd.to_datetime(dict(year=e["YEAR_ID"], month=e["TIMEPERIOD_ID"], day=1))).pivot_table(index="m", columns="COMMODITY_DESC", values="AMOUNT", aggfunc="sum")
    w = e[(e.index >= f"{y0}-07-01") & (e.index <= f"{y0 + 1}-06-01")]
    if len(w) < 12:
        w = e.iloc[-12:]
    return float(w["Cattle for immediate slaughter"].sum() / w["Cattle, total"].sum())


@lru_cache(maxsize=4)
def _populations(years: tuple) -> dict:
    """populations(), cached: the uncertainty range reruns the model with the same animals."""
    return populations(list(years))


def poultry_kg_per_bird_1999() -> dict:
    """1999 kg of meat per bird by province (StatCan 32-10-0117), to turn the 1999 per-bird
    feed rates into feed per kg of meat."""
    p = external.statcan("32100117")
    p = p[(p["Production and disposition"] == "Production, total") & (p["REF_DATE"] == 1999)]
    out: dict = {}
    for com, cls in (("Chicken (including stewing hen)", "Chickens"), ("Turkey", "Turkeys")):
        g = p[p["Commodity"] == com].pivot_table(index="GEO", columns="Estimates", values="VALUE")
        for geo, r in g.iterrows():
            if r.get("Birds") and not pd.isna(r.get("Weight (kilograms)")):
                out.setdefault(geo, {})[cls] = r["Weight (kilograms)"] / r["Birds"]  # both in thousands
    return out


# ------------------------------------------------------------------ demand

# population key -> study subclasses it stands for (each at the population's head count)
CLASS_MAP = {
    "Beef Cows": ["Beef Cows"], "Bulls": ["Bulls on Beef farms"],
    "Beef Rep Heifers": ["Beef Rep Heifers > 1 year", "Beef Rep Heifers < 1 year"],
    "Dairy Cows": ["Dairy Cows"], "Dairy Heifers": ["Dairy Heifers > 1 year", "Other Dairy calves < 1 year"],
    "Rams & Ewes": ["Rams & Ewes"], "Sows & Bred Gilts": ["Sows & Bred Gilts"], "Boars": ["Boars"],
    "Weaner Pigs": ["Weaner Pigs"], "Feeder Pigs": ["Feeder Pigs"], "Layers": ["Layers"],
}
# classes reported on the page
GROUPS = {"Beef Cows": "beef_herd", "Bulls": "beef_herd", "Beef Rep Heifers": "beef_herd", "veal": "beef_herd",
          "feedlot": "feedlot", "background": "feedlot",
          "Dairy Cows": "dairy", "Dairy Heifers": "dairy",
          "Sows & Bred Gilts": "hogs", "Boars": "hogs", "Weaner Pigs": "hogs", "Feeder Pigs": "hogs",
          "Chickens": "poultry", "Turkeys": "poultry", "Layers": "poultry", "Rams & Ewes": "sheep"}


# animal numbers shown on the page ('000 head; poultry meat in t; layers '000)
DRIVERS = ["cattle_slaughter", "cattle_exports", "fed_marketed", "feedlot", "background", "Beef Cows", "Dairy Cows",
           "Sows & Bred Gilts", "Weaner Pigs", "Feeder Pigs", "Chickens t", "Turkeys t", "Layers"]


def split_durum(mix: dict, durum_share: float) -> dict:
    """Split an energy-share mix's wheat into wheat and durum; durum_share is durum's share of
    wheat and durum in tonnes."""
    w = mix.get("wheat", 0.0)
    d_e, w_e = durum_share * ENERGY["durum"], (1 - durum_share) * ENERGY["wheat"]
    return mix | {"wheat": w * w_e / (d_e + w_e), "durum": w * d_e / (d_e + w_e)}


def class_demand(pop: dict, coef: dict, kgpb: dict, region_of, durum_share: float = 0.0, days_on_feed: dict | None = None,
                 west_cow_t: float | None = None, west_bull_t: float = WEST_BULL_BARLEY_T) -> list[dict]:
    """Barley-equivalent grain demand (kt) and base mix for every province and class in one crop year.
    In the West, wheat is split into wheat and durum (durum_share: durum's tonnage share).
    days_on_feed {region: days}: cattle on feed are fed cattle marketed x days on feed; without
    it (or without marketings), the average cattle on feeding operations x 365."""
    rows = []
    meta = pop["_meta"]
    calf_total = sum(VEAL_SHARE_1999.values())

    def add(p, cls, kt_by_grain):
        beq = sum(kt_by_grain.get(g, 0.0) * ENERGY[g] for g in STUDY_GRAINS)
        if beq > 0:
            rows.append({"province": p, "region": region_of(p), "class": cls, "group": GROUPS[cls], "beq": beq,
                         "base_mix": {g: kt_by_grain.get(g, 0.0) * ENERGY[g] / beq for g in FEED_GRAINS}})

    for p in PROVINCES:
        a, c = pop[p], coef[p]
        west = p in WEST
        for key, subs in CLASS_MAP.items():
            n = a.get(key)
            if not n:
                continue
            factor = HOG_FACTORS.get(key, 1.0) * (meta["milk_factor"] if key == "Dairy Cows" else 1.0) \
                * (meta.get("hog_weight_factor", 1.0) if key == "Feeder Pigs" else 1.0)
            per_head = {g: sum(c[s][g] for s in subs) for g in STUDY_GRAINS}
            guide = {"Beef Cows": west_cow_t, "Bulls": west_bull_t, "Beef Rep Heifers": WEST_HEIFER_BARLEY_T}.get(key) if west else None
            if guide is not None:  # the per-head amount (2027 Manitoba guides at base), at the class's 1999 grain mix
                beq = sum(per_head[g] * ENERGY[g] for g in STUDY_GRAINS)
                factor *= guide / beq if beq else 1.0
            add(p, key, {g: n * per_head[g] * factor for g in STUDY_GRAINS})
        # bull calves are a third of bulls (study convention)
        if a.get("Bulls"):
            add(p, "Bulls", {g: a["Bulls"] / 3 * c["Bull Calves < 1 year"][g] for g in STUDY_GRAINS})
        if meta["calf_slaughter"]:
            add(p, "veal", {g: meta["calf_slaughter"] * VEAL_SHARE_1999[p] / calf_total * c["Slaughter Calves"][g] for g in STUDY_GRAINS})
        for cls in ("Chickens", "Turkeys"):
            meat = a.get(cls + " t")
            per_bird = kgpb.get(p, {}).get(cls) or kgpb["Canada"][cls]
            if meat:
                add(p, cls, {g: c[cls][g] / per_bird * meat for g in STUDY_GRAINS})
        # cattle on feed: head x days x barley-equivalent grain per day
        fed = a.get("fed_marketed")
        feedlot = (fed, days_on_feed[region_of(p)]) if fed and days_on_feed else (a.get("feedlot"), 365)
        for cls, n, days, lb in (("feedlot", *feedlot, FEEDLOT_BARLEY_LB_DAY),
                                 ("background", a.get("background"), BACKGROUND_DAYS, BACKGROUND_BARLEY_LB_DAY)):
            if not n:
                continue
            beq = n * days * lb * LB  # '000 head x t = kt
            if cls == "feedlot" and fed and days_on_feed:
                beq *= meta.get("cattle_weight_factor", 1.0)
            if west:
                mix = WEST_CATTLE_MIX
            else:
                f = c["Steers & Heifers Slaughter"]
                tot = sum(f[g] * ENERGY[g] for g in STUDY_GRAINS)
                mix = {g: f[g] * ENERGY[g] / tot for g in STUDY_GRAINS}
            rows.append({"province": p, "region": region_of(p), "class": cls, "group": "feedlot", "beq": beq,
                         "base_mix": {g: mix.get(g, 0.0) for g in FEED_GRAINS}})
    for row in rows:
        if row["region"] == "west":
            row["base_mix"] = split_durum(row["base_mix"], durum_share)
    return rows


# ------------------------------------------------------------------ protein meals

MEALS = ["soymeal", "canolameal"]  # the 1999 study's protein meal columns

# Distillers' grains: kg of corn and of protein meal (soybean meal) one kg replaces, by livestock group.
# Second-hand figures: the primary source (Arora, Wu and Wang, Argonne National Laboratory, Update of
# Distillers Grains Displacement Ratios for Corn Ethanol Life-Cycle Analysis, 2008) could not be read.
#   beef (feedlot, cow herd, sheep): 1.20 corn and 0.05 urea, no meal (Argonne, via summaries)
#   dairy: 0.731 corn, 0.633 soybean meal (Argonne, as quoted by USDA ERS)
#   poultry: 0.59 corn, 0.45 soybean meal (Argonne, via summaries)
#   hogs: 0.67 corn (0.65-0.69 at 10-29% inclusion, a grow-finish study in the journal Sustainability) and 0.24
#         soybean meal (Shurson's maximal-inclusion swine value, as quoted by ICCT)
# Range: the US average at 2010 feeding (0.554 corn, 0.072 soybean meal; Shurson, as quoted by ICCT) and
# the energy-only credit used until 2026-11-30 (1.0 barley-equivalent, no meal).
DGS_RATIOS = {
    "species": {"feedlot": (1.20, 0.0), "beef_herd": (1.20, 0.0), "sheep": (1.20, 0.0), "forage": (1.20, 0.0),
                "dairy": (0.731, 0.633), "poultry": (0.59, 0.45), "hogs": (0.67, 0.24)},
    "us_average": {g: (0.554, 0.072) for g in ("feedlot", "beef_herd", "sheep", "forage", "dairy", "poultry", "hogs")},
    "energy_only": {g: (1.0 / 1.12, 0.0) for g in ("feedlot", "beef_herd", "sheep", "forage", "dairy", "poultry", "hogs")},
}


# Quebec's 1999 meal rates for dairy cows and fed cattle look like placeholders: soybean and canola meal
# split exactly evenly (0.035/0.035 t per cow, 0.032/0.032 per fed animal, the steer row repeating 0.032 across
# six columns), against Ontario's 0.686 and 0.249 t of soybean meal on the same corn-based rations. By
# default those two Quebec rows take Ontario's meal rates (Quebec's grain rates are kept); "as_published"
# keeps the study's figures (the low end of the range).
QUEBEC_MEAL_FIX = ("Dairy Cows", "Steers & Heifers Slaughter")


def meal_coefficients(quebec: str = "ontario") -> dict:
    """{province: {subclass: {meal: t per head}}} from the 1999 study; suppressed provincial values
    fall back to the Canada rate, as for grain. quebec="ontario" gives Quebec's dairy cows and fed
    cattle Ontario's meal rates (QUEBEC_MEAL_FIX); "as_published" keeps the study's."""
    c = pd.read_csv(COEFFS)
    canada = {r.subclass: r for r in c[c.province == "Canada"].itertuples()}
    out: dict = {}
    for r in c.itertuples():
        src = r if not pd.isna(r.complete) else canada[r.subclass]
        out.setdefault(r.province, {})[r.subclass] = {m: float(getattr(src, m)) for m in MEALS}
    if quebec == "ontario":
        for cls in QUEBEC_MEAL_FIX:
            out["Quebec"][cls] = dict(out["Ontario"][cls])
    return out


def meal_demand(years: list[int], quebec: str = "ontario") -> dict:
    """Soybean and canola meal fed, kt, by crop year, region and livestock group, at the 1999 study's
    meal rates per head and the grain model's animal numbers and per-head factors: hogs scaled by
    the Manitoba farrow-finish guide (and finishing pigs by carcass weight), dairy cows by milk per
    cow, poultry per kg of meat, fed cattle per animal finished (the study's finished-cattle rate)
    x carcass weight. Backgrounders get none (the study has no backgrounding class), nor do the
    western classes whose grain comes from the 2027 Manitoba guides beyond their 1999 meal rate.
    Returns {crop_year: {"by_region": {region: {meal: kt}}, "by_group": {region: {group: {meal: kt}}}}}."""
    coef, kgpb = meal_coefficients(quebec), poultry_kg_per_bird_1999()
    pops = copy.deepcopy(_populations(tuple(sorted(set(years) | {min(years) - 1}))))
    project_marketings(pops)
    cw = [pop["_meta"]["cattle_weight"] for pop in pops.values() if pop["_meta"]["cattle_weight"]]
    cattle_w_avg = float(np.mean(cw)) if cw else None
    calf_total = sum(VEAL_SHARE_1999.values())
    out = {}
    for y0 in years:
        pop, meta = pops[y0], pops[y0]["_meta"]
        cwf = meta["cattle_weight"] / cattle_w_avg if meta["cattle_weight"] and cattle_w_avg else 1.0
        hwf = meta["hog_weight"] / meta["hog_weight_guide"] if meta["hog_weight"] and meta["hog_weight_guide"] else 1.0
        rec = {"by_region": {r: {m: 0.0 for m in MEALS} for r in ("west", "east")}, "by_group": {"west": {}, "east": {}}}

        def add(p, cls, n, per_head):
            r = "west" if p in WEST else "east"
            g = rec["by_group"][r].setdefault(GROUPS.get(cls, cls), {m: 0.0 for m in MEALS})
            for m in MEALS:
                v = n * per_head[m]
                rec["by_region"][r][m] += v
                g[m] += v

        for p in PROVINCES:
            a, c = pop[p], coef[p]
            for key, subs in CLASS_MAP.items():
                n = a.get(key)
                if not n:
                    continue
                factor = HOG_FACTORS.get(key, 1.0) * (meta["milk_factor"] if key == "Dairy Cows" else 1.0) * (hwf if key == "Feeder Pigs" else 1.0)
                add(p, key, n * factor, {m: sum(c[s][m] for s in subs) for m in MEALS})
            if a.get("Bulls"):
                add(p, "Bulls", a["Bulls"] / 3, c["Bull Calves < 1 year"])
            if meta["calf_slaughter"]:
                add(p, "veal", meta["calf_slaughter"] * VEAL_SHARE_1999[p] / calf_total, c["Slaughter Calves"])
            for cls in ("Chickens", "Turkeys"):
                meat = a.get(cls + " t")
                if meat:
                    add(p, cls, meat / (kgpb.get(p, {}).get(cls) or kgpb["Canada"][cls]), c[cls])
            if a.get("fed_marketed"):
                add(p, "feedlot", a["fed_marketed"] * cwf, c["Steers & Heifers Slaughter"])
        out[crop_year_label(y0)] = rec
    return out


def price_shift(base: dict, rel: dict, avail: dict | None = None, sigma: float = SIGMA, alpha: float = 0.0) -> dict:
    """Shift an energy-share mix by relative price and availability:
    share_i ~ base_i x rel_i ^ -sigma x avail_i ^ alpha."""
    avail = avail or {}
    w = {g: base[g] * rel[g] ** -sigma * avail.get(g, 1.0) ** alpha for g in FEED_GRAINS if base[g] > 0}
    tot = sum(w.values())
    return {g: w.get(g, 0.0) / tot for g in FEED_GRAINS} if tot else base


def feedlot_shift(base: dict, rel: dict, avail: dict, sigma: float, alpha: float, wheat_sigma: float,
                  cap: float = FEEDLOT_WHEAT_CAP) -> dict:
    """A western feedlot or backgrounding mix: price_shift(), then wheat and durum move against the
    rest with the extra elasticity wheat_sigma (feedlots swap wheat for barley readily), capped at
    `cap` of the ration."""
    mix = price_shift(base, rel, avail, sigma, alpha)
    wk = [g for g in ("wheat", "durum") if mix.get(g, 0) > 0]
    w = sum(mix[g] for g in wk)
    if not wk or w >= 1:
        return mix
    others = [g for g in FEED_GRAINS if g not in wk and mix[g] > 0]
    # wheat's energy-adjusted price index against the rest of the ration's, weighted by share
    rw = sum(mix[g] * rel[g] for g in wk) / w
    ro = sum(mix[g] * rel[g] for g in others) / (1 - w)
    odds = w / (1 - w) * (rw / ro) ** -(wheat_sigma - sigma)
    w_new = min(cap, odds / (1 + odds))
    out = {g: mix[g] * w_new / w for g in wk}
    out |= {g: mix[g] * (1 - w_new) / (1 - w) for g in others}
    return {g: out.get(g, 0.0) for g in FEED_GRAINS}


def days_on_feed(pops: dict) -> dict:
    """{region: days}: average cattle on feeding operations x 365 / fed cattle marketed, over the
    crop years with both."""
    out = {}
    for r, provs in (("west", WEST), ("east", EAST)):
        d = [sum(pop[p].get("feedlot") or 0 for p in provs) * 365 / sum(pop[p]["fed_marketed"] for p in provs)
             for pop in pops.values() if all(pop[p].get("fed_marketed") for p in provs)]
        out[r] = float(np.mean(d)) if d else 365.0
    return out


def project_marketings(pops: dict) -> None:
    """Crop years without published marketings: last year's fed cattle marketed x this July 1's
    cattle on feed over last July 1's, by province (in place). Marks the source in _meta."""
    for y0 in sorted(pops):
        prev = pops.get(y0 - 1)
        pops[y0]["_meta"]["cattle_source"] = "marketings"
        for p in PROVINCES:
            a = pops[y0][p]
            if a.get("fed_marketed") is None and prev and prev[p].get("fed_marketed") and a.get("feedlot_jul") and prev[p].get("feedlot_jul"):
                a["fed_marketed"] = prev[p]["fed_marketed"] * a["feedlot_jul"] / prev[p]["feedlot_jul"]
                pops[y0]["_meta"]["cattle_source"] = "projected"


def demand(years: list[int], prices: dict, corn_west: dict | None = None, durum_share: float = 0.0,
           availability: dict | None = None, sigma: float = SIGMA, alpha: float = 0.0, coproducts: dict | None = None,
           forage: dict | None = None, feedlot_wheat_sigma: float = FEEDLOT_WHEAT_SIGMA,
           days_on_feed_west: float | None = DAYS_ON_FEED_WEST, west_cow_t: float | None = None,
           west_bull_t: float = WEST_BULL_BARLEY_T, dgs_ratios: str = "species", quebec_meal: str = "ontario") -> dict:
    """Feed grain and protein meal demand by crop year: {crop_year: {"by_region": {region: {grain: kt}},
    "by_group": {region: {group: kt barley-eq}}, ...}}.

    prices: {region: {grain: {crop_year: C$/t}}}; relative prices are each grain's
    energy-adjusted price over its average across all years (a grain without prices in a
    region, durum in the East, stays at 1).
    durum_share: durum's share (tonnes) of the wheat and durum fed in the West before prices
    shift it (feed_data uses its median share of western wheat and durum production).
    availability: {region: {grain: {crop_year: supply / its average}}}; missing = 1.
    coproducts: {region: {crop_year: kt}} distillers' grains and corn gluten feed fed. They go to each
    class in proportion to its grain energy; each class's grain energy falls by its corn displaced x
    corn's energy, and its protein meal by its meal displaced (DGS_RATIOS[dgs_ratios], by group).
    Meals: 1999 meal rates (meal_demand()) less that credit, split soy/canola at each group's mix.
    forage: {region: {crop_year: barley-equivalent kt}} extra grain fed for a hay shortfall.
    corn_west: {crop_year: kt} corn used in the West: the western corn crop (32-10-0359) plus US
    imports into the provinces other than Ontario and Quebec (32-10-0014), both measured; stock
    changes are left out. The 1999 rations predate Manitoba's corn crop (about 0.5 Mt then, over
    2 Mt now), so where it is published the West's corn is set to it, and the rest of the West's
    demand is split among barley, wheat, durum and oats. Other years use the corn share of the last three published years,
    shifted by price."""
    coef = coefficients()
    kgpb = poultry_kg_per_bird_1999()
    pops = copy.deepcopy(_populations(tuple(sorted(set(years) | {min(years) - 1}))))
    project_marketings(pops)
    dof = days_on_feed(pops)
    dof_inventory = dict(dof)
    if days_on_feed_west:
        dof["west"] = days_on_feed_west
    # grain per head finished moves with carcass weight
    cw = [pop["_meta"]["cattle_weight"] for pop in pops.values() if pop["_meta"]["cattle_weight"]]
    cattle_w_avg = float(np.mean(cw)) if cw else None
    for pop in pops.values():
        m = pop["_meta"]
        m["cattle_weight_factor"] = m["cattle_weight"] / cattle_w_avg if m["cattle_weight"] and cattle_w_avg else 1.0
        m["hog_weight_factor"] = m["hog_weight"] / m["hog_weight_guide"] if m["hog_weight"] and m["hog_weight_guide"] else 1.0
    coproducts = coproducts or {}
    forage = forage or {}
    ratios = DGS_RATIOS[dgs_ratios]
    meals = meal_demand(years, quebec_meal)
    corn_west = corn_west or {}
    availability = availability or {}
    region_of = lambda p: "west" if p in WEST else "east"
    avg = {r: {g: np.mean([v / ENERGY[g] for v in prices[r][g].values()]) for g in FEED_GRAINS if prices[r].get(g)} for r in prices}
    out: dict = {}
    for y0 in years:
        cy = crop_year_label(y0)
        rows = class_demand(pops[y0], coef, kgpb, region_of, durum_share, dof, west_cow_t, west_bull_t)
        for r in ("west", "east"):
            extra = forage.get(r, {}).get(cy, 0.0)
            if extra > 0:
                mix = {g: WEST_CATTLE_MIX.get(g, 0.0) for g in FEED_GRAINS}
                rows.append({"province": r, "region": r, "class": "forage", "group": "forage", "beq": extra,
                             "base_mix": split_durum(mix, durum_share) if r == "west" else mix})
        rec = {"by_region": {r: {g: 0.0 for g in FEED_GRAINS} for r in ("west", "east")},
               "by_group": {r: {} for r in ("west", "east")},
               "beq": {r: 0.0 for r in ("west", "east")}, "beq_gross": {}, "coproducts": {}, "relative_price": {}, "availability": {},
               "base_mix": {r: {g: 0.0 for g in FEED_GRAINS} for r in ("west", "east")}, "corn_west": None}
        for r in ("west", "east"):
            pr = {g: prices[r].get(g, {}).get(cy) for g in FEED_GRAINS}
            rel = {g: (pr[g] / ENERGY[g]) / avg[r][g] if pr[g] else 1.0 for g in FEED_GRAINS}
            av = {g: availability.get(r, {}).get(g, {}).get(cy, 1.0) for g in FEED_GRAINS}
            rec["relative_price"][r] = {g: round(v, 3) for g, v in rel.items()}
            rec["availability"][r] = {g: round(v, 3) for g, v in av.items()}
            # co-products go to every class in proportion to its grain energy and replace grain and meal
            # at the class's displacement ratios
            gross = sum(row["beq"] for row in rows if row["region"] == r)
            per_beq = coproducts.get(r, {}).get(cy, 0.0) / gross if gross else 0.0  # t co-product per t barley-eq
            cut = {g: min(1.0, per_beq * c * ENERGY["corn"]) for g, (c, _) in ratios.items()}
            rec["beq_gross"][r] = gross
            rec["coproducts"][r] = sum(row["beq"] * cut[row["group"]] for row in rows if row["region"] == r)
            dgs_meal = {}
            for row in rows:
                if row["region"] == r:
                    dgs_meal[row["group"]] = dgs_meal.get(row["group"], 0.0) + row["beq"] * per_beq * ratios[row["group"]][1]
            mg = meals[cy]["by_group"][r]
            rec.setdefault("meals", {})[r], rec.setdefault("meals_gross", {})[r] = {m: 0.0 for m in MEALS}, dict(meals[cy]["by_region"][r])
            rec.setdefault("meal_credit", {})[r] = 0.0
            for grp, m in mg.items():
                tot = sum(m.values())
                credit = min(tot, dgs_meal.get(grp, 0.0))
                rec["meal_credit"][r] += credit
                for k in MEALS:
                    rec["meals"][r][k] += m[k] - (credit * m[k] / tot if tot else 0.0)
            rec.setdefault("meals_by_group", {})[r] = {grp: {k: round(v, 1) for k, v in m.items()} for grp, m in mg.items()}
            for row in rows:
                if row["region"] != r:
                    continue
                net = 1.0 - cut[row["group"]]
                for g in FEED_GRAINS:
                    rec["base_mix"][r][g] += row["beq"] * row["base_mix"][g]
                if r == "west" and row["class"] in ("feedlot", "background"):
                    mix = feedlot_shift(row["base_mix"], rel, av, sigma, alpha, feedlot_wheat_sigma)
                else:
                    mix = price_shift(row["base_mix"], rel, av, sigma, alpha)
                for g in FEED_GRAINS:
                    rec["by_region"][r][g] += row["beq"] * net * mix[g] / ENERGY[g]
                rec["by_group"][r][row["group"]] = rec["by_group"][r].get(row["group"], 0.0) + row["beq"]
                rec["beq"][r] += row["beq"] * net
        rec["base_mix"] = {r: {g: v / rec["beq_gross"][r] for g, v in m.items()} for r, m in rec["base_mix"].items()}
        rec["meta"] = {k: v for k, v in pops[y0]["_meta"].items()} | {"days_on_feed": {r: round(v, 1) for r, v in dof.items()},
                       "days_on_feed_inventory": {r: round(v, 1) for r, v in dof_inventory.items()}}
        def region_sum(r, k):
            v = [pops[y0][p].get(k) for p in PROVINCES if region_of(p) == r]
            return None if all(x is None for x in v) else round(sum(x or 0.0 for x in v), 1)
        rec["drivers"] = {r: {k: region_sum(r, k) for k in DRIVERS} for r in ("west", "east")}
        out[cy] = rec

    # western corn: observed use where published, else the recent observed share shifted by price
    for cy, rec in out.items():
        w, beq = rec["by_region"]["west"], rec["beq"]["west"]
        if cy in corn_west:
            corn_t, source = min(corn_west[cy], beq / ENERGY["corn"]), "observed"
        else:
            prior = [c for c in sorted(corn_west) if c < cy][-3:]
            if not prior:
                continue
            share = np.mean([corn_west[c] * ENERGY["corn"] / out[c]["beq"]["west"] for c in prior if c in out])
            rel = rec["relative_price"]["west"]
            others = sum(w[g] * ENERGY[g] * rel[g] ** -sigma for g in FEED_GRAINS if g != "corn") / max(1e-9, sum(w[g] * ENERGY[g] for g in FEED_GRAINS if g != "corn"))
            s_c = share * rel["corn"] ** -sigma / (share * rel["corn"] ** -sigma + (1 - share) * others)
            corn_t, source = beq * s_c / ENERGY["corn"], "projected from " + ", ".join(prior)
        rest = beq - corn_t * ENERGY["corn"]
        small = {g: w[g] * ENERGY[g] for g in FEED_GRAINS if g != "corn"}
        tot = sum(small.values())
        for g in small:
            w[g] = rest * small[g] / tot / ENERGY[g]
        w["corn"] = corn_t
        rec["corn_west"] = source
    return out
