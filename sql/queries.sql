-- ===========================================================================
-- Dhaka Air Intelligence - analysis query library
-- Runs against db/air_quality.db (build it first: python3 python/build_model.py)
--
-- Every dashboard number in this project comes from one of these named
-- queries. Reference values used below:
--   WHO 2021 PM2.5 guidelines  : annual 5 ug/m3, 24-hour 15 ug/m3
--   US EPA 24h AQI (2024 rev.) : USG > 35.4, Unhealthy > 55.4 ug/m3
--   Seasons (South Asia)       : Dry Nov-Mar | Pre-monsoon Apr-May |
--                                Monsoon Jun-Sep | Post-monsoon Oct
-- A year is treated as "complete" for a city when it has >= 200 valid days.
-- ===========================================================================


-- q01_annual_means_by_city --------------------------------------------------
-- Q1 feed: annual mean PM2.5 for every city x year, with the WHO 24h
-- exceedance share. Power BI: city ranking bar chart (filter year).
SELECT m.city,
       d.year,
       COUNT(*)                                        AS valid_days,
       ROUND(AVG(f.pm25_mean), 1)                      AS annual_mean_pm25,
       ROUND(100.0 * SUM(f.over_who_24h) / COUNT(*), 1) AS pct_days_over_who_24h
FROM fact_daily_air f
JOIN dim_monitors m USING (location_id)
JOIN dim_dates     d USING (date_id)
GROUP BY m.city, d.year
ORDER BY m.city, d.year;


-- q02_dhaka_headline_kpis ---------------------------------------------------
-- Hero KPI cards: Dhaka in the latest complete year (2024) vs the WHO
-- 2021 annual guideline (5 ug/m3) and 24-hour guideline (15 ug/m3).
WITH t AS (
    SELECT COUNT(*)            AS valid_days,
           AVG(f.pm25_mean)    AS mean_pm25,
           SUM(f.over_who_24h) AS days_over
    FROM fact_daily_air f
    JOIN dim_monitors m USING (location_id)
    JOIN dim_dates     d USING (date_id)
    WHERE m.city = 'Dhaka' AND d.year = 2024
)
SELECT valid_days,
       ROUND(mean_pm25, 1)                          AS annual_mean_pm25,
       ROUND(mean_pm25 / 5.0, 1)                    AS x_who_annual_guideline,
       days_over                                    AS days_over_who_24h,
       ROUND(100.0 * days_over / valid_days, 1)     AS pct_days_over_who_24h
FROM t;


-- q03_peer_ranking_2024 -----------------------------------------------------
-- Q1 feed: 2024 city ranking, only cities with >= 200 valid days
-- (Colombo is excluded for thin coverage - printed on the chart).
-- RANK() window over the annual mean.
WITH annual AS (
    SELECT m.city, COUNT(*) AS valid_days, AVG(f.pm25_mean) AS mean_pm25
    FROM fact_daily_air f
    JOIN dim_monitors m USING (location_id)
    JOIN dim_dates     d USING (date_id)
    WHERE d.year = 2024
    GROUP BY m.city
)
SELECT city,
       valid_days,
       ROUND(mean_pm25, 1)          AS annual_mean_pm25,
       ROUND(mean_pm25 / 5.0, 1)    AS x_who_annual_guideline,
       RANK() OVER (ORDER BY mean_pm25 DESC) AS rank_2024
FROM annual
WHERE valid_days >= 200
ORDER BY rank_2024;


-- q04_dhaka_monthly_climatology ---------------------------------------------
-- Q2 feed: Dhaka mean PM2.5 by calendar month x year (heatmap grid).
SELECT d.year,
       d.month,
       ROUND(AVG(f.pm25_mean), 1) AS mean_pm25
FROM fact_daily_air f
JOIN dim_monitors m USING (location_id)
JOIN dim_dates     d USING (date_id)
WHERE m.city = 'Dhaka'
GROUP BY d.year, d.month
ORDER BY d.year, d.month;


-- q05_dry_vs_monsoon --------------------------------------------------------
-- Q2 feed: the seasonal swing. Dhaka dry-season vs monsoon mean by year,
-- with the multiple (swing). Both seasons must be present in the year.
WITH season_means AS (
    SELECT d.year, d.season, AVG(f.pm25_mean) AS mean_pm25
    FROM fact_daily_air f
    JOIN dim_monitors m USING (location_id)
    JOIN dim_dates     d USING (date_id)
    WHERE m.city = 'Dhaka' AND d.season IN ('Dry', 'Monsoon')
    GROUP BY d.year, d.season
)
SELECT year,
       ROUND(MAX(CASE WHEN season = 'Dry'     THEN mean_pm25 END), 1) AS dry_mean_pm25,
       ROUND(MAX(CASE WHEN season = 'Monsoon' THEN mean_pm25 END), 1) AS monsoon_mean_pm25,
       ROUND(MAX(CASE WHEN season = 'Dry'     THEN mean_pm25 END)
           / MAX(CASE WHEN season = 'Monsoon' THEN mean_pm25 END), 1) AS swing_x
FROM season_means
GROUP BY year
HAVING dry_mean_pm25 IS NOT NULL AND monsoon_mean_pm25 IS NOT NULL
ORDER BY year;


-- q06_dhaka_aqi_mix_by_year -------------------------------------------------
-- Q3 feed: how many days each year Dhaka spent in each US EPA AQI category,
-- plus days over the WHO 24h guideline. 100% stacked column chart.
SELECT d.year,
       COUNT(*) AS valid_days,
       SUM(CASE WHEN f.aqi_category = 'Good'                             THEN 1 ELSE 0 END) AS good,
       SUM(CASE WHEN f.aqi_category = 'Moderate'                         THEN 1 ELSE 0 END) AS moderate,
       SUM(CASE WHEN f.aqi_category = 'Unhealthy for Sensitive Groups'   THEN 1 ELSE 0 END) AS usg,
       SUM(CASE WHEN f.aqi_category = 'Unhealthy'                        THEN 1 ELSE 0 END) AS unhealthy,
       SUM(CASE WHEN f.aqi_category = 'Very Unhealthy'                   THEN 1 ELSE 0 END) AS very_unhealthy,
       SUM(CASE WHEN f.aqi_category = 'Hazardous'                        THEN 1 ELSE 0 END) AS hazardous,
       SUM(f.over_who_24h) AS days_over_who_24h
FROM fact_daily_air f
JOIN dim_monitors m USING (location_id)
JOIN dim_dates     d USING (date_id)
WHERE m.city = 'Dhaka'
GROUP BY d.year
ORDER BY d.year;


-- q07_longest_unhealthy_streak ----------------------------------------------
-- Q3 feed: the longest run of consecutive CALENDAR days of 'Unhealthy or
-- worse' air in Dhaka (gaps-and-islands). Note: island key uses
-- julianday(date), because the YYYYMMDD smart key jumps by ~70 at each
-- month boundary and would silently cap streaks at 31 days.
-- Verified record: 135 days, 2024-11-10 to 2025-03-24 - the streak ends on
-- the very day the monitor was switched off (US programme shutdown).
WITH bad AS (
    SELECT d.date_id, d.date
    FROM fact_daily_air f
    JOIN dim_monitors m USING (location_id)
    JOIN dim_dates     d USING (date_id)
    WHERE m.city = 'Dhaka'
      AND f.pm25_mean > 55.4            -- EPA 'Unhealthy' threshold
),
islands AS (
    SELECT date,
           CAST(julianday(date) AS INTEGER)
               - ROW_NUMBER() OVER (ORDER BY date_id) AS island
    FROM bad
)
SELECT COUNT(*)   AS streak_days,
       MIN(date)  AS start_date,
       MAX(date)  AS end_date
FROM islands
GROUP BY island
ORDER BY streak_days DESC
LIMIT 3;


-- q08_dhaka_annual_trend ----------------------------------------------------
-- Q3 feed: Dhaka annual mean with year-over-year change (LAG window),
-- complete years only (>= 200 valid days): partial years would fake trends.
WITH annual AS (
    SELECT d.year, COUNT(*) AS valid_days, AVG(f.pm25_mean) AS mean_pm25
    FROM fact_daily_air f
    JOIN dim_monitors m USING (location_id)
    JOIN dim_dates     d USING (date_id)
    WHERE m.city = 'Dhaka'
    GROUP BY d.year
    HAVING COUNT(*) >= 200
)
SELECT year,
       valid_days,
       ROUND(mean_pm25, 1) AS annual_mean_pm25,
       ROUND(100.0 * (mean_pm25 - LAG(mean_pm25) OVER (ORDER BY year))
             / LAG(mean_pm25) OVER (ORDER BY year), 1) AS yoy_pct_change
FROM annual
ORDER BY year;


-- q09_worst_days_on_record --------------------------------------------------
-- Q3 feed: the 10 worst Dhaka days on record (table visual).
SELECT d.date,
       ROUND(f.pm25_mean, 0) AS pm25_mean,
       f.aqi_category,
       d.season,
       d.weekday
FROM fact_daily_air f
JOIN dim_monitors m USING (location_id)
JOIN dim_dates     d USING (date_id)
WHERE m.city = 'Dhaka'
ORDER BY f.pm25_mean DESC
LIMIT 10;


-- q10_dhaka_hour_of_day_profile ---------------------------------------------
-- Q2 feed: average PM2.5 by local hour of day in Dhaka - the intra-day
-- rhythm (peaks overnight, relief in mid-afternoon).
SELECT h.hour_local,
       ROUND(AVG(h.pm25), 1) AS mean_pm25,
       COUNT(h.pm25)         AS n_hours
FROM fact_hourly_air h
JOIN dim_monitors m USING (location_id)
WHERE m.city = 'Dhaka'
GROUP BY h.hour_local
ORDER BY h.hour_local;


-- q11_monthly_rhythm_all_cities ---------------------------------------------
-- Q2 feed: mean PM2.5 by calendar month for every city over the common
-- 2021-2024 window (all seven monitors were live) - small multiples line.
SELECT m.city,
       d.month,
       ROUND(AVG(f.pm25_mean), 1) AS mean_pm25
FROM fact_daily_air f
JOIN dim_monitors m USING (location_id)
JOIN dim_dates     d USING (date_id)
WHERE d.year BETWEEN 2021 AND 2024
GROUP BY m.city, d.month
ORDER BY m.city, d.month;


-- q12_data_coverage ---------------------------------------------------------
-- Reliability feed: days present per monitor x year and the share of hours
-- that were actually valid. Data quality is a first-class result here.
WITH present AS (
    SELECT h.location_id,
           d.year,
           COUNT(DISTINCT h.date_id) AS days_present,
           COUNT(h.pm25)             AS valid_hours
    FROM fact_hourly_air h
    JOIN dim_dates d USING (date_id)
    GROUP BY h.location_id, d.year
)
SELECT m.city,
       p.year,
       p.days_present,
       ROUND(100.0 * p.valid_hours / (24.0 * p.days_present), 1) AS pct_hours_valid
FROM present p
JOIN dim_monitors m USING (location_id)
ORDER BY m.city, p.year;


-- q13_consistency_ranking_2024 ----------------------------------------------
-- Q1 feed: annual mean says Lahore and Delhi are worse - but who spends the
-- largest share of the year in 'Unhealthy or worse' air? Dhaka's signature.
WITH annual AS (
    SELECT m.city,
           COUNT(*)            AS valid_days,
           SUM(f.over_epa_unh) AS days_unhealthy_plus
    FROM fact_daily_air f
    JOIN dim_monitors m USING (location_id)
    JOIN dim_dates     d USING (date_id)
    WHERE d.year = 2024
    GROUP BY m.city
    HAVING COUNT(*) >= 200
)
SELECT city,
       valid_days,
       days_unhealthy_plus,
       ROUND(100.0 * days_unhealthy_plus / valid_days, 1) AS pct_year_unhealthy_or_worse,
       RANK() OVER (ORDER BY 100.0 * days_unhealthy_plus / valid_days DESC) AS rank_consistency
FROM annual
ORDER BY rank_consistency;
