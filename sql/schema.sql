-- ---------------------------------------------------------------------------
-- Dhaka Air Intelligence - star schema
-- Source: OpenAQ archive, hourly PM2.5 from 7 US Diplomatic Post monitors
-- Built by: python/build_model.py   (run it, do not edit the db by hand)
-- ---------------------------------------------------------------------------

DROP TABLE IF EXISTS fact_hourly_air;
DROP TABLE IF EXISTS fact_daily_air;
DROP TABLE IF EXISTS dim_dates;
DROP TABLE IF EXISTS dim_monitors;

-- One row per reference monitor (grain: monitor)
CREATE TABLE dim_monitors (
    location_id  INTEGER PRIMARY KEY,      -- OpenAQ location id
    city         TEXT NOT NULL,
    country      TEXT NOT NULL,
    iso3         TEXT,                     -- World Bank country code
    monitor_name TEXT,                     -- station label in the archive
    latitude     REAL,
    longitude    REAL
);

-- One row per calendar day in the data window (grain: day)
CREATE TABLE dim_dates (
    date_id    INTEGER PRIMARY KEY,        -- YYYYMMDD (smart key)
    date       TEXT NOT NULL UNIQUE,       -- ISO date
    year       INTEGER NOT NULL,
    month      INTEGER NOT NULL,
    month_name TEXT NOT NULL,
    day        INTEGER NOT NULL,
    weekday    TEXT NOT NULL,
    is_weekend INTEGER NOT NULL,           -- 1 = Sat/Sun
    season     TEXT NOT NULL               -- South Asia convention:
                                           -- Dry = Nov-Mar, Pre-monsoon = Apr-May,
                                           -- Monsoon = Jun-Sep, Post-monsoon = Oct
);

-- One row per monitor-hour as reported (grain: monitor x local hour)
-- pm25 is NULL when the monitor sent a sentinel/negative/out-of-range value.
CREATE TABLE fact_hourly_air (
    location_id INTEGER NOT NULL REFERENCES dim_monitors(location_id),
    date_id     INTEGER NOT NULL REFERENCES dim_dates(date_id),
    hour_local  INTEGER NOT NULL,          -- 0..23 in the monitor's own timezone
    pm25        REAL                       -- micrograms per cubic metre
);
CREATE INDEX idx_hourly_loc_date ON fact_hourly_air(location_id, date_id);

-- One row per monitor-day that passed the quality gate (grain: monitor x day)
-- A day is kept only when at least 18 of 24 hours reported a valid value.
CREATE TABLE fact_daily_air (
    location_id     INTEGER NOT NULL REFERENCES dim_monitors(location_id),
    date_id         INTEGER NOT NULL REFERENCES dim_dates(date_id),
    valid_hours     INTEGER NOT NULL,      -- 18..24
    pm25_mean       REAL NOT NULL,         -- mean of valid hours
    pm25_max_hour   REAL,                  -- max single hour of the day
    aqi             INTEGER,               -- US EPA AQI from the 24h mean
    aqi_category    TEXT,                  -- Good .. Hazardous
    over_who_24h    INTEGER NOT NULL,      -- 1 when pm25_mean > 15  (WHO 2021 24h AQG)
    over_epa_usg    INTEGER NOT NULL,      -- 1 when pm25_mean > 35.4 (EPA 'unhealthy for sensitive groups')
    over_epa_unh    INTEGER NOT NULL       -- 1 when pm25_mean > 55.4 (EPA 'unhealthy')
);
CREATE INDEX idx_daily_loc      ON fact_daily_air(location_id);
CREATE INDEX idx_daily_date     ON fact_daily_air(date_id);
CREATE INDEX idx_daily_category ON fact_daily_air(aqi_category);
