"""Crop production costs per acre, by province, crop and year, broken down by cost line.

Each province's agriculture department budgets each crop per acre before seeding:

    SK  Saskatchewan Crop Planning Guide (src/crop_guide.py writes reference/sk_crop_planning_guide.csv),
        2014 on, by soil zone (Brown, Dark Brown, Black), stubble-seeded.
    AB  Alberta "Cropping Alternatives" (AgriProfit$), 2014 on, by soil zone (Brown, Dark Brown, Black,
        Grey-Wooded, Peace, Irrigated), stubble-seeded. open.alberta.ca keeps every year.
    MB  Manitoba "Cost of Production - Crops" (Guidelines for Estimating Crop Production Costs), one
        province-wide budget. Manitoba only hosts the current year, so earlier years (2018 on) come from
        the Internet Archive's copies of the same URL.

Each source keeps its own lines and totals ("variable" = SK total variable expenses, AB total direct
expense, MB total operating; "total" = SK total expenses, AB direct + adjusted capital costs, MB total
costs). Every line is also put in one of a few shared categories, so the provinces can be read side
by side. The definitions differ, and the page says how:
    - SK leaves out owner labour; MB adds it (C. Owners labour); AB counts paid and unpaid labour in
      its direct expenses.
    - AB budgets capital costs (rent, depreciation, interest, licences) per acre for the whole farm, not
      per crop. Its total cost per unit (direct + adjusted capital, divided by yield) is checked here.
      Where the guide adjusts capital costs ("Adjusted Capital Costs": 78% of the total in 2014-2016, 99% in 2017-2025), each capital line is
      scaled by adjusted / total so the lines add up to what the guide counts.

Every budget's lines must add up to its own printed totals, or the build stops.

    python src/crop_costs.py            # parse cached PDFs, write reference/crop_costs.csv
    python src/crop_costs.py --refresh  # re-download the PDFs first
"""

from __future__ import annotations

import argparse
import re
from pathlib import Path

import pandas as pd
import pdfplumber
import requests

import crop_guide

ROOT = Path(__file__).resolve().parent.parent
RAW = ROOT / "data" / "raw" / "external"
OUT = ROOT / "reference" / "crop_costs.csv"
UA = {"User-Agent": "Mozilla/5.0"}

AB_DATASET = "https://open.alberta.ca/api/3/action/package_show?id=64f607fb-d73c-407d-aa60-1f112be29777"
MB_URL = "https://gov.mb.ca/agriculture/farm-management/cost-production/pubs/cop-crop-production.pdf"
MB_OLD_URL = "https://www.gov.mb.ca/agriculture/farm-management/production-economics/pubs/cop-crop-production.pdf"
# Internet Archive copies of Manitoba's guide, one per year (the current year is downloaded from MB_URL)
MB_ARCHIVE = {
    2018: ("20181109094901", MB_OLD_URL), 2019: ("20181219020848", MB_OLD_URL),
    2020: ("20200611112710", MB_OLD_URL), 2021: ("20210319103702", MB_OLD_URL),
    2022: ("20221101145524", MB_OLD_URL), 2023: ("20231021153102", MB_OLD_URL),
    2024: ("20240130061313", MB_OLD_URL), 2025: ("20250604070819", MB_URL),
    2026: ("20260418200421", MB_URL),
}

# shared categories, in table order; "fixed" ones are the rest of total costs
CATEGORIES = {
    "seed": "Seed & treatment", "fertilizer": "Fertilizer", "chemicals": "Chemicals", "fuel": "Fuel",
    "machinery": "Machinery repair & operating", "labour": "Custom work & labour", "insurance": "Crop & hail insurance",
    "interest": "Operating interest", "other_variable": "Other variable",
    "land": "Land", "machinery_buildings": "Machinery & buildings", "other_fixed": "Other fixed",
}
SHORT = {"seed": "Seed", "fertilizer": "Fertilizer", "chemicals": "Chemicals", "fuel": "Fuel", "machinery": "Machinery",
         "labour": "Labour", "insurance": "Insurance", "interest": "Interest", "other_variable": "Other",
         "land": "Land", "machinery_buildings": "Mach. & bldgs", "other_fixed": "Other"}
VARIABLE = ["seed", "fertilizer", "chemicals", "fuel", "machinery", "labour", "insurance", "interest", "other_variable"]
FIXED = ["land", "machinery_buildings", "other_fixed"]

# SK guide lines (crop_guide.ITEMS) -> category
SK_LINES = {
    "seed": "seed", "seed_treatment": "seed", "fert_n": "fertilizer", "fert_p": "fertilizer", "fert_s": "fertilizer",
    "herbicides": "chemicals", "herbicides_fungicides": "chemicals", "insecticides": "chemicals",
    "insecticides_fungicides": "chemicals", "fungicides": "chemicals", "fuel": "fuel", "repair": "machinery",
    "custom_work": "labour", "crop_insurance": "insurance", "hail_insurance": "insurance",
    "utilities_misc": "other_variable", "interest_variable": "interest",
    "building_repair": "machinery_buildings", "property_taxes": "land", "business_overhead": "other_fixed",
    "machinery_depreciation": "machinery_buildings", "building_depreciation": "machinery_buildings",
    "machinery_investment": "machinery_buildings", "building_investment": "machinery_buildings",
    "land_investment": "land",
}
SK_CROPS = {"canola": "canola", "spring_wheat": "spring_wheat", "durum": "durum", "malt_barley": "malt_barley",
            "feed_barley": "feed_barley", "oats": "oats", "yellow_peas": "peas", "red_lentils": "lentils",
            "flax": "flax", "soybeans": "soybeans"}

# AB direct-expense lines: key -> (label pattern, category)
AB_LINES = {
    "seed": (r"^Seed", "seed"), "fertilizer": (r"^Fertilizer", "fertilizer"), "chemical": (r"^Chemical", "chemicals"),
    "insurance": (r"Insurance", "insurance"), "trucking": (r"^Trucking", "other_variable"),
    "fuel": (r"^Fuel", "fuel"), "machinery_repairs": (r"^Machinery Repair", "machinery"),
    "building_repairs": (r"^Building Repair", "other_variable"), "custom_work": (r"^Custom Work", "labour"),
    "labour": (r"^Labour", "labour"), "utilities": (r"^Utilities", "other_variable"),
    "operating_interest": (r"^Operating Interest", "interest"),
}
AB_CAPITAL = {  # whole-farm capital lines, crops column -> category
    "rent": (r"^Crop Share/Cash Rent", "land"), "licenses": (r"^Licen[cs]es and Insurance", "other_fixed"),
    "depreciation": (r"^Depreciation", "machinery_buildings"), "capital_interest": (r"^Paid Capital Interest", "other_fixed"),
}
AB_ZONES = {"black": "Black", "brown": "Brown", "dark brown": "Dark Brown", "grey-wooded": "Grey-Wooded",
            "grey-wooded (peace region)": "Peace Region", "irrigated": "Irrigated"}
AB_CROPS = [  # header text pattern -> crop (first match)
    (r"durum", "durum"), (r"cps", None), (r"soft|winter|feed wheat", None), (r"spring wheat|cwrs", "spring_wheat"),
    (r"malt", "malt_barley"), (r"feed barley", "feed_barley"), (r"oats", "oats"), (r"canola", "canola"),
    (r"pea", "peas"), (r"lentil", "lentils"), (r"flax", "flax"), (r"soybean", "soybeans"),
]

# MB lines: label pattern -> (key, category)
MB_LINES = [
    (r"^Seed & Treatment", "seed_treatment", "seed"), (r"^Fertilizer", "fertilizer", "fertilizer"),
    (r"^Herbicide", "herbicide", "chemicals"), (r"^Fungicide", "fungicide", "chemicals"),
    (r"^Insecticide", "insecticide", "chemicals"), (r"^Pesticide", "pesticide", "chemicals"),
    (r"^Crop Protection", "crop_protection", "chemicals"), (r"^Fuel", "fuel", "fuel"),
    (r"^Machinery Operating & Lease", "machinery_operating_lease", "machinery"),
    (r"^Machinery Operating", "machinery_operating", "machinery"), (r"^Machinery Lease", "machinery_lease", "machinery"),
    (r"^Rental and Custom", "rental_custom", "labour"), (r"^Labour - Hired", "labour_hired", "labour"),
    (r"^Crop Insurance", "crop_insurance", "insurance"), (r"^Hail Insurance", "hail_insurance", "insurance"),
    (r"^Drying & Other", "drying_other", "other_variable"), (r"^Other Costs", "other", "other_variable"),
    (r"^Drying Costs", "drying", "other_variable"), (r"^Land Taxes", "land_taxes", "other_variable"),
    (r"^Interest on Operating", "interest_operating", "interest"),
    # fixed
    (r"^Land Investment Costs|^Land Costs", "land", "land"),
    (r"^Machinery Depreciation", "machinery_depreciation", "machinery_buildings"),
    (r"^Machinery Investment", "machinery_investment", "machinery_buildings"),
    (r"^Machinery Costs", "machinery_costs", "machinery_buildings"),
    (r"^C\. (Owners - )?Labour", "owner_labour", "other_fixed"),
]
MB_CROPS = [
    (r"northern|winter|prairie", None), (r"hard red spring|wheat - hard red$", "spring_wheat"),
    (r"canola", "canola"), (r"soybean", "soybeans"), (r"barley", "barley"), (r"oats", "oats"), (r"corn", "corn"),
    (r"flax", "flax"), (r"^peas$|field pea", "peas"),
]

NUM = re.compile(r"^\(?\$?-?\d[\d,]*(\.\d+)?\)?$")


def _num(s: str) -> float:
    neg = s.startswith("(") or s.startswith("-")
    v = float(re.sub(r"[^\d.]", "", s))
    return -v if neg else v


def _get(url: str, path: Path) -> bool:
    for _ in range(4):
        try:
            r = requests.get(url, headers=UA, timeout=120)
        except requests.RequestException:
            continue
        if r.ok and r.content[:4] == b"%PDF":
            path.write_bytes(r.content)
            return True
    print(f"could not download {url}")
    return False


def ab_urls() -> dict[int, str]:
    """Every Cropping Alternatives edition on open.alberta.ca, by year."""
    res = requests.get(AB_DATASET, headers=UA, timeout=60).json()["result"]["resources"]
    return {int(m.group(1)): r["url"] for r in res if (m := re.match(r"(\d{4})", r["name"].strip()))}


def mb_url(year: int) -> str:
    ts, url = MB_ARCHIVE[year]
    return f"https://web.archive.org/web/{ts}id_/{url}"


def download(refresh: bool = False) -> None:
    """Cache the Alberta guides (every year) and Manitoba guides (archive copies, then the current one)."""
    (RAW / "ab_ca").mkdir(parents=True, exist_ok=True)
    (RAW / "mb_cop").mkdir(parents=True, exist_ok=True)
    try:
        for year, url in ab_urls().items():
            path = RAW / "ab_ca" / f"{year}.pdf"
            if refresh or not path.exists():
                _get(url, path)
    except (requests.RequestException, ValueError, KeyError) as e:
        print(f"could not list the Alberta guides ({e}); using the cached copies")
    for year in MB_ARCHIVE:
        path = RAW / "mb_cop" / f"{year}.pdf"
        if not path.exists():
            _get(mb_url(year), path)
    # the current guide, from Manitoba, filed under the year it names (a new year's guide arrives this way)
    tmp = RAW / "mb_cop" / "current.pdf"
    if _get(MB_URL, tmp):
        with pdfplumber.open(tmp) as pdf:
            m = re.search(r"(20\d\d) Cost of Production", pdf.pages[0].extract_text() or "")
        if m and (refresh or not (RAW / "mb_cop" / f"{m.group(1)}.pdf").exists()):
            tmp.replace(RAW / "mb_cop" / f"{m.group(1)}.pdf")
        else:
            tmp.unlink()


def _columns(line: list[dict]) -> list[tuple[float, float]]:
    """(centre, right edge) of each number on a totals line."""
    return [((w["x0"] + w["x1"]) / 2, w["x1"]) for w in line if NUM.match(w["text"])]


def _values(line: list[dict], cols: list[tuple[float, float]], tol: float = 14) -> dict[int, float]:
    """Numbers on a line, by column index (a number belongs to the column whose right edge is nearest)."""
    out = {}
    for w in line:
        if NUM.match(w["text"]):
            i = min(range(len(cols)), key=lambda i: abs(cols[i][1] - w["x1"]))
            if abs(cols[i][1] - w["x1"]) <= tol and i not in out:
                out[i] = _num(w["text"])
    return out


def _headers(lines: list[list[dict]], cols: list[tuple[float, float]], tol: float = 30) -> list[str]:
    """Header text over each column: words placed by their centre, nearest column centre."""
    heads = [[] for _ in cols]
    for l in lines:
        for w in l:
            c = (w["x0"] + w["x1"]) / 2
            i = min(range(len(cols)), key=lambda i: abs(cols[i][0] - c))
            if abs(cols[i][0] - c) <= tol:
                heads[i].append(w["text"])
    return [re.sub(r"[*]+", "", " ".join(h)).strip() for h in heads]


def _label(line: list[dict], first_col_x: float) -> str:
    return " ".join(w["text"] for w in line if w["x1"] < first_col_x - 25)


def _sq(s: str) -> str:
    """Text without spaces, lower case: labels match whether or not a page is letter-spaced."""
    return re.sub(r"\s+", "", s).lower()


def _page_words(page) -> list[dict]:
    """Words on a page. Some Alberta pages space every letter apart ("E x p e c te d"); their words are
    rebuilt with a wider gap (letters sit 4-7 pt apart there, columns 40+ pt)."""
    words = page.extract_words()
    if words and sum(len(w["text"]) for w in words) / len(words) < 2.5:
        words = page.extract_words(x_tolerance=8)
    return words


AB_ROWS = {"yield": "^Expected Yield", "price": "^Expected Market Price", "sales": "^Crop Sales",
           "variable": "^Total Direct Expense", "unit_cost": "^Total Cost per Unit"}


def parse_ab(year: int) -> list[dict]:
    """One Alberta guide: a direct-expense budget per crop and soil zone, plus whole-farm capital costs.

    Every line between "Direct Expenses:" and "Total Direct Expense" is kept: the known ones by name,
    any other (irrigation pumping costs, levies) as other variable costs under its own label.
    """
    out = []
    with pdfplumber.open(RAW / "ab_ca" / f"{year}.pdf") as pdf:
        for page in pdf.pages:
            lines = crop_guide._lines(_page_words(page))
            texts = [" ".join(w["text"] for w in l) for l in lines]
            sq = [_sq(t) for t in texts]
            i_title = next((i for i, t in enumerate(texts[:4]) if re.search(r"PRODUCTION COSTS AND RETURNS", t, re.I)), None)
            title = None
            if i_title is not None:   # a title can run onto a second line ("Grey-Wooded (Peace" / "Region)")
                title = texts[i_title] + (" " + texts[i_title + 1] if texts[i_title].endswith("(Peace") else "")
            i_tot = next((i for i, t in enumerate(sq) if t.startswith("totaldirectexpense")), None)
            if title is None or i_tot is None:
                continue
            m = re.search(r"\(\$/acre\)\s+(.+?)\s*$", title, re.I)
            zone = AB_ZONES.get(re.sub(r"\s+soils$", "", m.group(1).strip().lower())) if m else None
            if zone is None:
                continue
            cols = _columns(lines[i_tot])
            first_x = min(x for _, x in cols)
            i_yield = next(i for i, t in enumerate(sq) if t.startswith("expectedyield"))
            i_head = next(i for i, t in enumerate(sq) if "stubble" in t or "seeded" in t)
            i_direct = next(i for i, t in enumerate(sq) if t.startswith("directexpenses"))
            heads = _headers(lines[i_head + 1:i_yield], cols)
            row, other = {}, {}
            for i, l in enumerate(lines):
                if i < i_yield:
                    continue
                label = _label(l, first_x)
                if not label:
                    continue
                key = next((k for k, pat in AB_ROWS.items() if re.search(_sq(pat), _sq(label))), None)
                if key is None and i_direct < i < i_tot:
                    key = next((k for k, (pat, _) in AB_LINES.items() if re.search(_sq(pat), _sq(label))), None)
                    vals = _values(l, cols)
                    if key is None and vals:          # a line this parser doesn't know: other variable
                        other[re.sub(r"[^a-z]+", "_", label.lower()).strip("_")] = vals
                        continue
                if key and key not in row:
                    row[key] = _values(l, cols)
            capital = {}
            for l in lines:
                nums = [w for w in l if NUM.match(w["text"])]
                if not nums:
                    continue
                label = _sq(" ".join(w["text"] for w in l if w["x1"] <= nums[0]["x0"]))
                for key, pat in {**{k: p for k, (p, _) in AB_CAPITAL.items()},
                                 "capital_total": "^Total Capital Costs", "capital_adjusted": "^Adjusted Capital Costs"}.items():
                    if re.search(_sq(pat), label) and key not in capital:
                        capital[key] = _num(nums[0]["text"])
            for i, head in enumerate(heads):
                crop = next((c for pat, c in AB_CROPS if re.search(_sq(pat), _sq(head))), None)
                if crop is None or i not in row.get("variable", {}):
                    continue
                lines_ = [(k, AB_LINES[k][1], row[k][i]) for k in AB_LINES if i in row.get(k, {})]
                lines_ += [(k, "other_variable", v[i]) for k, v in other.items() if i in v]
                out.append({"year": year, "zone": zone, "crop": crop, "source_crop": head,
                            "yield": row.get("yield", {}).get(i), "variable": row["variable"][i],
                            "unit_cost": row.get("unit_cost", {}).get(i), "lines": lines_, "capital": capital})
    return out


def ab_budgets() -> tuple[list[dict], list[str]]:
    """Alberta budgets as rows of lines (key, category, value) with their totals, checked."""
    rows, bad, notes = [], [], []
    for path in sorted((RAW / "ab_ca").glob("*.pdf")):
        year = int(path.stem)
        seen = set()
        for b in parse_ab(year):
            k = (b["zone"], b["crop"])
            if k in seen:      # a guide that prints a table twice: keep the first
                continue
            seen.add(k)
            cap = b["capital"]
            if not all(k in cap for k in (*AB_CAPITAL, "capital_total")):
                bad.append(f"{year} {b['zone']} {b['crop']}: capital costs missing")
                continue
            capital = cap.get("capital_adjusted", cap["capital_total"])
            lines = list(b["lines"])
            if abs(sum(cap[k] for k in AB_CAPITAL) - cap["capital_total"]) <= 0.1:
                scale = capital / cap["capital_total"]
                lines += [(k, AB_CAPITAL[k][1], round(cap[k] * scale, 2)) for k in AB_CAPITAL]
            else:   # the guide's capital lines don't add up to its own total (2016): keep the total, unsplit
                lines.append(("capital", "fixed_unsplit", capital))
            total = b["variable"] + capital
            var_sum = sum(v for k, c, v in lines if c in VARIABLE)
            fix_sum = sum(v for k, c, v in lines if c in FIXED or c == "fixed_unsplit")
            # checks: direct lines add up to total direct expense; total cost per unit x yield = our total
            if abs(var_sum - b["variable"]) > 0.1:
                bad.append(f"{year} {b['zone']} {b['crop']}: direct lines {var_sum:.2f} != {b['variable']:.2f}")
                continue
            # (the guide's Dark Brown lentils cost per lb fits no yield it prints, every year; their lines do add
            # up and their capital costs are the zone's, so they are kept and noted)
            if b["unit_cost"] and b["yield"] and abs(b["unit_cost"] * b["yield"] - total) > max(1.0, 0.005 * b["yield"] * 1.01):
                notes.append(f"{year} {b['zone']} {b['crop']}: cost per unit x yield {b['unit_cost'] * b['yield']:.2f} != {total:.2f}")
            if abs(fix_sum - (total - b["variable"])) > 0.1:
                bad.append(f"{year} {b['zone']} {b['crop']}: capital lines {fix_sum:.2f} != {total - b['variable']:.2f}")
                continue
            rows.append({"province": "AB", "year": year, "zone": b["zone"], "crop": b["crop"],
                         "source_crop": b["source_crop"], "variable": b["variable"], "total": round(total, 2),
                         "lines": lines, "source": f"ab_ca/{year}.pdf"})
    if notes:
        print(f"Alberta: {len(notes)} budgets kept whose cost per unit doesn't match the guide's other figures:\n  "
              + "\n  ".join(notes))
    return rows, bad


def parse_mb(year: int) -> list[dict]:
    """One Manitoba guide: a budget per crop, province-wide."""
    out = []
    with pdfplumber.open(RAW / "mb_cop" / f"{year}.pdf") as pdf:
        for page in pdf.pages:
            lines = crop_guide._lines(page.extract_words())
            texts = [" ".join(w["text"] for w in l) for l in lines]
            i_op = next((i for i, t in enumerate(texts) if "A. Operating Costs" in t), None)
            i_tot = next((i for i, t in enumerate(texts) if re.match(r"Total Operating \(?\$", t)), None)
            i_title = next((i for i, t in enumerate(texts) if "Dollars Per Acre" in t), None)
            if None in (i_op, i_tot, i_title):   # not a budget page
                continue
            cols = _columns(lines[i_tot])
            first_x = min(x for _, x in cols) - 25
            heads = _headers(lines[i_title + 1:i_op], cols)
            row = {}
            for l, t in zip(lines[i_op:], texts[i_op:]):
                label = _label(l, first_x + 25)
                if t.startswith("Profitability"):
                    break
                for pat, key, _ in [*MB_LINES, (r"^Total Operating$", "variable", None),
                                    (r"^Total Costs", "total", None), (r"^Storage Costs", "storage", None)]:
                    if re.search(pat, label) and key not in row:
                        row[key] = _values(l, cols)
                        break
            for i, head in enumerate(heads):
                h = re.sub(r"\s+", " ", head).strip()
                crop = next((c for pat, c in MB_CROPS if re.search(pat, h, re.I)), None)
                if crop is None or i not in row.get("variable", {}):
                    continue
                lines_ = [(key, cat, row[key][i]) for _, key, cat in MB_LINES if i in row.get(key, {})]
                out.append({"year": year, "crop": crop, "source_crop": h, "variable": row["variable"][i],
                            "total": row["total"][i], "storage": row.get("storage", {}).get(i), "lines": lines_})
    return out


def mb_budgets() -> tuple[list[dict], list[str]]:
    """Manitoba budgets as rows of lines with their totals, checked (storage goes where its total puts it)."""
    rows, bad = [], []
    for path in sorted((RAW / "mb_cop").glob("20*.pdf")):
        year = int(path.stem)
        seen = set()
        for b in parse_mb(year):
            if b["crop"] in seen:
                continue
            seen.add(b["crop"])
            lines = list(b["lines"])
            var_sum = sum(v for k, c, v in lines if c in VARIABLE)
            st = b.get("storage") or 0.0
            # storage costs: part of operating where the operating lines fall short by exactly that much
            if abs(var_sum + st - b["variable"]) <= 0.1 and st:
                lines.append(("storage", "other_variable", st))
            elif st:
                lines.append(("storage", "other_fixed", st))
            var_sum = sum(v for k, c, v in lines if c in VARIABLE)
            fix_sum = sum(v for k, c, v in lines if c in FIXED)
            if abs(var_sum - b["variable"]) > 0.1 or abs(fix_sum - (b["total"] - b["variable"])) > 0.1:
                bad.append(f"{year} {b['crop']}: operating {var_sum:.2f} vs {b['variable']:.2f}, "
                           f"fixed + labour {fix_sum:.2f} vs {b['total'] - b['variable']:.2f}")
                continue
            rows.append({"province": "MB", "year": year, "zone": "Manitoba", "crop": b["crop"],
                         "source_crop": b["source_crop"], "variable": b["variable"], "total": b["total"],
                         "lines": lines, "source": f"mb_cop/{year}.pdf"})
    return rows, bad


def sk_budgets() -> list[dict]:
    sk = pd.read_csv(crop_guide.OUT)
    rows = []
    for r in sk.itertuples():
        if r.crop not in SK_CROPS or pd.isna(r.c_fuel):
            continue
        lines = [(k, cat, getattr(r, f"c_{k}")) for k, cat in SK_LINES.items() if pd.notna(getattr(r, f"c_{k}"))]
        rows.append({"province": "SK", "year": r.year, "zone": r.zone, "crop": SK_CROPS[r.crop],
                     "source_crop": r.guide_name, "variable": r.var_cost, "total": r.total_cost,
                     "lines": lines, "source": r.source})
    return rows


def build() -> pd.DataFrame:
    """Every budget's lines, long: province, year, zone, crop, line, category, value (+ its totals)."""
    ab, ab_bad = ab_budgets()
    mb, mb_bad = mb_budgets()
    for name, bad in (("Alberta", ab_bad), ("Manitoba", mb_bad)):
        if bad:
            print(f"{name}: {len(bad)} budgets left out, their lines don't add up:\n  " + "\n  ".join(bad))
    recs = []
    for b in sk_budgets() + ab + mb:
        base = {k: b[k] for k in ("province", "year", "zone", "crop", "source_crop")}
        for key, cat, v in b["lines"]:
            recs.append({**base, "line": key, "category": cat, "value": round(float(v), 2)})
        recs.append({**base, "line": "total_variable", "category": "total_variable", "value": b["variable"]})
        recs.append({**base, "line": "total", "category": "total", "value": b["total"]})
    df = pd.DataFrame(recs)
    return df.sort_values(["province", "crop", "zone", "year"], kind="stable").reset_index(drop=True)


PROVINCES = {
    "SK": ("Saskatchewan", "Crop Planning Guide", "https://www.saskatchewan.ca/business/agriculture-natural-resources-and-industry/agribusiness-farmers-and-ranchers/farm-business-management/crop-planning-guide-and-crop-planner"),
    "AB": ("Alberta", "Cropping Alternatives (AgriProfit$)", "https://open.alberta.ca/dataset/64f607fb-d73c-407d-aa60-1f112be29777"),
    "MB": ("Manitoba", "Cost of Production – Crops", "https://www.gov.mb.ca/agriculture/farm-management/cost-production/index.html"),
}
CROP_LABELS = {"canola": "Canola", "spring_wheat": "Spring wheat", "durum": "Durum", "malt_barley": "Malt barley",
               "feed_barley": "Feed barley", "barley": "Barley", "oats": "Oats", "peas": "Peas", "lentils": "Lentils",
               "flax": "Flax", "soybeans": "Soybeans", "corn": "Corn"}
ZONE_ORDER = ["Brown", "Dark Brown", "Black", "Grey-Wooded", "Peace Region", "Irrigated", "Manitoba"]
LINE_LABELS = {
    # SK
    "seed": "Seed", "seed_treatment": "Seed treatments & inoculants", "fert_n": "Fertilizer: nitrogen",
    "fert_p": "Fertilizer: phosphorus", "fert_s": "Fertilizer: sulphur & other", "herbicides": "Herbicides",
    "herbicides_fungicides": "Herbicides & fungicides", "insecticides": "Insecticides",
    "insecticides_fungicides": "Insecticides & fungicides", "fungicides": "Fungicides", "fuel": "Fuel",
    "repair": "Machinery repair", "custom_work": "Custom work & hired labour", "crop_insurance": "Crop insurance",
    "hail_insurance": "Hail insurance", "utilities_misc": "Utilities & miscellaneous",
    "interest_variable": "Interest on variable expenses", "building_repair": "Building repair",
    "property_taxes": "Property taxes", "business_overhead": "Business overhead",
    "machinery_depreciation": "Machinery depreciation", "building_depreciation": "Building depreciation",
    "machinery_investment": "Machinery investment (interest)", "building_investment": "Building investment (interest)",
    "land_investment": "Land investment (interest)",
    # AB
    "fertilizer": "Fertilizer", "chemical": "Chemicals", "insurance": "Hail & crop insurance",
    "trucking": "Trucking & marketing", "machinery_repairs": "Machinery repairs", "building_repairs": "Building repairs",
    "labour": "Labour (paid and unpaid)", "utilities": "Utilities & miscellaneous", "operating_interest": "Operating interest",
    "rent": "Crop share / cash rent", "licenses": "Licences & insurance", "depreciation": "Depreciation",
    "capital_interest": "Paid capital interest", "capital": "Capital costs (the guide's lines don't add up)",
    # MB
    "herbicide": "Herbicide", "fungicide": "Fungicide", "insecticide": "Insecticide", "pesticide": "Pesticide",
    "crop_protection": "Crop protection", "machinery_operating_lease": "Machinery operating & lease",
    "machinery_operating": "Machinery operating", "machinery_lease": "Machinery lease", "rental_custom": "Rental & custom",
    "labour_hired": "Hired labour", "drying_other": "Drying & other", "other": "Other costs", "drying": "Drying",
    "land_taxes": "Land taxes", "interest_operating": "Interest on operating", "storage": "Storage",
    "land": "Land costs", "machinery_costs": "Machinery costs", "owner_labour": "Owner labour & living",
}


# where a province's line shares a key with another's but is named differently in its guide
PROVINCE_LABELS = {"AB": {"seed": "Seed, cleaning & treatment", "fuel": "Fuel, oil & lube", "custom_work": "Custom work"},
                   "MB": {"seed_treatment": "Seed & treatment"}}


def page_data() -> dict:
    """For the margins page: every budget's categories and lines, from reference/crop_costs.csv."""
    df = pd.read_csv(OUT)
    keys = ["province", "zone", "crop", "year"]
    lines = {p: list(dict.fromkeys(df.loc[(df.province == p) & ~df.line.isin(["total", "total_variable"]), "line"]))
             for p in PROVINCES}
    # one series per province, zone and crop: years, totals, categories (in CATEGORIES order, plus
    # fixed_unsplit) and the source's own lines (in that province's line order), one row a year
    cat_keys = [*CATEGORIES, "fixed_unsplit"]
    series = {}
    for (p, z, c, y), g in df.groupby(keys, sort=True):
        v = dict(zip(g.line, g.value))
        cat = g[~g.line.isin(["total", "total_variable"])].groupby("category").value.sum().round(2)
        sr = series.setdefault(f"{p}|{z}|{c}", {"src": [], "y": [], "var": [], "tot": [], "cat": [], "lines": []})
        sr["src"].append(g.source_crop.iloc[0])
        sr["y"].append(int(y))
        sr["var"].append(v["total_variable"])
        sr["tot"].append(v["total"])
        sr["cat"].append([None if k not in cat else float(cat[k]) for k in cat_keys])
        sr["lines"].append([v.get(k) for k in lines[p]])
    for sr in series.values():   # the guide's crop name: one if it never changed
        sr["src"] = sorted(set(sr["src"]), key=sr["src"].index)
    lab = lambda p, k: PROVINCE_LABELS.get(p, {}).get(k) or LINE_LABELS.get(k, k.replace("_", " ").capitalize())
    cats = dict(zip(df.line, df.category))
    return {
        "categories": [[k, CATEGORIES[k], "f" if k in FIXED else "v", SHORT[k]] for k in CATEGORIES]
                      + [["fixed_unsplit", "Fixed, not split", "f", "Unsplit"]],
        "provinces": {p: {"name": n, "source": s, "url": u, "zones": [z for z in ZONE_ORDER if z in set(df.zone[df.province == p])],
                          "lines": [[k, lab(p, k), cats[k]] for k in lines[p]],
                          "first": int(df.year[df.province == p].min()), "last": int(df.year[df.province == p].max())}
                      for p, (n, s, u) in PROVINCES.items()},
        "crops": {c: CROP_LABELS[c] for c in CROP_LABELS if c in set(df.crop)},
        "series": series,
    }


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--refresh", action="store_true")
    ap.add_argument("--no-download", action="store_true")
    args = ap.parse_args()
    if not args.no_download:
        download(args.refresh)
    df = build()
    df.to_csv(OUT, index=False)
    n = df.drop_duplicates(["province", "year", "zone", "crop"])
    print(f"Wrote {OUT.relative_to(ROOT)}: {len(n)} budgets")
    print(n.groupby("province")["year"].agg(["min", "max", "count"]).to_string())
    tot = df[df.line == "total_variable"]
    print(tot[tot.crop == "canola"].pivot_table(index=["province", "zone"], columns="year", values="value").round(0).to_string())
