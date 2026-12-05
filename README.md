# Dhaka Air Intelligence

**How bad is Dhaka's air, really? Nine years of reference-grade monitoring, three business questions, and every number traceable to a named SQL query.**

**Live dashboard → [https://arnob-54.github.io/Dhaka-Air-Quality-Intelligence/](https://arnob-54.github.io/Dhaka-Air-Quality-Intelligence/)**

An end-to-end data analytics project: **390,733 quality-gated monitor-hours** from seven US Embassy reference monitors (Dhaka + six South Asian peers, 2016–2026), pulled from the keyless public OpenAQ archive, cleaned in **Python**, modelled as a star schema in **SQLite**, answered with **13 documented SQL queries**, and delivered as a **Power BI report** (design blueprint + build guide), an **Excel summary workbook**, and a **design mockup** you can find below.

Built by **MD. Aminul Islam Ornab** — Data Analyst portfolio, December 2026.

---

## The three business questions

### 1. Where does Dhaka stand?

In the latest complete year (2024) Dhaka averaged **98.7 µg/m³** of PM2.5 — **19.7× the WHO annual guideline** — and **349 of 351 days** breached the 24-hour limit. The honest twist: on annual averages, Lahore (154.1) and New Delhi (109.4) were worse. Dhaka's signature is not the peak, it is **the consistency** — 65.2% of 2024 was rated Unhealthy or worse, second only to Lahore (80.6%).

### 2. When is the air at its worst?

**Winter is the enemy; the monsoon is the relief.** The dry season (Nov–Mar) averaged 158.5 µg/m³ in 2024 against 39.8 in the monsoon — a **4.0× swing that repeats every single year**. Inside any day, the worst air sits around midnight (116 µg/m³ on average) and the cleanest window is mid-afternoon (67).

### 3. Is it getting better?

**No — and that is the finding.** Since 2017 the annual mean has oscillated between 77 and 119 µg/m³ with no direction (2024: +4.4% vs 2023). The 2024–25 dry season delivered **135 consecutive days of Unhealthy-or-worse air** (10 Nov 2024 → 24 Mar 2025) — a streak that ended the day the monitor itself was switched off, when the US State Department ended its global monitoring programme.

![Seasons — monthly heatmap and daily rhythm](mockup/preview-seasons.png)

Every number above is produced by a named query in [`sql/queries.sql`](sql/queries.sql) against [`db/air_quality.db`](db/) — results are committed as CSV under [`sql/results/`](sql/results/) so nothing is untraceable.

## Repository map

| Path | What it holds |
|---|---|
| [`data/`](data/) | `hourly_pm25.csv.gz` (the 400k-row extract), `monitors.csv` (registry), `daily_pm25.csv` (tidy monitor-day table — the Power BI / Excel source) |
| [`python/`](python/) | `download_data.py` (re-pull the archive, keyless) · `build_model.py` (star schema) · `run_queries.py` (run the library, store CSVs) |
| [`sql/`](sql/) | `schema.sql` + `queries.sql` (13 queries, one business question each) + `results/` (CSV evidence) |
| [`db/`](db/) | `air_quality.db` — committed, so anyone can query it right after cloning |
| [`mockup/`](mockup/) | Preview screenshots of the dashboard design |
| [`docs/`](docs/) | Live dashboard page (`index.html`) — hosted on GitHub Pages |
| [`powerbi/`](powerbi/) | `theme.json` (the blueprint's palette) + `BUILD_GUIDE.md` (visual-by-visual rebuild with DAX sanity values) |
| [`excel/`](excel/) | `AirQuality_Summary.xlsx` — live formulas, native charts, the one-pager for non-SQL readers |

## Quickstart

```bash
git clone https://github.com/arnob-54/Dhaka-Air-Quality-Intelligence.git
cd Dhaka-Air-Quality-Intelligence
python3 -m venv .venv && source .venv/bin/activate
pip install -r requirements.txt

python3 python/build_model.py     # data/ extract -> daily table + SQLite db
python3 python/run_queries.py     # 13 queries -> sql/results/*.csv

# then open db/air_quality.db in any SQL client, e.g.:
sqlite3 db/air_quality.db < sql/queries.sql
```

No API keys. The database ships committed — you can go straight to the SQL.
To re-download the raw archive instead (~10 min, 17k files):

```bash
python3 python/download_data.py
```

## The dashboard

The report design lives in [`docs/index.html`](docs/index.html) (also [viewable live](https://arnob-54.github.io/Dhaka-Air-Quality-Intelligence/)) — a
self-contained blueprint with the full story: ranking, seasonality heatmap,
intra-day rhythm, risk trend, and the data-reliability timeline.
[`powerbi/BUILD_GUIDE.md`](powerbi/BUILD_GUIDE.md) rebuilds it as a native
`.pbix` visual by visual, with DAX measures that carry the sanity numbers
from the SQL layer. Theme: [`powerbi/theme.json`](powerbi/theme.json).

## Data, sources and honest notes

| Source | Role | Link |
|---|---|---|
| OpenAQ archive — US Diplomatic Post monitors | All hourly PM2.5 data (public, keyless) | [docs.openaq.org](https://docs.openaq.org/) |
| WHO global air quality guidelines (2021) | Limits used throughout: 5 µg/m³ annual, 15 µg/m³ 24-hour | [who.int](https://www.who.int/publications/i/item/9789240034228) |
| US EPA AQI breakpoints (2024 revision) | Category thresholds: USG > 35.4, Unhealthy > 55.4 µg/m³ | [aqs.epa.gov](https://aqs.epa.gov/aqsweb/documents/codetables/aqi_breakpoints.html) |
| NYT — US State Dept shuts down pollution monitoring abroad | The March 2025 end of this dataset | [nytimes.com](https://www.nytimes.com/2025/03/04/climate/state-department-air-monitoring-embassies.html) |
| PNAS — Air pollution after the shutdown of US embassy monitoring | Peer-reviewed follow-up | [pnas.org](https://www.pnas.org/doi/10.1073/pnas.2605467123) |
| IQAir newsroom — defunding US embassy monitoring | Independent coverage | [iqair.com](https://www.iqair.com/newsroom/defunding-us-embassy-air-quality-monitoring-and-its-global-consequences) |

How the numbers stay honest:

- **Quality gate:** a day counts only when ≥ 18 of 24 hours reported a real value; sentinel values (< 0) and instrument-ceiling artifacts (> 980 µg/m³) are NULL, not zero.
- **Thin years are excluded from trends:** Dhaka 2018 has 173 valid days, so it is left out of the annual trend (q08) rather than faking a dip. Partial years (2016, 2025) are marked with an asterisk everywhere they appear.
- **Rankings carry a coverage rule:** ≥ 200 valid days to rank (this is why Colombo is excluded from 2024 — 11 valid days — and the exclusion is printed on the chart, not hidden).
- **Local time everywhere:** timestamps are converted to each monitor's own timezone, so "a day" means the same thing in Dhaka and Karachi.
- **The streak math is calendar-consecutive:** q07 uses a gaps-and-islands pattern on `julianday(date)`; a naive `YYYYMMDD - ROW_NUMBER()` key silently caps streaks at 31 days (month boundaries) — the exact bug the comment in the query warns about.
