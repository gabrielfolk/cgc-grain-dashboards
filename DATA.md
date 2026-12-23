# Data reference

What every series on the dashboards is, where it comes from, and what each page's data file holds. For how to run
the pipeline, see [README.md](README.md). For forecast methods, see [reports/](reports/).

## Conventions

- **Crop year:** Aug 1 to Jul 31, written `2025-2026` in data files and `2025-26` on pages. Corn's StatCan balance
  runs Sep–Aug; it is labelled with the Aug–Jul crop year it mostly overlaps.
- **Grain week:** CGC's week 1 to 52 of the crop year. Weeks 21–22 are one combined holiday report.
- **Units:** thousand tonnes (kt) unless stated. Prices are C$/t unless stated.
- **CYTD:** crop year to date. **LY:** last crop year at the same week. **5-yr:** the average of the previous five
  crop years at the same week.
- **Weekly values** are week-over-week changes in CGC's crop-year totals. CGC applies revisions only to the totals,
  so its own weekly rows add up 1–4% short.
- **Regions:**
  - **Western Canada** (CGC's scope and the crop pages) = MB, SK, AB, BC. Before 2017-18 CGC reports Alberta and
    BC together.
  - **On the Feed Grains page:** West = MB, SK, AB, BC; East = Ontario, Quebec and the Atlantic provinces;
    West + East = Canada.

## Canadian Grain Commission: Grain Statistics Weekly

[Grain Statistics Weekly](https://www.canada.ca/en/grain-commission/services/statistics/grain-statistics-weekly.html),
one long-format CSV per crop year, re-published every Thursday. `src/ingest.py` loads them into
`data/processed/gsw.parquet` (columns: crop year, grain week, week ending, worksheet, metric, period, grain, grade,
region, kt); `src/db.py` adds DuckDB views on top.

**Scope: Western Canadian grain.** Wheat, corn and (in 2013-15) barley graded Canada Eastern (CE grades, grown in
Ontario and Quebec) are left out of exports, terminal receipts and terminal stocks. The crop pages' weekly flash
splits all-Canada exports into Western and Eastern Canadian; CGC's Terminal Exports total = western terminal + eastern.

| Series | Definition |
|---|---|
| **Producer deliveries** | Deliveries to licensed primary (country) elevators, plus direct deliveries to processors, plus producer cars. |
| **Deliveries by province** | Elevators and producer cars only; CGC rarely gives a province for direct-to-processor deliveries. |
| **Processing** | Grain processed at licensed facilities (Process worksheet, "Milled/Mfg Grain"): crush, milling, malting. |
| **Exports** | Licensed port terminal exports, plus shipments from country elevators straight to export destinations or container loaders. Before 2018-19, Vancouver and Prince Rupert are reported together as Pacific. |
| **Terminal receipts** | Unloads at port terminals. |
| **Thunder Bay disposition** | Where Thunder Bay terminals send grain: straight to export, to domestic users, or by lake to other terminals. |
| **Country elevator shipments and throughput** | Grain shipped out of licensed primary (country) elevators to all destinations, against grain delivered into them. Wherever the pages discuss commercial stocks building or drawing down, they show these flows next to it: shipments out per tonne delivered in, net build (in minus out) and weeks of cover. |
| **Commercial stocks** | Week-end stocks at country elevators, processors and port terminals. Grain on farms is not included. |
| **Domestic feed grains** | CGC's "Feed Grains" table: feed-grade grain delivered to and shipped from primary elevators for domestic feed. A **subset** of elevator handlings, not extra supply. CGC notes elevators handle only about 10–15% of feed grain use. |
| **US corn receipts** | US corn received at licensed primary and process elevators (Imported Grains worksheet). |
| **Export grade mix** | Terminal exports by grade. |

CGC's definitions are in the explanatory notes of its old PDF weekly reports (for example
`grain-statistics-weekly/2012-13/13gsw_shg52.pdf`), not in the CSVs.

**Quirks handled in `src/ingest.py`:**
- Column names and order differ between crop years, and 2013-14 to 2017-18 live under a `/csv/` URL.
- Missing files return HTTP 200 with an HTML "page not found" page; these are detected and skipped.
- Label typos and variants are normalized (`Sasktachewan`, `B.C.`, `Peas*`, ...), and footnote text that leaks into
  label columns is dropped.
- 2024-25 week 48 is published month-first; day/month-swapped dates are repaired.
- Some tables lag the rest of the report (for example feed grain deliveries); pages use each series' latest reported
  week and label it.

## Statistics Canada

Downloaded through StatCan's web data service and cached in `data/raw/external/<table>.csv` by `src/external.py`.
StatCan data is published with a lag; `src/external.py --refresh` picks up new releases.

| Table | Contents | Used for |
|---|---|---|
| [32-10-0359](https://www150.statcan.gc.ca/t1/tbl1/en/tv.action?pid=3210035901) | Area, yield and production of field crops, by province | Crop pages ("sized to crop", western production); margins (trend yield, area); canola forecast; feed page (production by region, western tame hay for the hay-shortfall term) |
| [32-10-0077](https://www150.statcan.gc.ca/t1/tbl1/en/tv.action?pid=3210007701) | Monthly farm product prices, by province | Margins (Saskatchewan); canola forecast (Saskatchewan canola); feed model (Alberta and Ontario grain prices) |
| [32-10-0013](https://www150.statcan.gc.ca/t1/tbl1/en/tv.action?pid=3210001301) | Supply and disposition of grains, Canada | Feed page: StatCan feed use (the reference) and the model's availability index (supply = carry-in + production + imports) for barley, wheat, durum, oats |
| [32-10-0014](https://www150.statcan.gc.ca/t1/tbl1/en/tv.action?pid=3210001401) | Supply and disposition of corn: Canada, Ontario, Quebec, other provinces | Feed page: corn feed by region (western corn in the model), and corn imports by region (corn by origin) |
| [32-10-0015](https://www150.statcan.gc.ca/t1/tbl1/en/tv.action?pid=3210001501) | Farm supply and disposition of grains, by region | Feed page: on-farm feed by region (basis of the regional split) |
| [32-10-0352](https://www150.statcan.gc.ca/t1/tbl1/en/tv.action?pid=3210035201) | Crushing statistics of major oilseeds, monthly, Canada | Canola page: monthly canola seed crushed, against CGC's weekly crush put on calendar months. Feed page: canola and soybean meal produced and crushers' meal stocks, for apparent domestic meal use (comparison only). Soybean figures are suppressed before Aug 2015 and from 2025 |
| [32-10-0130](https://www150.statcan.gc.ca/t1/tbl1/en/tv.action?pid=3210013001) | Cattle inventories, by class, farm type and province | Feed model: cattle on feeding and feeder operations, cows, heifers, bulls |
| [32-10-0160](https://www150.statcan.gc.ca/t1/tbl1/en/tv.action?pid=3210016001) | Hog inventories, by class and province | Feed model: sows, boars |
| [32-10-0200](https://www150.statcan.gc.ca/t1/tbl1/en/tv.action?pid=3210020001) | Supply and disposition of hogs, by province | Demand model: pig crop and pigs finished in each province |
| [32-10-0113](https://www150.statcan.gc.ca/t1/tbl1/en/tv.action?pid=3210011301) | Milk production and utilization | Demand model: milk sold per dairy cow |
| [32-10-0121](https://www150.statcan.gc.ca/t1/tbl1/en/tv.action?pid=3210012101) | Production and disposition of eggs, monthly | Demand model: layers by province |
| [32-10-0129](https://www150.statcan.gc.ca/t1/tbl1/en/tv.action?pid=3210012901) | Sheep and lambs | Demand model: sheep |
| [32-10-0125](https://www150.statcan.gc.ca/t1/tbl1/en/tv.action?pid=3210012501), [32-10-0126](https://www150.statcan.gc.ca/t1/tbl1/en/tv.action?pid=3210012601) | Cattle and hog slaughter and meat production, Canada | Feed model: calf slaughter (veal) |
| [32-10-0117](https://www150.statcan.gc.ca/t1/tbl1/en/tv.action?pid=3210011701) | Poultry production, by province | Feed model: chicken and turkey meat |

| [32-10-0139](https://www150.statcan.gc.ca/t1/tbl1/en/tv.action?pid=3210013901) | Cattle supply and disposition, by province, half-yearly | Feed model: cattle slaughter and live exports (fed cattle marketed) |

Other open data (feed model; cached as `data/raw/external/<name>.csv` by `external.open_csv`):

| Name | Source | Used for |
|---|---|---|
| `aafc_red_meat` | [AAFC weekly red meat slaughter](https://open.canada.ca/data/en/dataset/3c981dfe-30ac-44cb-b9a3-0fb450913d1b) (federally inspected, by class, Canada) | Steer and heifer share of cattle slaughter by crop year; current-year hog slaughter |
| `aafc_poultry` | [AAFC weekly poultry slaughter](https://open.canada.ca/data/en/dataset/abf0347f-637b-4542-8d0b-d6f3496094f1) (by region, eviscerated weight) | Poultry meat on crop years and to the latest week |
| `ers_cattle` | [USDA ERS livestock trade](https://www.ers.usda.gov/data-products/livestock-and-meat-international-trade-data) (monthly US cattle imports from Canada, by class) | Share of live cattle exports going to US slaughter (not feeders) |

**Exports vs StatCan page** (`src/exports_data.py`) compares two monthly sources, both cached by `src/external.py`:
- CGC [Exports of Canadian grain from licensed facilities](https://www.canada.ca/en/grain-commission/services/statistics/exports-grain-licensed-facilities.html),
  one open-data CSV (Jan 2013 on) by month, grain, grade, exit (TERMINALS by port, PRIMARY = country elevators
  direct, CONTAINER = container loaders, licensed or not) and destination country; cached as
  `cgc_monthly_exports.csv`. Containers are counted only from Aug 2015, so the page starts with 2015-16. It runs
  about two months behind, and CGC revises recent months in place.
- StatCan [Canadian International Merchandise Trade](https://open.canada.ca/data/en/dataset/2909a648-5753-4924-878a-b069392d9cde)
  bulk files, total exports (domestic + re-exports), HS8 by destination country, one zip a calendar year
  (`CIMT-CICM_Tot_Exp_<year>.zip`, 2013 on, though the dataset page lists only 2023 on). Grain HS codes are kept
  in `cimt/<year>.csv`, combined in `cimt_grain_exports.csv`; refresh re-downloads the current and previous year.
  Quantities are KGM or TNE by code. This is the source of StatCan's supply and disposition exports: crop-year
  sums agree with 32-10-0013 within about 1%. The CIMT web application's REST service needs its page's Referer,
  so it is not used.
- Destination countries: customs gives ISO codes, with names in each year's zip from 2019 (`CtyDesc`, cached as
  `cimt/countries.csv`); CGC gives names, matched to the customs list on letters only plus
  `CGC_COUNTRY_ALIASES` in `src/exports_data.py`. CGC's "West Africa", "Not Specified" and "Congo" (customs has
  both Congos) stay unmatched and show as CGC only.
- Crops matched by HS6 (listed on the page). CGC grain of US or other foreign origin is dropped; Canadian and
  imported origin (CIO) lots are kept. Dry beans are left out: CGC's "Beans" ran above customs' total for all
  dry-bean codes from 2024-25 on, and CGC does not define the category.

Table 32-10-0007 (stocks) is in the cache but not used yet.

**Notes:**
- **Supply and disposition tables are cumulative within the crop year:** December (Aug–Dec), March (Aug–Mar) and
  July (full year; corn: August). The feed page uses the full-year figures; where August corn isn't published yet,
  it scales March by the usual March-to-August ratio and marks the value with `*`.
- **Feed use** ("animal feed, waste and dockage") is a residual of the balance, so it also absorbs measurement error.
- **StatCan publishes feed use for Canada only,** and has suppressed provincial corn feed since 2007-08. The feed
  page's West/East split of it is estimated; the method is in [reports/feed_estimate.md](reports/feed_estimate.md)
  and in the page's notes.
- **The feed page's headline is a demand model,** not StatCan's residual: animal numbers × feeding rates from StatCan's
  [Livestock Feed Requirements Study](https://www150.statcan.gc.ca/n1/pub/23-501-x/23-501-x2003001-eng.pdf)
  (1999 rates, catalogue 23-501-X; saved in `reference/statcan_livestock_feed_1999.csv`), updated with Manitoba
  Agriculture's 2025–2026 cost-of-production guides for feedlot cattle, backgrounding and hogs, and with milk per cow
  for dairy. See `src/feed_model.py` and [reports/feed_estimate.md](reports/feed_estimate.md).
- **In-season production estimates** are not kept as vintages in the tables. The canola forecast needs them as
  released, so they are recorded by hand in `reference/statcan_canola_vintages.csv`, with links to
  [The Daily](https://www150.statcan.gc.ca/n1/dai-quo/index-eng.htm).
- StatCan's Saskatchewan soybean farm price has too many gaps to use, so the margins page leaves soybeans out.

## UN Comtrade (trade by destination)

- Annual trade in one HS code by partner country, calendar years, from the free preview API
  (comtradeapi.un.org/public/v1/preview, one year per call, rate-limited: about 3.5 minutes for 10 years).
- Used on the mustard page (HS 1207.50, mustard seeds, from 2016): Canada's exports to the US and to the world
  (Canada reporting), and US imports from Canada (US reporting) as a cross-check. The two agree to within 0.4% a year.
- Covers all exports from customs records, including grain shipped straight from processors by truck and rail, which
  CGC's weekly data does not see (CGC shows 23–50 kt of mustard exports a year; Comtrade 87–121 kt).
- `external.comtrade_canada_us(hs, first_year)`, cached in `data/raw/external/comtrade_<hs>.json`. `--refresh`
  re-downloads it at most monthly; unpublished years are retried on each build; a failed call keeps the cache.
- Feed page: protein meal trade, HS 2304.00 soybean meal and 2306.41 canola (low-erucic rapeseed) meal, from 2012,
  Canada's exports to and imports from the world, for apparent domestic meal use (`external.comtrade_canada_world()`,
  cached in `data/raw/external/comtradeworld_<hs>.json`). Comtrade leaves soybean meal's net weight empty for 2020
  and 2023 exports; the alternate quantity (kg) is used there.
- Turn it on for another crop with `"trade": {"hs": ..., "hs_label": ..., "first_year": ...}` in its `GRAINS` entry.

## Market data

Weekly closes from the Yahoo Finance chart API, cached in `data/raw/external/yahoo_<symbol>.json`:

| Symbol | Series | Used for |
|---|---|---|
| `ZC=F` | CBOT corn, US cents/bu | Feed page: US corn delivered to southern Alberta (CBOT + an editable basis and freight) |
| `ZS=F`, `ZL=F`, `ZM=F` | CBOT soybeans, soybean oil (US cents/lb), soybean meal (US$/short ton) | Canola forecast price features |
| `CAD=X` | Canadian dollars per US dollar | Both |

There is no free history for ICE canola futures (Yahoo's `RS=F` is empty), so canola's own price comes from
StatCan's monthly farm price, lagged to its release date.

## Saskatchewan Crop Planning Guide

Saskatchewan Agriculture's per-acre crop budgets, published each January: target yield, expected price, variable and
total costs by crop and soil zone. `src/crop_guide.py` parses the PDFs (2013 on) into
`reference/sk_crop_planning_guide.csv`. The margins page uses the Dark Brown zone, stubble seeded, from 2017, when the
guide moved to a higher-input system; earlier budgets are not comparable. In 2020 it moved to 80th-percentile target
yields.

- **Margin over variable costs:** Saskatchewan farm price × trend yield (average of the five previous Saskatchewan
  harvests), less the guide's variable costs per acre. April (seeding) and August (harvest) prices use the same
  yield, so the change between them is price alone.

The guide's cost lines (seed, fertilizer N/P/S, herbicides, fuel, depreciation, land investment and so on) are also
parsed into the same CSV (`c_*` columns), and each budget's lines must add up to its printed variable and total
expenses.

## Provincial crop cost budgets (SK, AB, MB)

`src/crop_costs.py` puts three provinces' per-acre crop budgets in one long file, `reference/crop_costs.csv`
(province, year, zone, crop, the guide's crop name, line, category, value; plus `total_variable` and `total` rows),
for the cost tables on the margins page:

- **Saskatchewan:** the Crop Planning Guide lines above, 2014 on, by soil zone.
- **Alberta:** Cropping Alternatives (AgriProfit$), 2014 on, by soil zone (Brown, Dark Brown, Black, Grey-Wooded,
  Peace Region, Irrigated), from [open.alberta.ca](https://open.alberta.ca/dataset/64f607fb-d73c-407d-aa60-1f112be29777),
  which keeps every year. 2019's tables are images and are left out. Some 2024-2025 pages space every letter apart;
  the parser rebuilds their words. Capital costs (rent, depreciation, interest, licences) are per acre for the whole
  farm, the same for every crop in a zone; where the guide prints adjusted capital costs (78% of the total in
  2014-2016, 99% in 2017-2025) each capital line is scaled to them, and the total cost per unit × yield checks it.
  The 2016 Black, Dark Brown and Grey-Wooded capital lines don't add up to the guide's own total, so those keep the
  total unsplit. Dark Brown lentils' cost per lb fits no yield the guide prints (every year); their lines do add up,
  so they are kept.
- **Manitoba:** Cost of Production – Crops, 2018 on, province-wide. Manitoba hosts only the current year at a fixed
  URL, so earlier years are Internet Archive copies (`MB_ARCHIVE` in the script); the script files a new year's
  guide under the year it names. Storage counts as operating from 2021 and as fixed before (the totals decide);
  owner labour and living is a fixed cost.

Each source keeps its own totals (variable = SK total variable expenses, AB total direct expense, MB total
operating), and each line also gets a shared category (seed, fertilizer, chemicals, fuel, machinery, labour,
insurance, interest, other variable; land, machinery and buildings, other fixed). The guides define costs
differently: SK leaves out owner labour, MB adds it, AB counts paid and unpaid labour and trucking in direct costs.

## Data files

Each page loads its own `data.json` (the canola page also `forecast.json`, the margins page `costs.json`) from `dashboard/<page>/`, copied
into `docs/` by `src/build_site.py`. All are generated; don't edit them. Every file has a `meta` block with the
current crop year, latest CGC week, week-ending date and build date.

**Weekly series format:** `{series: {crop_year: [52 values]}}`, crop-year-to-date for flows and week-end levels for
stocks; `null` for weeks not yet reported.

| File | Built by | Main keys |
|---|---|---|
| `dashboard/data.json` (overview) | `dashboard_data.py` | `grains`, `deliveries`, `stocks`, `province`, `channel`, `province_weekly`, `exports`, `process`, `elevator_deliveries`, `elevator_shipments` (into and out of country elevators), `production`, `groups` |
| `dashboard/<crop>/data.json` | `grain_data.py` | `flows` (deliveries, process, feed, exports and receipts by port, Thunder Bay disposition, elevator throughput, eastern exports), `stocks`, `province`, `channel`, `production`, `grades`; `meta` holds the page's title, lede, notes and settings |
| `dashboard/canola/forecast.json` | `canola_forecast.py` | `weekly` and `full_year` forecasts for crush and exports, `supply`, backtest results |
| `dashboard/feed/data.json` | `feed_data.py`, `feed_model.py` | `demand_model` (by crop year: `by_region` grain kt incl. `corn_ca` / `corn_us`, `by_group` barley-equivalent kt, `drivers`, `base_mix`, `relative_price`, `availability`, `prices`, `corn_origin`, `meta`), `demand_model_meta` (rates, elasticities, supply), `regional_feed` (StatCan split by region), `prices` (Alberta, `ontario`, CBOT, FX), `panel` (StatCan by crop year); per crop year also `meals`, `meals_gross`, `meal_credit`, `meals_by_group` (soybean and canola meal kt); `meal_supply` (apparent domestic meal use), `dgs_ratios` (co-product displacement) |
| `dashboard/margins/data.json` | `margins_data.py` | `deliveries`, `production` and `margins` (`rows` by crop and year, `now`) |
| `dashboard/margins/costs.json` | `margins_data.py`, `crop_costs.py` | `categories`, `provinces` (name, source, zones, lines), `crops`, `series` by `province\|zone\|crop`: `y`, `var`, `tot`, `cat` (per year, in `categories` order), `lines` (per year, in the province's `lines` order) |
| `dashboard/methods/data.json` | `methods_data.py` | `revisions`: CGC's revision gap (crop-year total against the sum of its weekly rows) by main flow, this year and the five before at the same week and in full, plus `flags` for crops outside their own range |

Series definitions inside each file are in the building script's module docstring.

## Reference files

Hand-curated inputs, in git:

- `reference/statcan_canola_vintages.csv`: StatCan's in-season canola production estimates as released (harvest
  year, release date, Mt, survey, link).
- `reference/sk_crop_planning_guide.csv`: the parsed Crop Planning Guide budgets, with their cost lines.
- `reference/crop_costs.csv`: per-acre crop budgets for SK, AB and MB, line by line (`src/crop_costs.py`).
- `reference/mlb_seasons.csv`: per MLB regular season, games played, league attendance, and Toronto Blue Jays home
  games and fans at Rogers Centre (2020: none, the Jays played in Buffalo without fans; 2021: 36 Toronto games, summed
  from box scores). Built by `src/mlb.py` from the MLB Stats API; rerun it each October. Used on the mustard page with
  StatCan's domestic use of mustard seed (32-10-0013 "other domestic disappearance", a residual, published from
  2018-19; earlier years are suppressed). The ballpark mustard amounts (hot dogs, grams, seed share) are assumptions
  in `BALLPARK` in `src/grain_data.py`.
- `reference/statcan_livestock_feed_1999.csv`: StatCan's per-animal feed rates by province, livestock subclass and
  ingredient (t per head per year; poultry per bird), from table 7 of the Livestock Feed Requirements Study 1999–2001.
  Blank values are suppressed in the source; the model uses the Canada rate for them.
- `reference/alberta_beef_lca_rations.csv`: an Alberta feedlot nutritionist's generic rations for calf-fed and yearling
  cattle, diet by diet (days, barley as fed in lb per head, start and end weight), from Appendix D of the Alberta beef
  life cycle study (Conestoga-Rovers & Associates for Alberta Agriculture, Phase 1, 2010). Used only to check the feed
  model's feedlot rates.
- `reference/nbsa_2021_rations.csv`: western rations from Appendix D (Tables D-2 to D-6) of the National Beef
  Sustainability Assessment (Groupe AGÉCO for the Canadian Roundtable for Sustainable Beef, 2023, reference year 2021;
  Gowans Feed's typical rations): per stage and sex, on-feed days, dry-matter intake (% of body weight), start, mid and
  end weight (lb), and the dry-matter shares (%) of barley, corn, wheat, oats, screenings and distillers' grains.
  Used to check the feed model's feedlot rates and to set the high end of the feedlot-grain range and the low ends of
  the western cow and bull grain ranges.

## Licence

CGC and Statistics Canada data are used under the
[Open Government Licence – Canada](https://open.canada.ca/en/open-government-licence-canada). CBOT futures and
USD/CAD are from Yahoo Finance. The Saskatchewan Crop Planning Guide is published by the Government of
Saskatchewan; the Manitoba cost-of-production guides by the Government of Manitoba; the dairy feed cost brief by
the Government of Alberta; Cropping Alternatives by the Government of Alberta.
