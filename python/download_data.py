#!/usr/bin/env python3
"""
download_data.py
----------------
Reproduce data/hourly_pm25.csv.gz from scratch.

Pulls the complete hourly PM2.5 history of the seven US Diplomatic Post
monitors from the PUBLIC, KEYLESS OpenAQ S3 archive
(https://openaq-data-archive.s3.amazonaws.com), applies the documented
cleaning screens, and writes the consolidated hourly extract this project
ships with. No API keys, no credentials - the archive is public.

Peer set (all "US Diplomatic Post" reference-grade BAM monitors, the same
instrument family as the Dhaka monitor):
    8415 Dhaka (subject), 8118 New Delhi, 8039 Mumbai, 8156 Karachi,
    8664 Lahore, 8054 Colombo, 7153 Rangoon

Cleaning screens applied here (documented, not silent):
    - keep parameter == 'pm25' only (some posts also report o3)
    - sentinel / negative values (< 0, e.g. -999) -> NULL
    - readings > 980 ug/m3 -> NULL (BAM instrument-range ceiling artifacts
      that repeat verbatim, e.g. exactly 985.0 on multiple Dhaka days)
    - timestamps converted from UTC to each monitor's local time so that
      "a day" means the same thing in every city

Output: data/hourly_pm25.csv.gz  (~400k rows, one row per monitor-hour)
Runtime: ~10 minutes and ~17k small files; be polite, it is a free archive.

Run:  python3 python/download_data.py
"""

import concurrent.futures as cf
import csv
import gzip
import io
import json
import sys
import time
import urllib.parse
import urllib.request
import xml.etree.ElementTree as ET
from pathlib import Path

import pandas as pd

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / "data" / "hourly_pm25.csv.gz"

BUCKET = "https://openaq-data-archive.s3.amazonaws.com"
NS = {"s3": "http://s3.amazonaws.com/doc/2006-03-01/"}
HEADERS = {"User-Agent": "dhaka-air-intelligence/1.0 (portfolio project)"}

MONITORS = {
    8415: ("Dhaka", "Asia/Dhaka"),
    8118: ("New Delhi", "Asia/Kolkata"),
    8039: ("Mumbai", "Asia/Kolkata"),
    8156: ("Karachi", "Asia/Karachi"),
    8664: ("Lahore", "Asia/Karachi"),
    8054: ("Colombo", "Asia/Colombo"),
    7153: ("Rangoon", "Asia/Yangon"),
}


def http_get(url: str, timeout: int = 40, retries: int = 3) -> bytes:
    last = None
    for attempt in range(retries):
        try:
            req = urllib.request.Request(url, headers=HEADERS)
            with urllib.request.urlopen(req, timeout=timeout) as r:
                return r.read()
        except Exception as exc:  # noqa: BLE001
            last = exc
            time.sleep(1.5 * (attempt + 1))
    raise RuntimeError(f"failed after {retries} tries: {url} :: {last}")


def list_keys(loc_id: int) -> list:
    keys, token = [], None
    while True:
        url = (f"{BUCKET}/?list-type=2&prefix=records/csv.gz/locationid={loc_id}/"
               f"&max-keys=1000")
        if token:
            url += "&continuation-token=" + urllib.parse.quote(token)
        tree = ET.fromstring(http_get(url))
        for c in tree.findall(".//s3:Contents", NS):
            keys.append(c.find("s3:Key", NS).text)
        t = tree.find("s3:NextContinuationToken", NS)
        if t is None:
            return keys
        token = t.text


def fetch_one(key: str) -> bytes:
    return http_get(f"{BUCKET}/{urllib.parse.quote(key)}")


def parse_pm25(raw: bytes) -> pd.DataFrame | None:
    with gzip.open(io.BytesIO(raw), "rt", encoding="utf-8", newline="") as fh:
        rows = list(csv.DictReader(fh))
    if not rows:
        return None
    df = pd.DataFrame(rows)
    # OpenAQ schema drift: older files say 'measurand', newer say 'parameter'
    if "measurand" in df.columns and "parameter" not in df.columns:
        df = df.rename(columns={"measurand": "parameter"})
    df = df[df["parameter"] == "pm25"].copy()
    if df.empty:
        return None
    df["value"] = pd.to_numeric(df["value"], errors="coerce")
    return df


def main() -> int:
    parts, log = [], []
    for loc_id, (city, tz) in MONITORS.items():
        keys = sorted(k for k in list_keys(loc_id) if k.endswith(".csv.gz"))
        print(f"[{loc_id} {city}] {len(keys)} daily archive files", flush=True)

        frames = []
        with cf.ThreadPoolExecutor(max_workers=16) as ex:
            for i, (key, raw) in enumerate(
                    zip(keys, ex.map(fetch_one, keys)), 1):
                try:
                    df = parse_pm25(raw)
                    if df is not None:
                        frames.append(df)
                except Exception as exc:  # noqa: BLE001
                    log.append({"key": key, "error": str(exc)[:200]})
                if i % 1000 == 0:
                    print(f"    {i}/{len(keys)}", flush=True)
        if not frames:
            print(f"    no pm25 rows for {city} - skipped", flush=True)
            continue
        df = pd.concat(frames, ignore_index=True)

        # screens
        n_raw = len(df)
        n_sentinel = int((df["value"] < 0).sum())
        df.loc[df["value"] < 0, "value"] = float("nan")
        n_ceiling = int((df["value"] > 980).sum())
        df.loc[df["value"] > 980, "value"] = float("nan")

        # UTC -> monitor-local
        dt_utc = pd.to_datetime(df["datetime"], utc=True)
        dt_local = dt_utc.dt.tz_convert(tz)
        out = pd.DataFrame({
            "location_id": loc_id,
            "datetime_utc": dt_utc.dt.strftime("%Y-%m-%dT%H:%M:%SZ"),
            "datetime_local": dt_local.dt.strftime("%Y-%m-%dT%H:%M:%S"),
            "date_local": dt_local.dt.strftime("%Y-%m-%d"),
            "hour": dt_local.dt.hour,
            "pm25": df["value"].values,
        })
        parts.append(out)
        log.append({"location_id": loc_id, "city": city,
                    "rows": n_raw, "sentinel_or_negative": n_sentinel,
                    "ceiling_artifacts": n_ceiling})
        print(f"    {n_raw:,} rows kept ({n_sentinel} sentinel, "
              f"{n_ceiling} ceiling -> NULL)", flush=True)

    if not parts:
        print("no data pulled - check network", file=sys.stderr)
        return 1

    OUT.parent.mkdir(parents=True, exist_ok=True)
    full = pd.concat(parts, ignore_index=True)
    with gzip.open(OUT, "wt", newline="") as fh:
        full.to_csv(fh, index=False)
    (OUT.parent / "download_log.json").write_text(json.dumps(log, indent=2))
    print(f"\nwrote {OUT} ({len(full):,} rows)")
    print("next: python3 python/build_model.py")
    return 0


if __name__ == "__main__":
    sys.exit(main())
