# CGC Grain Dashboards

Market analysis of Canadian grains, oilseeds and pulses for commodity analysts and traders. The dashboards are built
from the Canadian Grain Commission's weekly
[Grain Statistics Weekly](https://www.canada.ca/en/grain-commission/services/statistics/grain-statistics-weekly.html)
(Western Canada), with Statistics Canada crop, livestock and price data and CBOT futures. Crop years run from 2013-14
to the present.

**Live site:** https://gabrielfolk.github.io/cgc-grain-dashboards/

- [DATA.md](DATA.md): sources, definitions, data quirks and what each page's data file holds
- [reports/canola_forecast.md](reports/canola_forecast.md), [reports/feed_estimate.md](reports/feed_estimate.md):
  forecast methods and backtests
- [TODO.md](TODO.md): next steps and dated reminders

## The dashboards

| Page | Path | What it answers |
|---|---|---|
| **Overview** | `/` | What are farmers doing across all 15 crops? In order: the all-crops weekly flash (deliveries, elevator shipments, exports, processing, stocks, sized to crop), selling pace sized to the crop with the licensed-system share and crop mix, a 13-year heatmap, cross-crop Things to watch (elevators, exports, stocks, ports, Thunder Bay), then all crops combined this year (deliveries, stocks, elevator shipments and net build, deliveries by province). Pace across crops (15 small charts or a table) and past crop years are folded, one click away. |
| **Crop pages** (15) | `/wheat/`, `/canola/`, `/durum/`, `/barley/`, `/peas/`, `/oats/`, `/lentils/`, `/soybeans/`, `/corn/`, `/flaxseed/`, `/rye/`, `/beans/`, `/canaryseed/`, `/chickpeas/`, `/mustard/` | One crop from farm to use: generated Things to watch cards, weekly flash, pace math, farmer selling (pace sized to the crop, rank, projection, direct-to-processor and province shares), deliveries by province this week, country elevator throughput (net build, weeks of cover), port terminals (Pacific receipts vs exports, weeks of cover, Thunder Bay before freeze-up, export grade mix), exports by port, processing, feed and stocks. Canola adds a backtested crush and export forecast. |
| **Feed Grains** | `/feed/` | Our own estimate of domestic feed use by commodity (barley, wheat, durum, oats, Canadian and US corn) for West (MB, SK, AB, BC) and East (Ontario, Quebec and the Atlantic provinces), every crop year from 2012-13, and how we got there: animal numbers and slaughter set the grain energy needed, price and availability split it across grains, and corn is split by origin. Also soybean and canola meal fed, against apparent domestic use (crush + imports − exports). StatCan's residual feed figure is shown alongside for reference. |
| **Methods** | `/methods/` | What every series means and how every derived number is calculated, for all pages. Each page's own notes keep only what is specific to it, and its formula lines ("= 7,915 kt delivered ÷ 26,482 kt western crop") link to the entry here. |
| **Production Estimates** | `/production/` | What did StatCan's latest production estimate change? Each crop against the previous release, last year and the 5-yr average, by region (Canada, West, MB, SK, AB, ON, QC); the change split into harvested area and yield; the revision by province; and how far the November survey has moved the in-season estimate, and final figures have moved November, 2015 on. |
| **Exports vs StatCan** | `/exports/` | How much of Canada's grain exports does CGC count? CGC's monthly report of exports from licensed facilities against StatCan's monthly customs-based exports (CIMT), month by month from Aug 2015, 14 crops: the gap by month, crop year and 12 months, split into exports to the US and elsewhere, with CGC by exit (terminals, elevators direct, containers); and each crop by destination country (12 months or any crop year, with change on the year before). |
| **Producer Margins** | `/margins/` | What does an acre of each crop earn after variable costs, at seeding (April) and harvest (August) prices, and are farmers selling faster where margins are good? Saskatchewan budgets, 9 crops, 2017 on. Also what an acre costs to grow: variable, fixed and total costs every year, by cost line (seed, fertilizer, chemicals, fuel ...), from the Saskatchewan, Alberta and Manitoba crop budgets. Delivery detail is on the crop pages. |

Every page has summary tiles or cards, a weekly flash table (with a copy-to-spreadsheet button) and charts.
Methodology notes are at the foot of each page.

## How it fits together

```
CGC weekly CSVs ──> src/ingest.py ──> data/processed/gsw.parquet
                                           │
                                     src/db.py (DuckDB views: gsw, producer_deliveries, commercial_stocks)
                                           │
StatCan tables, CBOT/FX (Yahoo),     ┌─────┴──────────────────────────────────────────┐
CGC quality pages ──> src/external.py│                                                │
   (cached in data/raw/external/)    ├─ src/dashboard_data.py  ─> dashboard/data.json  │ overview
                                     ├─ src/grain_data.py      ─> dashboard/<crop>/    │ crop pages (template)
                                     ├─ src/canola_forecast.py ─> dashboard/canola/forecast.json
                                     ├─ src/feed_data.py       ─> dashboard/feed/data.json
                                     │    (+ src/feed_model.py, feed demand model)
                                     ├─ src/exports_data.py    ─> dashboard/exports/data.json (CGC monthly vs StatCan customs exports)
                                     └─ src/methods_data.py    ─> dashboard/methods/data.json (CGC revision gaps)
                                                   │
                                       src/build_site.py ─> docs/ ─> GitHub Pages

SK Crop Planning Guide PDFs ──> src/crop_guide.py ──> reference/sk_crop_planning_guide.csv
                                                             │
                              src/margins.py (+ StatCan prices, yields) ──> src/margins_data.py ──> dashboard/margins/data.json
AB Cropping Alternatives, MB Cost of Production PDFs (+ SK guide CSV)
                           ──> src/crop_costs.py ──> reference/crop_costs.csv ──> src/margins_data.py ──> dashboard/margins/costs.json
```

- **Pages are static HTML** that load their own `data.json`, with no server, framework or build step for the
  front end. All charts are hand-drawn SVG; the only external resource is Google Fonts.
- **Every number and every insight is computed from the data.** Things to watch cards, summary notes and
  rankings are generated in the page's script at load time, so they update with each refresh. Nothing on a page is
  written by hand for a particular week.
- **Every page dates its inputs.** An "Inputs:" line under the title names each source with how far its data runs
  and when it was last updated (`src/inputs.py`; StatCan update dates come from StatCan's table metadata).
- **`src/build_site.py`** wraps each page in a full HTML document, adds the navigation bar and favicon, and writes
  `docs/`.
- **GitHub Pages** serves `docs/` from `main`, and the site updates about a minute after a push.

## Setup

Python 3.10+.

```sh
python3 -m venv .venv
.venv/bin/pip install -r requirements.txt
.venv/bin/pip install -r requirements-check.txt   # Playwright, for the render check (uses your Google Chrome)
.venv/bin/python src/ingest.py        # downloads ~230 MB of CGC CSVs on first run
```

`data/` (raw downloads, caches and the processed parquet) and `.venv/` are not in git. `src/ingest.py` rebuilds the
CGC data, and each script downloads the StatCan tables and market series it needs on first use.

## Weekly refresh

CGC publishes on Thursdays. The refresh runs itself: the **Weekly refresh** GitHub Action
(`.github/workflows/weekly-refresh.yml`) runs Thursday 23:00 UTC, with retries Friday and Monday 14:00 UTC. Each run
calls `src/weekly_refresh.py`, which:

1. re-downloads every source (`external.py --refresh`: StatCan, AAFC, USDA, CBOT and USD/CAD), then CGC
   (`ingest.py`, with the checks below);
2. stops quietly if there is no new CGC week and no source other than the market series changed;
3. otherwise rebuilds every page and runs the render check (`src/check_site.py`), then commits `docs/`,
   `dashboard/` and `reports/` and pushes. The commit message says what changed.

A failed run publishes nothing (the site keeps the last good build) and opens a GitHub issue labelled
`refresh-failed`, or comments on the open one, with the summary and a link to the log. It fails if a download breaks,
CGC's file fails the ingest checks, a page fails the render check, or there is still no new CGC week once the latest
is more than 11 days old (a missed week or a moved file; the combined Christmas report also trips this once a year).
If Yahoo refuses a request, the cached market series are kept and the summary says so.

To run it now, or to republish when nothing new came in: Actions > Weekly refresh > Run workflow (tick **force**).
Locally, `.venv/bin/python src/weekly_refresh.py [--force]` does the same, without committing. A StatCan table that
changes is listed in the commit message; if it is a canola production estimate, add it to
`reference/statcan_canola_vintages.csv` (see below).

The same steps by hand:

```sh
.venv/bin/python src/external.py --markets  # CBOT corn and soy complex, USD/CAD (quick)
.venv/bin/python src/ingest.py              # re-downloads the current crop year only
.venv/bin/python src/dashboard_data.py      # overview
.venv/bin/python src/grain_data.py          # crop pages
.venv/bin/python src/canola_forecast.py
.venv/bin/python src/feed_data.py
.venv/bin/python src/margins_data.py        # uses the overview's deliveries, so run after dashboard_data.py
.venv/bin/python src/build_site.py
.venv/bin/python src/check_site.py          # render check of every page in docs/
git add -A && git commit -m "Weekly refresh: week N" && git push
```

`src/ingest.py` checks the current crop year before writing anything. It stops, and keeps the last good data, if
CGC repeats a week, a week-ending date doesn't advance, a week is missing (other than the Christmas combined report),
or deliveries, shipments, crush or exports fall by more than 2%. If that happens, compare the CSV with CGC's weekly
Excel report and rerun once CGC fixes the file. It warns if the latest week is more than 11 days old, which usually
means a missed week or a moved file. On the site, every page that uses CGC data shows a notice when its week is more
than 11 days old.

Before pushing, preview the site and check it (see [Checking a build](#checking-a-build)).

### Other updates

- **After any StatCan release** (production estimates, stocks, supply and disposition, livestock, farm prices):
  run `.venv/bin/python src/external.py --refresh`, which re-downloads every cached StatCan table and market series,
  then the weekly steps from `dashboard_data.py` on. Scripts only download what is missing, so without this, cached
  tables never update.
- **StatCan production releases** are recorded automatically: `production_data.py` snapshots 32-10-0359 for the
  current harvest whenever StatCan has updated it and the numbers changed, and the weekly refresh commits
  `reference/statcan_production_estimates.csv`. If StatCan's full-table zip is older than the release (it lags by
  some hours), `external.py` fills in the latest periods from the per-series API and says so in the refresh summary.
- **StatCan in-season canola estimates** (late August, mid-September): also add a row to
  `reference/statcan_canola_vintages.csv` (harvest year, release date, Mt, survey, link to The Daily). The canola
  forecast's backtest uses these as they were published. The refresh summary says when one is due. The early-December
  November survey needs no row: from then on the forecast reads the table, and its release date comes from
  `reference/statcan_production_estimates.csv`.
- **Each January,** when Saskatchewan Agriculture publishes the new Crop Planning Guide: add its format id to
  `FORMAT_IDS` in `src/crop_guide.py` (Publications Centre archive, product 122661), then run
  `.venv/bin/python src/crop_guide.py`, `src/crop_costs.py`, `src/margins_data.py` and `src/build_site.py`. The parser
  checks every budget against the guide's own arithmetic and stops if a column fails.
- **Alberta and Manitoba cost budgets** (Cropping Alternatives, usually February; Cost of Production – Crops,
  January): `.venv/bin/python src/crop_costs.py` downloads any new Alberta edition from open.alberta.ca and Manitoba's
  current guide (filed under the year it names), and lists any budget whose lines don't add up; then
  `src/margins_data.py` and `src/build_site.py`. Commit `reference/crop_costs.csv`.

Dated reminders (for example, when StatCan's August farm prices come out) are in [TODO.md](TODO.md).

## Checking a build

`.venv/bin/python src/check_site.py` loads every page in headless Chrome at desktop and phone width (390 px). It
fails on a script or console error, a file that fails to load, a visible chart, table or card block that is empty,
or a page that scrolls sideways at phone width. The scheduled refresh runs it before publishing. For a closer look:

```sh
cd docs && ../.venv/bin/python -m http.server 8000     # then open http://localhost:8000/
```

- Open each page you changed and the browser console: no script errors, and no empty charts, tables or cards.
- Check the numbers you touched against the source rows (see [DATA.md](DATA.md) for what each series is).
- Check at phone width (about 390 px): the page must not scroll sideways; wide tables scroll inside their frame.

`dashboard/` can be previewed the same way. Links between pages are relative, so they work there too; only the
built site in `docs/` has the navigation bar.

## Project layout

```
src/
  ingest.py          download and clean CGC Grain Statistics Weekly into data/processed/gsw.parquet
  db.py              DuckDB views over the cleaned data, plus the Canada Eastern grade filter
  external.py        StatCan tables, Yahoo futures and FX, CGC harvest-quality pages (cached in data/raw/external/)
  dashboard_data.py  data for the overview page
  grain_data.py      data for the crop pages, plus crop settings (GRAINS), province/channel splits and production
  canola_forecast.py canola crush and export forecast, with backtest
  feed_data.py       data for the feed page: model inputs (prices, availability, elasticities), corn by origin, StatCan's residual and its regional split
  feed_model.py      feed demand model: animals x feeding rates by province, class and grain
  crop_guide.py      parse the Saskatchewan Crop Planning Guide PDFs into per-acre budgets
  margins.py         producer margins by crop (price x trend yield - guide costs)
  margins_data.py    data for the Producer Margins page (margins plus deliveries of the same crops)
  production_data.py data for the Production Estimates page; records each new StatCan production release in
                     reference/statcan_production_estimates.csv (the table keeps only the latest figure)
  build_site.py      builds docs/ (HTML wrapper, navigation bar, favicons)
  check_site.py      render check: every page in headless Chrome, at desktop and phone width
  weekly_refresh.py  the whole refresh (downloads, build, check); what the scheduled GitHub Action runs
  mlb.py             builds reference/mlb_seasons.csv (MLB games, attendance, Blue Jays in Toronto) for the mustard page
dashboard/
  index.html         overview page (edited directly)
  pipeline.html      crop page template: edit this, not dashboard/<crop>/index.html
  <crop>/            generated page copy plus data.json per crop
  feed/index.html    Feed Grains page (edited directly)
  margins/index.html Producer Margins page (edited directly)
  methods/index.html Methods page: shared definitions and formulas (edited directly, no data)
reports/             forecast and estimate write-ups (canola_forecast.md, feed_estimate.md)
reference/           hand-curated inputs: StatCan in-season canola estimates (with sources), the parsed
                     Crop Planning Guide budgets (sk_crop_planning_guide.csv) and StatCan's 1999 per-animal
                     feed rates (statcan_livestock_feed_1999.csv)
docs/                built site, served by GitHub Pages (generated; don't edit)
DATA.md              sources, definitions and data file contents
TODO.md              next steps
```

Each script's module docstring explains what it builds, how to run it and its method.

## Making changes

**Common changes:**
- **Add a crop page:** add an entry to `GRAINS` (and its StatCan name to `STATCAN_CROPS`) in `src/grain_data.py`,
  then add its slug to `NAV` (top level or in the Special Crops menu; optionally `CROP_COLORS`) in
  `src/build_site.py`. The overview links to it automatically.
- **Add an analysis page:** create `dashboard/<name>/index.html` and its data script, and add it to `NAV` and
  `LABELS` in `src/build_site.py`. A cross-crop theme gets its own page; the overview stays all-crops only.
- **Change every crop page:** edit `dashboard/pipeline.html`, then run `src/grain_data.py` to copy it out.

**Conventions:**
- **Reorganize freely, but don't drop an existing analysis** when moving things between pages.
- **Write insights as rules over the data,** not as text about this week. A Things to watch card is a threshold and
  wording that adapt to direction; check it against every crop for misfires.
- **Confirm a series' definition from the source before labelling it.** CGC's definitions are in the explanatory
  notes of its old PDF weekly reports, not in the CSVs. Ask whether a new series is a subset of something already
  counted, and whether it covers Western Canada only. See [DATA.md](DATA.md).
- **Backtest every estimate year by year on earlier years only,** against simple baselines (last year, 5-year
  average, pace), and publish the results even when a baseline wins. Don't pick a method just because it scored best
  on a handful of test years, and keep data an analyst wouldn't have had at the time (such as final production) out
  of backtests.
- **Pages are for analysts and traders:** dense, copyable flash tables, trade terms, terse copy, method in the notes
  at the foot of the page. Factual interpretation, no trading advice.
- **Page, section and chart titles are title case** (applied by the site stylesheet); generated card headlines stay
  as sentences.
