#!/usr/bin/env python3
"""
build_model.py
--------------
Turn the consolidated OpenAQ monitor extract (data/hourly_pm25.csv.gz) into the
analysis-ready layer of this project:

    1. data/daily_pm25.csv   - tidy monitor-day table (Power BI / Excel source)
    2. db/air_quality.db     - SQLite star schema (sql/schema.sql)

Quality gates (same rules that produced the extract):
    - a day is valid only when >= 18 of 24 hours reported a real value
    - sentinel / negative / out-of-range hourly values are already NULL in the
      extract and are simply ignored by the aggregation

Reference values used for the flags:
    - WHO 2021 24-hour PM2.5 guideline: 15 ug/m3
    - US EPA 24h AQI breakpoints (2024 revision):
        Good 0-9.0 | Moderate 9.1-35.4 | USG 35.5-55.4 | Unhealthy 55.5-125.4
        Very Unhealthy 125.5-225.4 | Hazardous 225.5+

Run:  python3 python/build_model.py
"""

import gzip
import json
import sqlite3
import sys
from datetime import date, timedelta
from pathlib import Path

import pandas as pd

ROOT = Path(__file__).resolve().parents[1]
HOURLY_GZ = ROOT / "data" / "hourly_pm25.csv.gz"
MONITORS = ROOT / "data" / "monitors.csv"
DAILY_CSV = ROOT / "data" / "daily_pm25.csv"
SCHEMA = ROOT / "sql" / "schema.sql"
DB = ROOT / "db" / "air_quality.db"

WHO_24H = 15.0        # ug/m3, WHO 2021 guideline
EPA_USG = 35.4        # upper edge of 'Moderate' = USG threshold
EPA_UNH = 55.4        # upper edge of 'Unhealthy for Sensitive Groups'

MONTHS = ["Jan", "Feb", "Mar", "Apr", "May", "Jun",
          "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"]
WEEKDAYS = ["Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun"]

# Monitor metadata from the OpenAQ archive location records.
MONITOR_META = {
    8415: ("Dhaka", "Bangladesh", "BGD", "UTC+06:00", 23.796373, 90.424614),
    8118: ("New Delhi", "India", "IND", "UTC+05:30", 28.63576, 77.22445),
    8039: ("Mumbai", "India", "IND", "UTC+05:30", 19.07283, 72.88261),
    8156: ("Karachi", "Pakistan", "PAK", "UTC+05:00", 24.8415, 67.0091),
    8664: ("Lahore", "Pakistan", "PAK", "UTC+05:00", 31.560078, 74.33589),
    8054: ("Colombo", "Sri Lanka", "LKA", "UTC+05:30", 6.913253, 79.848684),
    7153: ("Rangoon", "Myanmar", "MMR", "UTC+06:30", 16.8256, 96.1445),
}

# EPA 2024 24h breakpoints: (conc_lo, conc_hi, aqi_lo, aqi_hi)
EPA_BP = [
    (0.0, 9.0, 0, 50), (9.1, 35.4, 51, 100), (35.5, 55.4, 101, 150),
    (55.5, 125.4, 151, 200), (125.5, 225.4, 201, 300), (225.5, 325.4, 301, 500),
]
EPA_CATS = ["Good", "Moderate", "Unhealthy for Sensitive Groups",
            "Unhealthy", "Very Unhealthy", "Hazardous"]


def season_of(m: int) -> str:
    """South Asia convention: Dry Nov-Mar, Pre-monsoon Apr-May,
    Monsoon Jun-Sep, Post-monsoon Oct."""
    if m in (11, 12, 1, 2, 3):
        return "Dry"
    if m in (4, 5):
        return "Pre-monsoon"
    if m in (6, 7, 8, 9):
        return "Monsoon"
    return "Post-monsoon"


def aqi_of(c: float):
    for i, (lo, hi, alo, ahi) in enumerate(EPA_BP):
        if lo <= c <= hi:
            return round(alo + (ahi - alo) * (c - lo) / (hi - lo)), EPA_CATS[i]
    if c > 325.4:
        return 500, "Hazardous"
    return None, None


def main() -> None:
    print("1/5  loading hourly extract ...")
    with gzip.open(HOURLY_GZ, "rt") as fh:
        hourly = pd.read_csv(fh, dtype={"location_id": int})
    hourly["pm25"] = pd.to_numeric(hourly["pm25"], errors="coerce")
    hourly["date"] = pd.to_datetime(hourly["date_local"]).dt.date
    hourly["hour"] = hourly["hour"].astype(int)
    # duplicate (monitor, local day, hour) rows exist in the archive; when one
    # copy carries a real value and the other a sentinel NULL, keep the value
    hourly = hourly.sort_values("pm25", na_position="last")
    hourly = hourly.drop_duplicates(subset=["location_id", "date_local", "hour"],
                                    keep="first")

    monitors = pd.DataFrame(
        [(lid, m[0], m[1], m[2], m[3], f"US Diplomatic Post: {m[0]}", m[4], m[5])
         for lid, m in MONITOR_META.items()],
        columns=["location_id", "city", "country", "iso3", "tz",
                 "monitor_name", "lat", "lon"])

    print("2/5  aggregating to monitor-days (>= 18 valid hours) ...")
    g = hourly.groupby(["location_id", "date"])
    daily = g.agg(
        hours_present=("pm25", "size"),
        valid_hours=("pm25", "count"),
        pm25_mean=("pm25", "mean"),
        pm25_max_hour=("pm25", "max"),
    ).reset_index()
    daily = daily[daily["valid_hours"] >= 18].copy()

    aqi_vals, cat_vals = zip(*(aqi_of(c) for c in daily["pm25_mean"]))
    daily["aqi"] = aqi_vals
    daily["aqi_category"] = cat_vals
    daily["over_who_24h"] = (daily["pm25_mean"] > WHO_24H).astype(int)
    daily["over_epa_usg"] = (daily["pm25_mean"] > EPA_USG).astype(int)
    daily["over_epa_unh"] = (daily["pm25_mean"] > EPA_UNH).astype(int)

    daily["date_id"] = daily["date"].map(lambda d: d.year * 10000 + d.month * 100 + d.day)

    # --- registry + verification summary ---------------------------------------
    print("\n      monitor registry (derived from the extract):")
    reg_rows = []
    for lid, m in MONITOR_META.items():
        sub = hourly[hourly["location_id"] == lid]
        days = int((daily["location_id"] == lid).sum())
        reg_rows.append((lid, m[0], m[1], m[2], m[3], int(len(sub)),
                         str(sub["date"].min()), str(sub["date"].max()), days))
        print(f"      {m[0]:<11} {len(sub):6d} hourly rows  "
              f"{sub['date'].min()} .. {sub['date'].max()}  {days} valid days")
    pd.DataFrame(reg_rows, columns=["location_id", "city", "country", "iso3",
                                    "tz", "hourly_rows", "first_day", "last_day",
                                    "valid_days"]).to_csv(MONITORS, index=False)

    print("\n3/5  writing data/daily_pm25.csv ...")
    out = daily.merge(monitors[["location_id", "city", "country"]], on="location_id")
    out["year"] = out["date"].map(lambda d: d.year)
    out["month"] = out["date"].map(lambda d: d.month)
    out["month_name"] = out["month"].map(lambda m: MONTHS[m - 1])
    out["weekday"] = out["date"].map(lambda d: WEEKDAYS[d.weekday()])
    out["is_weekend"] = out["weekday"].isin(["Sat", "Sun"]).astype(int)
    out["season"] = out["month"].map(season_of)
    cols = ["city", "country", "date", "year", "month", "month_name",
            "weekday", "is_weekend", "season", "valid_hours", "hours_present",
            "pm25_mean", "pm25_max_hour", "aqi", "aqi_category",
            "over_who_24h", "over_epa_usg", "over_epa_unh"]
    out[cols].sort_values(["city", "date"]).to_csv(DAILY_CSV, index=False)

    print("4/5  building db/air_quality.db ...")
    if DB.exists():
        DB.unlink()
    DB.parent.mkdir(exist_ok=True)
    con = sqlite3.connect(DB)
    con.executescript(SCHEMA.read_text())

    # dim_monitors
    con.executemany(
        "INSERT INTO dim_monitors VALUES (?,?,?,?,?,?,?)",
        [(int(r.location_id), r.city, r.country, r.iso3, r.monitor_name,
          float(r.lat), float(r.lon)) for r in monitors.itertuples()])

    # dim_dates over the full data window
    d0, d1 = hourly["date"].min(), hourly["date"].max()
    rows_dates, cur = [], d0
    while cur <= d1:
        rows_dates.append((cur.year * 10000 + cur.month * 100 + cur.day,
                           cur.isoformat(), cur.year, cur.month, MONTHS[cur.month - 1],
                           cur.day, WEEKDAYS[cur.weekday()],
                           int(cur.weekday() >= 5), season_of(cur.month)))
        cur += timedelta(days=1)
    con.executemany("INSERT INTO dim_dates VALUES (?,?,?,?,?,?,?,?,?)", rows_dates)

    # fact_hourly_air (all reported hours, NULL pm25 kept as NULL)
    h = hourly.copy()
    h["date_id"] = h["date"].map(lambda d: d.year * 10000 + d.month * 100 + d.day)
    con.executemany(
        "INSERT INTO fact_hourly_air VALUES (?,?,?,?)",
        ((int(r.location_id), int(r.date_id), int(r.hour),
          None if pd.isna(r.pm25) else float(r.pm25))
         for r in h[["location_id", "date_id", "hour", "pm25"]].itertuples()))

    # fact_daily_air
    con.executemany(
        "INSERT INTO fact_daily_air VALUES (?,?,?,?,?,?,?,?,?,?)",
        ((int(r.location_id), int(r.date_id), int(r.valid_hours),
          round(float(r.pm25_mean), 2), round(float(r.pm25_max_hour), 1),
          int(r.aqi) if pd.notna(r.aqi) else None, r.aqi_category,
          int(r.over_who_24h), int(r.over_epa_usg), int(r.over_epa_unh))
         for r in daily.itertuples()))
    con.commit()

    print("5/5  sanity headline numbers (Dhaka, latest complete year 2024) ...")
    cur = con.cursor()
    checks = {
        "dhaka_2024_mean": "SELECT ROUND(AVG(pm25_mean),1) FROM fact_daily_air f "
                           "JOIN dim_monitors m USING(location_id) "
                           "JOIN dim_dates d USING(date_id) "
                           "WHERE m.city='Dhaka' AND d.year=2024",
        "dhaka_2024_days": "SELECT COUNT(*) FROM fact_daily_air f "
                           "JOIN dim_monitors m USING(location_id) "
                           "JOIN dim_dates d USING(date_id) "
                           "WHERE m.city='Dhaka' AND d.year=2024",
        "rows_hourly": "SELECT COUNT(*) FROM fact_hourly_air",
        "rows_daily": "SELECT COUNT(*) FROM fact_daily_air",
    }
    for name, q in checks.items():
        print(f"      {name:18s} = {cur.execute(q).fetchone()[0]}")
    con.close()
    print("\n done. next: sqlite3 db/air_quality.db < sql/queries.sql")


if __name__ == "__main__":
    main()
