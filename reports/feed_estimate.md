# Feed use: our estimate by commodity, and StatCan's residual

Built by `.venv/bin/python src/feed_data.py` (with `src/feed_model.py`) into `dashboard/feed/data.json` and shown
on the Feed Grains page. Figures below are from the 2026-27 build (CGC week 16, built 2026-11-30; StatCan tables as of November 2026; co-product credit, protein meals and Quebec meal rates added 2026-11-30; cattle rates updated 2026-11-26, calf-fed share and cattle ranges from the National Beef Sustainability Assessment the same day).

The page has one estimate, the model in Part 1: domestic feed use by commodity (barley, wheat, durum, oats,
Canadian and US corn) for Western and Eastern Canada, and how it is built. StatCan's "animal feed, waste and
dockage", the residual of its supply and disposition balance, is shown next to it as the reference (Part 2).

# Part 1: Feed demand model

`src/feed_model.py`, with inputs assembled in `src/feed_data.py`. Three steps, by province and livestock class:

1. **Grain energy needed** = animals × grain fed per head (barley-equivalent), less co-products. Animal numbers
   include slaughter and live exports for cattle on feed; grain per fed animal moves with carcass weight.
2. **Split across grains** (barley, wheat ex-durum, durum, oats, corn) from each class's ration, shifted by relative
   energy-adjusted price and by availability (supply).
3. **Corn by origin:** Canadian-grown or US imports.
4. **Protein meals:** soybean and canola meal at the 1999 rates per head, less what co-products replace.

**The model takes nothing from any agency's feed figures** (since 2026-11-26; the StatCan residual was dropped
2026-10-06). StatCan's "animal feed, waste and dockage" is the balancing item of its supply and disposition tables;
StatCan's farm survey of grain fed on farms and CGC's elevator shipments for domestic feed are measured but partial,
and they don't reconcile with each other (see Measured comparisons). All three are shown only for comparison. Inputs
are fundamentals: animal inventories, slaughter, trade, production, stocks and prices, and published feeding rates
and rations.

## Feeding rates

**Base:** StatCan, [Livestock Feed Requirements Study 1999–2001](https://www150.statcan.gc.ca/n1/pub/23-501-x/23-501-x2003001-eng.pdf)
(catalogue 23-501-X, table 7), the latest edition (January 2003). Grain fed per animal by class, province and
ingredient, supplied by provincial livestock specialists, the Animal Nutrition Association of Canada, marketing
boards and feed mills, "meant to reflect what was actually fed". Saved in `reference/statcan_livestock_feed_1999.csv`.

**Updated where feeding has changed:**

| Class | Rate | Source |
|---|---|---|
| Cattle on feed | fed cattle marketed × days on feed (West 191, see Animal numbers) × 18.5 lb barley/day | [Manitoba Agriculture, Cost of Production: Beef Feedlot Finishing (2026)](https://www.gov.mb.ca/agriculture/farm-management/cost-production/pubs/cop-beef-feedlot-finishing.pdf): 18.5 lb/day rolled barley |
| Backgrounders (feeder and stocker operations, January 1) | 6.5 lb barley/day for 160 days | [Manitoba Agriculture, Cost of Production: Beef Backgrounding (2026)](https://www.gov.mb.ca/agriculture/farm-management/cost-production/pubs/cop-beef-backgrounding.pdf): 5 to 8 lb/day, 500 to 900 lb |
| Hogs | 1999 rate × 1.09 finishing, × 0.56 nursery, × 1.25 sows | [Manitoba Agriculture, Cost of Production: Swine Farrow-Finish (2025)](https://www.gov.mb.ca/agriculture/farm-management/cost-production/pubs/cop-swine-farrow-finish.pdf): 279.3 kg feed per pig grown 26 to 123 kg, 33.2 kg nursery, sows 3.0 kg/day dry and 6.5 kg/day lactating; against Manitoba's 1999 rates |
| Dairy cows | 1999 rate × milk sold per cow against 1999 (+55% by 2025) | StatCan 32-10-0113 and 32-10-0130. [Alberta Agriculture, Dairy Feed Costs (2021)](https://open.alberta.ca/dataset/bd8da099-da84-4544-8613-bb64e79712ab/resource/019a53b4-3f5c-4a3d-b17c-55d0d823ef45/download/af-explained-in-brief-dairy-feed-costs-dairy-2-2021-01.pdf): milk per kg of concentrate flat at 2.2 litres, 1997–2019 |
| Broilers, turkeys | 1999 rate per kg of meat produced | StatCan 32-10-0117 (1999 kg per bird by province) |
| Western bulls | 7 lb barley/day for 120 days = 381 kg, at the 1999 provincial grain mix | [Manitoba Agriculture, Cost of Production 2027: Beef Cow-Calf](https://www.manitoba.ca/agriculture/farm-management/cost-production/pubs/cop-beef-150-cow-calf.pdf) and [Beef Replacement Heifer](https://www.manitoba.ca/agriculture/farm-management/cost-production/pubs/cop-beef-bred-heifer.pdf) (September 2026) |
| Western replacement heifers | 6.5 lb barley/day for 224 days, weaning (550 lb) to bred (1,200 lb) = 660 kg, at the 1999 provincial grain mix | same |
| Beef cows, eastern bulls and heifers, veal calves, layers, sheep | 1999 rate | Beef cows checked against the 2027 Manitoba guides: 131 kg of barley a winter on a hay ration, 184 kg on corn silage, against the 1999 rates of 175 kg (Manitoba), 118 (Saskatchewan) and 247 (Alberta) |

Horses, other poultry and fish are left out (no current counts; under 0.4 Mt in 1999).

The per-animal amounts have held up. For example, the 2026 Manitoba feedlot guide works out to 1.94 t of barley per
finished steer, against Alberta's 1999 rate of 2.01 t of complete ration (1.77 t of the four feed grains, the rest
protein meal, peas and screenings). The 2025 hog guide comes to about 360 kg of feed per
market pig, against about 358 kg in 1999: heavier pigs have been offset by better feed conversion. The *mix* has
changed more (see below).

## Animal numbers

| Class | StatCan table | Basis |
|---|---|---|
| Cattle by class, cattle on feeding and on feeder/stocker operations | 32-10-0130 | crop-year average of July 1 and January 1 (backgrounders: January 1) |
| Sows, boars | 32-10-0160 | July 1 and January 1 |
| Pig crop; pigs finished in province = pig crop + interprovincial imports − interprovincial and international exports − deaths | 32-10-0200 | July to June (half-years); not yet published: the latest July–June × AAFC weekly hog slaughter growth |
| Chicken and turkey meat | 32-10-0117 | calendar year put on the crop year with AAFC weekly poultry slaughter by region (eviscerated weight); Atlantic split NB/NS at 2010 shares |
| Milk sold per dairy cow | 32-10-0113 | August to July, or the latest twelve months |
| Layers | 32-10-0121 | August-to-July average, or the latest twelve months |
| Veal calves | 32-10-0125 (Canada), split by the 1999 provincial shares | calendar year |
| Sheep | 32-10-0129 | July 1 and January 1 |

**Cattle on feed from slaughter.** Fed cattle marketed = cattle slaughter + the live exports that go to US slaughter,
July to June, by province (StatCan 32-10-0139), × the steer and heifer share of slaughter.
- **Exports:** only the share going to US slaughter counts; feeder and breeding cattle sent south are finished
  there. The share is from USDA ERS monthly US imports from Canada by class: 59% in 2013-14 (a heavy feeder-export
  year), 78% in 2025-26.
- **Steer and heifer share:** West 85.8%, East 82.6% (AAFC federally inspected slaughter, January 1 to June 7, 2025:
  West 984,649 steers and heifers and 163,245 cows and bulls; East 254,965 and 53,634), moved each crop year by the
  national share in AAFC's weekly federally inspected slaughter against the same period.
- **Days on feed, West: 191** (since 2026-11-26), from [Canfax for the Beef Cattle Research Council, Priority Area Review: Feed Grains & Feed Efficiency (June 2017)](https://www.beefresearch.ca/files/pdf/bcrc_feed_grain_and_feed_efficiency_priority_area_review_june2017.pdf), Table 8: calf-feds go
  from 550 to 1,325 lb over 238 days, yearlings from 850 to 1,400 lb over 153 days. Weighted 45% calf-fed, Canfax's 2021
  split from Alberta and Saskatchewan placement weights, given in the
  [National Beef Sustainability Assessment (Groupe AGÉCO for the Canadian Roundtable for Sustainable Beef, 2023)](https://crsb.ca/wp-content/uploads/2023/11/FULL-REPORT_CRSB-Environmental-Social-Assessment_FINAL.pdf)
  (the 2017 review had 35%): 0.45 × 238 + 0.55 × 153 = 191.25. That gives 1.60 t of barley per fed animal before the
  carcass-weight factor. StatCan's inventories give 172 days
  (average cattle on feeding operations × 365 ÷ fed cattle marketed, 2012-13 to 2025-26), now the low end of the
  range. **East: 141 days,** from the inventories (133 before feeder exports were taken out). The year-to-year change
  follows marketings. When a crop year's marketings aren't out yet, last year's
are moved by the July 1 cattle on feeding operations, province by province. For 2026-27 that is +15% in the West:
Alberta reported 900k head on feeding operations at July 1, 2026, against 777k a year earlier.

For the current crop year, January inventories aren't out yet (July only). Hogs and poultry run to AAFC's latest weekly
slaughter (late September 2026 in this build); milk and layers to the latest StatCan month.

## Finishing weights

Grain per fed animal moves with carcass weight (StatCan average cold dressed weight: 32-10-0125 cattle,
32-10-0126 hogs), in proportion: heavier finished animals eat more.

- **Feedlot cattle:** against the average over the model's years, since days on feed are calibrated on that
  average. Carcasses rose from 367 kg (2014) to 410 kg (2025); 2025-26 and 2026-27 are 6% above the average.
- **Finishing pigs:** against 2025, the year of the Manitoba hog guide the rates come from. Carcasses rose from
  94 kg (2012) to 106 kg (2025), so earlier years are up to 11% lower.
- A crop year uses the average of its two calendar years where published, else the latest year.
- Proportional scaling is conservative: the extra weight is put on at the end of the feeding period, when
  feed per kg of gain is highest.

## Hay shortfall

When hay is short, cows and backgrounders are fed grain instead. Western tame hay (32-10-0359, MB, SK, AB, BC) per
beef cow averages 3.9 t; in 2021-22 it fell to 2.2 t.

- Extra grain = (average hay per cow − this year's) × beef cows × **0.19 t of barley per t of hay short**, at the
  western cattle mix, reported as its own livestock group. Nothing is added when hay is at or above average.
- The rate is from Saskatchewan Agriculture's *Beef Cow Rations and Winter Feeding Guidelines* (2021): a 1,400 lb cow
  in mid-pregnancy eats 30 lb of alfalfa-grass hay a day, or 9 lb of hay + 18 lb of straw + 4 lb of barley. So 21 lb
  of hay is replaced by straw and 4 lb of barley (4/21 = 0.19). (Until 2026-10-06 the rate was fitted on StatCan's
  residual, 0.47.) A drought that also cuts straw would push the real rate higher.
- 2021-22 gets 1.1 Mt of extra grain; 2026-27, 0.4 Mt. **The 2026 hay crop isn't published yet**, so 2026-27
  repeats 2025's hay per cow (3.3 t, short); StatCan's November survey will replace it.
- Western only. The East's cow herd is small (0.4 million beef cows against 3.1 million).

## Crop quality: not added

A feed-grade supply index (the share of each crop grading feed) is the right fix for wheat in bad-quality years, but
no consistent series exists for 2012 onward:
- CGC's harvest-sample feed shares are published only from 2021 (degrading-factors pages; the 2024+ reports moved).
  The 2012–2020 reports give sample counts for the top grades only.
- CGC terminal receipts by grade: the low-grade share of western wheat falls from 10–19% to about 1% after 2020-21,
  a break in grading or handling, not better crops; durum misses 2016-17. Downgraded grain is fed at home and
  doesn't reach export terminals.
- Alberta's milling-against-feed wheat price spread breaks the same way: "other" wheat has been priced above milling
  wheat since 2021-22.

## Co-products

Distillers' grains (dry-grind ethanol) and corn gluten feed (wet milling) replace grain and protein meal in rations
(since 2026-11-30; before that, grain only, at 1.0 barley-equivalent a tonne):

- **East:** Canada's corn for food and industrial use (32-10-0014), about 5.9 Mt, almost all in Ontario and Quebec.
- **West:** industrial use of wheat excluding durum (32-10-0013, prairie ethanol), 0.36 to 0.57 Mt.
- Each × **0.30 t of co-product per t of grain** (a 56 lb bushel of corn yields about 17 lb of distillers' grains). A
  crop year not yet published repeats the latest.
- The co-product goes to each livestock class in proportion to its grain energy, and replaces corn (at corn's energy,
  1.12 barley-equivalent) and protein meal at that class's ratio, kg per kg (`feed_model.DGS_RATIOS`):

  | Group | Corn | Protein meal | Source |
  |---|---|---|---|
  | Beef (feedlot, cow herd), sheep | 1.20 | 0 (0.05 urea) | Argonne National Laboratory (Arora, Wu and Wang, 2008), via summaries |
  | Dairy | 0.731 | 0.633 | Argonne, as quoted by USDA ERS |
  | Hogs | 0.67 | 0.24 | corn: 0.65–0.69 at 10–29% inclusion, a grow-finish study in *Sustainability*; meal: Shurson's maximal-inclusion swine value, as quoted by ICCT |
  | Poultry | 0.59 | 0.45 | Argonne, via summaries |

  Sources: [Arora, Wu and Wang, Argonne National Laboratory (2008)](https://www.osti.gov/servlets/purl/1004867);
  [USDA ERS, Estimating the Substitution of Distillers' Grains for Corn and Soybean Meal](https://www.ers.usda.gov/media/9423/fds-11i01.pdf?v=55065);
  [ICCT, US DDGS (2012)](https://theicct.org/wp-content/uploads/2021/06/ICCT_US-DDGS_May2012.pdf) (Shurson's US average,
  0.554 corn and 0.072 soybean meal, the low end of the range); [DDGS in grow-finish swine diets, *Sustainability*](https://scholars.cityu.edu.hk/ws/portalfiles/portal/99223017/sustainability_14_01161.pdf).

  **The ratios are second-hand.** Argonne's report could not be read (its PDF is blocked to automated access); read it
  and replace these when possible. USDA ERS also gives 0.89 t of soybean meal per t for swine at 10% of the diet, but
  with no corn replaced, so it is not combined with the corn figure.
- 2026-27: the credit takes 1.43 Mt of barley-equivalent off the East's grain and 0.15 Mt off the West's, and
  648 kt of meal off the East and 24 kt off the West (Protein meals below).
- **Not netted out:** wheat millfeeds, bakery waste, and US distillers' grains imported into Canada (no data).

## Grain mix

- Each class keeps its 1999 provincial mix of barley, wheat, oats and corn, except western feedlot and backgrounding
  cattle: 85% barley, 8% wheat, 7% corn (the Manitoba guides feed barley; western finishing diets are typically over
  80% barley).
- **Western feedlots swap wheat for barley more readily** (since 2026-11-26). The BCRC review finds wheat can replace
  barley in finishing diets but should be held to about 40% of the diet against digestive upsets (citing Lardy and
  Dhuyvetter 2016; a commercial Alberta trial fed 80% wheat). So in western feedlot and backgrounding rations, wheat
  and durum move against the other grains with a price elasticity of **4** (an assumption, range 1 to 8) and are
  capped at **40%** of the grain ration. At normal relative prices they stay at 8%; when wheat is 10% cheaper than
  usual against barley they reach 12%, at 30% cheaper 27%.
- The mix shifts each crop year with relative price and availability: share ∝ ration share × price index^−σ ×
  availability index^α. Price index = energy-adjusted crop-year price over its average (West: Alberta feed barley,
  durum and oats, Saskatchewan and Manitoba non-milling wheat, and US corn delivered to southern Alberta; East:
  Ontario prices; a crop year with no StatCan prices yet takes the latest month). Availability index = Canada supply (carry-in + production + imports) over its average; the
  current year uses last July's stocks, StatCan's latest production estimate and last year's imports.
- **σ = 1.0, an assumption.** No published substitution elasticity for Canadian feeding was found; 1 means a grain's
  share moves in inverse proportion to its relative energy-adjusted price. Fitting it on the farm survey gave no
  stable sign.
- **α = 1.0, also an assumption:** a grain's share moves in proportion to its supply against normal. Applied in the
  West only: eastern feeders buy the local crop at Ontario prices, which already reflect its size.
- History: until 2026-10-06 both were fitted on StatCan's residual grain shares (σ = 0.52, α = 2.40); until
  2026-11-26 α was fitted on StatCan's farm survey of grain fed on farms (about 1.6, s.e. 0.9). Both fits were
  dropped so the model rests on no agency's feed figures.
- **Feed-wheat price (changed 2026-11-26):** the West's wheat price is the average of Saskatchewan's and Manitoba's
  "Wheat (except durum wheat), other" (32-10-0077). Alberta's series, used until then, has been priced above milling
  wheat since 2021-22 ($300 against $284 in 2025-26), so it no longer tracks feed wheat; Saskatchewan's and
  Manitoba's stay $40–60 below milling ($231 and $221 against $271 and $278). The switch lowers wheat's 2025-26
  price index from 1.10 to 0.94 and adds about 120 kt of western feed wheat that year.
- **Western corn** is set to what the West has: the western corn crop (32-10-0359) + US corn imported into the
  provinces outside Ontario and Quebec (32-10-0014, customs-based), because the 1999 rations predate Manitoba's corn
  crop (about 0.5 Mt then, over 2 Mt now). Both are measured; stock changes are left out (it runs within 5 to 10% of
  StatCan's western disappearance). Years whose imports aren't out yet are projected from the corn share of energy
  in the last three years, shifted by price; US corn fills what the crop doesn't. The rest of the West's demand is split among barley, wheat, durum and oats.
- **Durum** is its own grain, because durum and wheat trade independently. The 1999 study reports wheat with durum
  included, so in the West each class's wheat is split at durum's median share of the wheat and durum *grown* in the
  West (StatCan production, 32-10-0359): 18.9% over the 2012 to 2026 harvests. Feed durum is mostly grain that missed
  milling grades, so it is assumed fed in proportion to what is grown. (It was 24.4% from the farm survey until
  2026-11-26, and 11.9% from the residual's split before that.) Durum then shifts on its own price and availability
  (Alberta durum, energy value 1.06 against wheat's 1.08). No durum is fed in the East.

## Corn by origin

- **West:** US corn = StatCan's international imports into the provinces outside Ontario and Quebec (32-10-0014;
  March scaled to the full year until August is out), capped at the West's corn fed. The rest is western-grown.
  When imports aren't published, western-grown corn = the western crop (32-10-0359) × the share of it fed in the
  West over the last three years (111%; it is above 100% because the corn balance also includes Atlantic corn and
  stock changes), and US corn fills the rest of the West's corn demand.
- **East:** Ontario and Quebec imports (Ontario reports only total imports, all from abroad) as a share of their
  crop plus imports, applied to corn fed in the East. Imported corn is assumed to be used like local corn, by feeders
  and ethanol plants alike. Years not yet published use the last three years' share.
- Western US imports ranged from 0.3 Mt (2013-14) to 5.8 Mt (2021-22, the drought); 2026-27 is projected at 1.5 Mt
  against a record 2.5 Mt western crop.

## What it shows

Feed use by commodity, Canada (kt):

| Crop year | Barley | Wheat (ex-durum) | Durum | Oats | Corn, Canadian | Corn, US | Total | West | East |
|---|---|---|---|---|---|---|---|---|---|
| 2021-22 | 3,919 | 1,200 | 56 | 285 | 7,930 | 5,973 | 19.4 Mt | 10.9 | 8.4 |
| 2022-23 | 5,965 | 1,674 | 190 | 506 | 8,294 | 2,100 | 18.7 | 10.1 | 8.6 |
| 2023-24 | 5,232 | 1,518 | 96 | 347 | 8,834 | 2,911 | 18.9 | 10.5 | 8.4 |
| 2024-25 | 5,925 | 1,708 | 206 | 396 | 8,864 | 1,716 | 18.8 | 10.2 | 8.6 |
| 2025-26 | 5,641 | 1,947 | 248 | 401 | 9,074 | 1,795 | 19.1 | 10.3 | 8.8 |
| **2026-27** | **5,920** | **1,839** | **256** | **387** | **9,469** | **1,866** | **19.7** | **10.9** | **8.8** |

StatCan's residual for the same years: 22.1, 19.8, 20.1, 18.0 and 20.4 Mt (West, this page's split: 15.3, 12.8,
14.3, 12.1, 13.9; East 6.7, 7.0, 5.7, 5.9, 6.5).

- **Below StatCan, and less noisy.** From 2012-13 to 2025-26 the model averages 17.9 Mt and StatCan's residual
  19.6 Mt. The residual's standard deviation is 1.59 Mt against the model's 1.20 Mt. The residual's extra swings
  are waste, dockage and balancing error.
- **Most of the gap is western wheat.** The West's model averages 9.7 Mt against a residual of 12.6 Mt: barley
  0.1 Mt above on average, oats 0.5 Mt below, wheat 2.0 Mt below, durum 0.3 Mt below. The residual carries dockage and waste, and the 1999 rations may miss
  feed wheat that feedlots and hog barns buy; no current Prairie ration survey was found to test it (the Manitoba
  government's example hog rations put 45% wheat in grower and nursing-sow feed but none in finisher feed, which is
  89.7% barley). Feedlot wheat now responds to price (above), which adds wheat only in years it is cheap against
  barley. The East's model averages 8.2 Mt against 7.0 Mt, after the co-product credit.
- **Check on the feedlot rates: two sets of published rations bracket the model.** Grain per western fed animal,
  backgrounding and finishing, weighted 45% calf-fed (recomputed each build):
  - The Alberta beef life cycle study ([Conestoga-Rovers & Associates for Alberta Agriculture, Evaluating Environmental and Economic Impact for Beef Production in Alberta using Life Cycle Analysis, Phase 1 (2010)](https://www1.agric.gov.ab.ca/$Department/deptdocs.nsf/all/econ13238/$FILE/BeefLCAPhase1FinalReport.pdf), Appendix D)
    lists an Alberta feedlot nutritionist's generic rations, diet by diet: calf-feds are backgrounded 96 days, then
    finished 262 days to 1,450 lb (steers) or 1,350 lb (heifers); yearlings are backgrounded 144 days on silage, grazed
    120 days and finished about 172 days. That is **2.22 t of barley (as fed) per calf-fed animal and 1.52 t per
    yearling, 1.83 t weighted**. The model gives 1.79 t in 2012-13, the year closest to the study's finishing weights
    (−2%). Saved in `reference/alberta_beef_lca_rations.csv`.
  - The [National Beef Sustainability Assessment](https://crsb.ca/wp-content/uploads/2023/11/FULL-REPORT_CRSB-Environmental-Social-Assessment_FINAL.pdf)
    (Groupe AGÉCO for the Canadian Roundtable for Sustainable Beef, April 2023, published January 2024; reference year
    2021), Appendix D, Tables D-2 to D-6: Gowans Feed's typical western rations, dry-matter basis, reviewed by its
    science committee. Calf-feds finish 575 to 1,440 lb over 270 days; yearlings are backgrounded 113 days (500 to
    800 lb; 22% barley, 4.5% oats, 19% distillers' grains), then finish 1,000 to 1,500 lb over 140 days. Finishing
    rations are 76% barley and 2.9% wheat (steers) or 67% barley, 6.4% wheat and 2.6% corn (heifers), with 10%
    distillers' grains and 8.5% barley silage. Grain as fed = dry-matter intake (2.35% of mid-weight, every stage) ×
    on-feed days × the grain's share ÷ (1 − moisture: barley 14%, wheat 15%, corn 16%, oats 14%, screenings 12%).
    That is **2.67 t per calf-fed animal and 1.95 t per yearling, 2.28 t barley-equivalent weighted** (90% barley, 6%
    wheat). The model gives 1.82 t in 2021 (average of 2020-21 and 2021-22), 20% less. Most of the gap is the intake
    assumption: 2.35% of a 1,250 lb mid-weight is 29 lb of dry matter a day, against about 25 lb in the Alberta
    nutritionist's finishing diet. Saved in `reference/nbsa_2021_rations.csv`.
  - So the base stays near the Alberta rations, and the NBSA rations set the top of the days-on-feed range (240 days,
    the days that give 2.28 t). The model gives 1.89 t now, with carcasses heavier.
- **Alberta Agriculture's 3.6 Mt is not used.** The BCRC review cites Alberta Agriculture (2014): Alberta's livestock
  would need about 3.6 Mt of corn a year, feedlots 2.2 Mt. The model's Alberta figure for 2013-14 was 13% higher
  (feedlots 17%) before the 2021 calf-fed share was taken up, a few points more since. That estimate is second-hand, top-down and has no published method, and the model's per-head
  feedlot rates match the study's rations, so the gap is not in the rates. Like StatCan's residual, other agencies'
  feed estimates are not targets for this model, so it is not calibrated to it.
- **The year-to-year moves track StatCan's farm survey,** though the model is no longer fitted on it. Correlation of
  y/y changes in western feed, model against on-farm feed: barley +0.79, wheat +0.64, durum +0.14, oats +0.70.
- **2026-27 by grain:** corn 11.3 Mt (Canadian-grown 9.5, US 1.9), barley 5.9, wheat (ex-durum) 1.8, durum 0.26 (all
  in the West), oats 0.4. By livestock (barley equivalent, before co-products): hogs 32%, feedlot and backgrounding
  cattle 27%, dairy 17%, poultry 17%, cow herd 5%, hay shortfall 2%. The West is up 6% on last year, mostly from
  more cattle on feed.

### What changed on 2026-11-26

The model was made independent of every agency's feed figures and its feed-wheat price was fixed:
- Western feed-wheat price: Saskatchewan and Manitoba non-milling wheat instead of Alberta's (see Grain mix).
- Availability elasticity: an assumption (1.0) instead of a fit on StatCan's farm survey (1.6).
- Durum share: from western production (18.9%) instead of the farm survey (24.4%).

Effect on the West, 2019-20 to 2026-27: wheat up 4 to 19% a year (2025-26: 711 to 832 kt), durum down 7 to 27%
(2025-26: 285 to 207 kt), barley and corn within about 1%, oats within 8%. Totals hardly move.

Then the cattle rates were updated from current sources:
- Western days on feed 183 (Canfax/BCRC 2017) instead of 172 from StatCan's inventories.
- Western feedlot wheat moves with price (elasticity 4, capped at 40% of the ration; BCRC 2017).
- Western bulls and replacement heifers at the 2027 Manitoba cost-of-production rates.

Effect: Canada up 0.35 to 0.4 Mt a year. West, 2025-26: barley 4,754 to 4,874 kt, wheat 832 to 974, durum 207 to
242, oats 226 to 284; feedlot grain 4.02 to 4.25 Mt barley-equivalent, cow herd 0.78 to 0.91. Wheat falls slightly
in years it was dear against barley (2013-14, 2016-17).

Then the National Beef Sustainability Assessment (2023, reference year 2021) was read:
- Calf-fed share 45% (Canfax, 2021) instead of 35% (Canfax, 2017): western days on feed 191 instead of 183.
- Its rations are a second check on the feedlot rates and set the top of the days-on-feed range (240 days, from 204).
- Western cow and bull grain ranges now run down to its rations (22 and 32 kg barley-equivalent a head). Western beef
  cows keep the 1999 provincial rates: in barley-equivalent they are Manitoba 142 kg, Saskatchewan 97, Alberta 197 and
  British Columbia 31, which Manitoba's 2027 guides bracket (131 to 184 kg). (The page had quoted 175, 118 and 247 kg,
  the 1999 study's totals including its complete-feed column, which the model doesn't use.)

Effect: West up 0.15 to 0.2 Mt a year, all feedlot grain. 2025-26: barley 4,874 to 5,016 kt, wheat 974 to 997, durum
242 to 248, oats 284 to 287.

## Protein meals

Soybean and canola meal fed, by region (`feed_model.meal_demand()`, then the co-product credit in `demand()`):

- **Rates:** the 1999 study's soybean meal and canola meal per head, by class and province, scaled like grain (hog
  guide factors, finishing pigs by carcass weight, dairy by milk per cow, poultry per kg of meat). Fed cattle use the
  study's rate per animal finished × fed cattle marketed × carcass weight; backgrounders get none (no class in the
  study).
- **Less the co-product credit** above, split between soy and canola at each livestock group's mix.
- **The soy/canola split stays at the 1999 provincial rations.** No canola meal price series was found, so there is no
  price shift between the meals.
- **Comparison:** apparent domestic use = meal from crushers ([StatCan 32-10-0352](https://www150.statcan.gc.ca/t1/tbl1/en/tv.action?pid=3210035201), monthly) + imports − exports (UN
  Comtrade, HS 230400 soybean meal and 230641 canola meal, Canada reporting; calendar years put on the crop year at
  5/12 and 7/12) − the change in crushers' stocks. It also counts pet food and other non-feed use, so the model should
  sit below it. Soybean meal output is suppressed before 2015-16 and from 2025.

2026-27: soybean meal 2,337 kt (West 610, East 1,727), canola meal 862 kt (West 674, East 188).

| Crop year | Soybean meal, model | Soybean meal, apparent | Canola meal, model | Canola meal, apparent |
|---|---|---|---|---|
| 2015-16 | 2,034 | 2,024 | 720 | 565 |
| 2016-17 | 2,084 | 2,049 | 735 | 680 |
| 2017-18 | 2,133 | 2,154 | 755 | 526 |
| 2018-19 | 2,109 | 2,255 | 756 | 552 |
| 2019-20 | 2,212 | 2,147 | 781 | 747 |
| 2020-21 | 2,256 | 2,133 | 814 | 929 |
| 2021-22 | 2,188 | 2,276 | 803 | 137 |
| 2022-23 | 2,255 | 2,223 | 810 | 794 |
| 2023-24 | 2,208 | 2,222 | 818 | 773 |
| 2024-25 | 2,261 | – | 818 | 898 |
| 2025-26 | 2,319 | – | 840 | – |
| 2026-27 | 2,337 | – | 862 | – |

- **Soybean meal is within about 3% of apparent use** (2015-16 to 2023-24), sometimes above it; canola meal within
  about 6% in recent years. That leaves little room for pet food and other non-feed use, which apparent use also
  counts, so the model may run slightly high; the co-product credit (second-hand ratios) is the main open question.
  With Quebec's published rates (below) soybean meal ran about 15% below; with no co-product meal credit, 5–10% above.
- **2021-22 canola meal** (137 kt apparent) is the calendar-year trade mismatch: crush fell in the drought, exports
  lagged. Monthly trade (Comtrade's monthly preview) would fix it; not done yet.
- **Quebec's 1999 meal rates for dairy cows and fed cattle are replaced with Ontario's** (since 2026-11-30;
  `feed_model.QUEBEC_MEAL_FIX`). They look like placeholders: soybean and canola meal split exactly evenly (0.035 and
  0.035 t per dairy cow, 0.032 and 0.032 per fed animal, the steer row repeating 0.032 across six columns), against
  Ontario's 0.686 and 0.249 t of soybean meal on the same corn-based rations. Quebec's grain rates and its other
  classes (hogs, poultry, dairy heifers, in line with Ontario's) are kept. The published rates are the low end of the
  range. The fix is for the data problem, not to match apparent use.

## Measured comparisons

Two measured series cover part of western feed, and the page shows both next to the model, by grain:
- **Grain fed on the farm that grew it:** StatCan's farm survey (32-10-0015, "animal feed, waste and dockage" on
  farms, so it includes on-farm waste).
- **Feed-grade grain shipped from licensed elevators for domestic feed:** CGC Grain Statistics Weekly, Feed Grains
  table, MB, SK, AB and BC (barley 1.4 to 1.9 Mt a year since 2019-20; wheat 0.15 to 1.5 Mt).

Neither covers grain sold straight from farm to feeder, so together they should sit below total feed use. Yet for
western barley in 7 of the published years, latest 2025-26 (4,164 kt on farm + 1,740 kt from elevators), they exceed
StatCan's residual for all of Canada (5,467 kt). The agencies' feed numbers don't reconcile with each other, which is
why the model uses none of them.

## Uncertainty range

The model is rerun with each judgment input at a low and a high value, the others at base (one at a time). Each
grain's range, for every crop year and region, is base − √(Σ falls²) to base + √(Σ rises²), treating the inputs as
independent. 2026-27, Canada (kt):

| Input | Low to high | Total | Barley | Wheat | Durum | Oats | Corn, Canadian | Corn, US | Soybean meal | Canola meal |
|---|---|---|---|---|---|---|---|---|---|---|
| Price elasticity (assumption) | 0.5 to 1.5 | −6 / +7 | −16 / +20 | ±10 | −24 / +26 | −12 / +13 | ±2 | +54 / −60 | – | – |
| Availability elasticity (assumption) | 0 to 2 | ±8 | +6 / −8 | ±27 | ±8 | +36 / −33 | – | ±1 | – | – |
| Grain per t of hay short | 0 to 0.71 | −364 / +997 | −338 / +916 | −41 / +106 | −11 / +29 | −8 / +18 | – | +34 / −73 | 0 / +1 | 0 / +1 |
| Co-product yield (± 20%) | 0.24 to 0.36 | ±290 | ±44 | ±28 | ±1 | ±5 | ±205 | ±7 | ±120 | ±15 |
| Distillers' grains displacement | US average (0.554 corn, 0.072 meal) to energy only (1.0 barley-eq, no meal); base per species | +376 / −282 | +84 / 0 | +26 / −42 | +2 / 0 | +11 / +2 | +243 / −235 | +10 / −6 | +480 / +598 | +56 / +74 |
| Quebec dairy and fed cattle meal rates | the 1999 study's Quebec figures to Ontario's (the base) | – | – | – | – | – | – | – | −391 / 0 | +10 / 0 |
| Western feedlot grain, as days on feed | 172 (StatCan inventories) to 240 (NBSA 2021 rations) | −463 / +1,138 | −380 / +941 | −53 / +128 | −14 / +36 | −8 / +16 | – | −8 / +17 | 0 / +1 | 0 / +1 |
| Western beef cow grain | 22 kg (NBSA) to 184 kg (Manitoba 2027 guide) a head; base the 1999 rates | −405 / +117 | −297 / +73 | −32 / +6 | −9 / +2 | −76 / +39 | – | +8 / −3 | – | – |
| Western bull grain | 32 kg (NBSA) to 381 kg (Manitoba 2027 guides, the base) | −66 / 0 | −41 / 0 | −4 / 0 | −1 / 0 | −21 / 0 | – | +2 / 0 | – | – |
| Western feedlot wheat elasticity (assumption) | 1 to 8 | +8 / −14 | +112 / −205 | −86 / +158 | −24 / +44 | – | – | +6 / −10 | – | – |
| Durum share (middle half of production shares) | 18.0% to 19.6% | – | ±2 | +9 / −7 | −12 / +9 | – | – | ±1 | – | – |
| US corn basis + freight (assumption) | US$1.20 to 2.00 | – | ±4 | ±1 | – | – | – | ±4 | – | – |
| **Combined range** | | **18.9–21.3 Mt** | **5.29–7.24 Mt** | **1.71–2.07 Mt** | **214–326 kt** | **300–448 kt** | **9.16–9.79 Mt** | **1.77–1.93 Mt** | **1.93–3.11 Mt** | **848–956 kt** |

- **Feedlot grain per animal now sets the widest range** (−0.5 / +1.1 Mt), since the NBSA's rations feed 25% more
  than the model; the high side is mostly barley.
- **The hay rule is next** for barley and the western total: 0 (straw covers it all) to 0.71 t (grain replaces all of
  the hay's energy, Saskatchewan guide feed values: hay 60.0% TDN at 87.4% dry matter, barley 83.1% at 88.5%).
  It is widest in drought years (2021-22).
- **Days on feed:** StatCan's inventories give 172, Canfax 191 at the 2021 calf-fed share (the base), the Alberta beef
  life cycle study's rations about the same grain per head, and the NBSA's rations the equivalent of 240.
- **Cow-herd grain** leans down: the NBSA's 2021 western cow ration has 22 kg of grain a year and the Alberta study's
  cows get hay only, while Manitoba's 2027 guides give 131 to 184 kg of barley a winter.
- **The feedlot wheat elasticity** moves up to 0.2 Mt between barley and wheat, little in total.
- **Co-products** (yield and displacement) set most of the range on eastern corn, the eastern total and soybean meal.
  The energy-only credit, used until 2026-11-30, is the high end for soybean meal (no meal credit).
- **Prices and the availability assumption hardly move the totals;** they shift tens of kilotonnes between grains.
- **The durum range is narrow** because durum's share of what is grown is steady (18 to 20%); in a bad-quality
  year more durum is fed than that, which the range doesn't capture.
- **Not in the range:** feeding rates, animal numbers and prices (published data), and the western wheat gap (feed
  wheat bought off the farm), which the model doesn't capture.

## Limits

- **Co-products replace grain and meal at second-hand per-species ratios** (0.30 t per t processed). Millfeeds,
  bakery waste and imported US distillers' grains are not netted out.
- **The mix is the weakest part.** It does not track crop quality directly, so a year with a lot of feed-grade wheat
  shows up only through supply and price; western wheat is likely understated (model 0.7 to 1.0 Mt a year since 2022-23, and
  0.4 Mt in the 2021-22 drought, against a residual near 3 Mt, some of which is dockage).
- **The rates are from 1999,** updated for the classes above. A new StatCan study or provincial ration surveys would
  replace them.
- **No backtest:** there is no independent measure of feed actually fed to score the model against. StatCan's
  residual is shown next to it, not as a target.

# Part 2: StatCan's residual (comparison only)

StatCan derives feed use as a residual of its supply and disposition balance, so it also absorbs waste, dockage
and measurement error. It is published cumulatively for Aug–Dec, Aug–Mar and the full crop year, and **for Canada
only**. The page shows it next to the model for every crop year, split by region:

### Regional split (estimated)

West = MB, SK, AB, BC. East = Ontario, Quebec and the Atlantic provinces. West + East = Canada.

- **Small grains:** each region's on-farm feed (32-10-0015, published by region) plus a share of the rest of
  Canada's feed use (fed off the farm that grew it) in proportion to the region's production (32-10-0359).
  - Scaling the Canada total by on-farm shares alone was rejected. Only ~13% of wheat feed is on-farm, and Atlantic
    farms feed more wheat on-farm than Ontario and Quebec, so that would have given the Atlantic provinces ~0.6 Mt
    of wheat feed, more than they grow.
  - Assumes off-farm feed grain is mostly used in the region that grew it.
- **Corn:** provincial corn feed has been suppressed since 2007-08.
  - West = domestic use in "other provinces" (= Canada less Ontario and Quebec, so the West plus the Atlantic
    provinces), less seed and the Atlantic crop (assumed fed where grown). It includes any western industrial use
    (Minnedosa ethanol).
  - East = Canada corn feed less West.

2025-26: West 14.0 Mt, East 6.7 Mt (of which corn 5.9 Mt).

### The old share regression (no longer used)

Until 2026-10-06 the grain-mix elasticities came from a pooled regression on StatCan's residual grain shares
(a = 2.40, b = −0.52), and the page also showed a forecast of StatCan's residual built on it. Both were dropped: the
model no longer takes any parameter from the residual. The regression is in git history (feed_data.fit_shares).

### Limits

- **The regional split is an estimate,** resting on the on-farm data and the production-share assumption for
  off-farm feed. Ontario feed mills buying western grain, or western feedlots buying eastern grain, would move it.
- **Crop quality** enters only through availability and price. CGC's harvest-sample grade distributions would add
  a direct measure; see TODO.md.
- **The energy values and the corn basis are assumptions.**
