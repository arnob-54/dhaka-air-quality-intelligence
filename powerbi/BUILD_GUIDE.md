# Power BI build guide — Dhaka Air Intelligence

This guide rebuilds the design blueprint (`mockup/index.html`) as a native
`.pbix`, visual by visual. Every number in the blueprint came from a named SQL
query (`sql/queries.sql`); the same numbers are used here as sanity checks, so
you always know the visual is wired correctly.

**Palette** (already encoded in `theme.json`): white background, sky blue
`#0C87CE` for structure and clean air, sand/dust ramp `#EAD9B4 → #6E4A24` for
pollution. Sky = clean, dust = polluted — the whole report follows it.

---

## 1. Setup (10 minutes)

1. Power BI Desktop → **Get Data → Text/CSV** → select `data/daily_pm25.csv`
   → load. One flat, analysis-ready table (it is denormalized on purpose:
   city, date parts, season, AQI flags all travel together).
2. **View → Themes → Browse for themes** → import `powerbi/theme.json`.
3. In Table view, set column types: `date` → Date, `year/month/hour` → Whole
   Number, `pm25_mean/pm25_max_hour/aqi` → Decimal, the `over_*` and
   `is_weekend` columns → True/False (0/1 both work with the measures below).
4. Optional but recommended: **Mark as date table** using the `date` column,
   so time intelligence behaves.

## 2. Measures (copy-paste, with sanity values from the SQL layer)

Create a new table called `Measures` (Enter data → empty) and add:

```dax
Mean PM2.5 = AVERAGE(daily_pm25[pm25_mean])
```

```dax
Dhaka 2024 Mean = CALCULATE([Mean PM2.5], daily_pm25[city] = "Dhaka", daily_pm25[year] = 2024)
-- sanity: 98.7
```

```dax
x WHO Guideline = DIVIDE([Dhaka 2024 Mean], 5)
-- sanity: 19.7   (WHO 2021 annual guideline = 5 µg/m³)
```

```dax
Days over WHO 24h = COUNTROWS(FILTER(daily_pm25, daily_pm25[over_who_24h] = 1))
-- filter city=Dhaka, year=2024 in the visual → sanity: 349 of 351 days
```

```dax
Unhealthy+ Days = COUNTROWS(FILTER(daily_pm25, daily_pm25[over_epa_unh] = 1))
-- Dhaka 2024 → 229
```

```dax
% of Year Unhealthy+ = DIVIDE([Unhealthy+ Days], COUNTROWS(daily_pm25))
-- Dhaka 2024 → 65.2% (q13: 2nd only to Lahore)
```

```dax
Dry Mean = CALCULATE([Mean PM2.5], daily_pm25[season] = "Dry", daily_pm25[city] = "Dhaka", daily_pm25[year] = 2024)
Monsoon Mean = CALCULATE([Mean PM2.5], daily_pm25[season] = "Monsoon", daily_pm25[city] = "Dhaka", daily_pm25[year] = 2024)
-- sanity: 158.5 vs 39.8 → the 4.0× swing card
```

## 3. Page 1 — Overview (mirrors the blueprint hero + Q1)

| Visual | Fields | Notes / sanity |
|---|---|---|
| Card | `[Dhaka 2024 Mean]` | 98.7, label "µg/m³" via format |
| Card | `[x WHO Guideline]` | 19.7× |
| Card | `[Days over WHO 24h]` w/ page filter city=Dhaka, year=2024 | 349 |
| Card | `[Unhealthy+ Days]` same filter | 229 |
| Bar chart | Axis: `city`, Value: `pm25_mean` (Average), filter `year=2024` | Lahore 154.1 > Delhi 109.4 > **Dhaka 98.7**; add Constant line = 5, dashed sky blue |
| Bar chart | Axis: `city`, Value: `[% of Year Unhealthy+]`, year=2024 | Lahore 80.6% > Dhaka 65.2% — "the honest twist" |
| Slicer | `year` | lets a reader time-travel the ranking |

## 4. Page 2 — Seasons (mirrors Q2)

| Visual | Fields | Notes |
|---|---|---|
| Matrix | Rows: `year`, Columns: `month_name` (sort by `month`), Values: `pm25_mean` | Background color scale: min `#FBF6EA` → mid `#EAD9B4` → max `#8F6430`. Filter city = Dhaka. Dark dry-season block appears on its own. |
| Line chart | Axis: `hour` (from `sql/results/q10` or rebuild hourly import) | Peak ~00:00 (116), floor ~16:00 (67). If you keep only the daily CSV, use the q10 CSV as a second source. |
| Small multiples line | X: `month`, Y: `pm25_mean`, Small multiple: `city` | the "same monsoon, every city" strip |

## 5. Page 3 — Risk (mirrors Q3 + reliability)

| Visual | Fields | Notes / sanity |
|---|---|---|
| Line chart | X: `year`, Y: `pm25_mean`, filter city=Dhaka, page-level filter `valid days ≥ 200` (or year in 2017, 2019–2024) | 76.7 → 118.6 → 98.7, no trend. Constant line = 5. |
| Stacked column | X: `year`, Y: Count of `date`, Legend: `aqi_category` | category colors: Good `#7CC4EC`, Moderate `#EAD9B4`, USG `#DCC086`, Unhealthy `#C08A45`, Very Unhealthy `#96622D`, Hazardous `#66421F` |
| Table | Top N (10) by `pm25_mean` desc, filter city=Dhaka | 2025-01-22 · 388 tops the list (q09) |
| Text box | — | The March 2025 shutdown note, citing the NYT + PNAS links from the blueprint |

## 6. Finish

- Tooltips on: hover any bar → city, year, mean, valid days.
- **File → Publish** to your workspace; or export the overview page as PNG
  for the README screenshots folder.
- Screenshot checklist before calling it done:
  [ ] ranking shows Dhaka 3rd, [ ] heatmap shows the dark Nov–Mar band,
  [ ] stacked bars show 2025 as a short all-bad bar, [ ] trend line has no
      2018 point, [ ] every card matches its sanity number above.

Anything that disagrees with `sql/results/*.csv` is a wiring bug, not a data
story — that is the whole point of the query layer.
