#!/usr/bin/env python3
"""
run_queries.py
--------------
Execute every named query in sql/queries.sql against db/air_quality.db and
store each result as CSV under sql/results/ (same name as the query).

The dashboard mockup, the Excel summary and the README findings all read
these CSVs - so every published number stays traceable to one query.

Run:  python3 python/run_queries.py        (build the db first)
"""

import re
import sqlite3
from pathlib import Path

import pandas as pd

ROOT = Path(__file__).resolve().parents[1]
DB = ROOT / "db" / "air_quality.db"
QUERIES = ROOT / "sql" / "queries.sql"
RESULTS = ROOT / "sql" / "results"

NAME_RE = re.compile(r"^--\s*(q\d{2}_[a-z0-9_]+)", re.IGNORECASE)


def main() -> None:
    RESULTS.mkdir(parents=True, exist_ok=True)
    con = sqlite3.connect(DB)
    text = QUERIES.read_text()

    blocks, current_name, buf = [], None, []
    for line in text.splitlines():
        m = NAME_RE.match(line)
        if m:
            if current_name and any(l.strip() for l in buf):
                blocks.append((current_name, "\n".join(buf)))
            current_name, buf = m.group(1), []
        elif current_name is not None:
            buf.append(line)
    if current_name and any(l.strip() for l in buf):
        blocks.append((current_name, "\n".join(buf)))

    for name, sql in blocks:
        try:
            df = pd.read_sql_query(sql, con)
        except Exception as exc:  # noqa: BLE001
            print(f"[FAIL] {name}: {exc}")
            continue
        out = RESULTS / f"{name}.csv"
        df.to_csv(out, index=False)
        print(f"[ok]   {name:36s} {len(df):5d} rows -> {out.relative_to(ROOT)}")
    con.close()


if __name__ == "__main__":
    main()
