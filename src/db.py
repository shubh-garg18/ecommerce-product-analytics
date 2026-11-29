"""Shared PostgreSQL connection and named-query helpers.

SQL files mark each statement with a `-- name: <query_name>` line. Everything up to
the next marker belongs to that statement, so any metric can be cited as
`sql/<file>.sql#<query_name>` and re-run on its own.
"""
import os
import re
import time
from decimal import Decimal
from pathlib import Path

import pandas as pd
import psycopg

ROOT = Path(__file__).resolve().parents[1]
SQL_DIR = ROOT / "sql"
DSN = os.getenv("ECOM_DSN", "host=localhost port=5440 dbname=ecom")

_MARKER = re.compile(r"^--\s*name:\s*(\w+)\s*$", re.MULTILINE)


def connect():
    return psycopg.connect(DSN, autocommit=True)


def named_queries(sql_file):
    """Return {name: sql} for every `-- name:` block in a file, in file order."""
    text = (SQL_DIR / sql_file).read_text()
    parts = _MARKER.split(text)
    # parts = [preamble, name1, body1, name2, body2, ...]
    return {parts[i]: parts[i + 1].strip() for i in range(1, len(parts), 2)}


def run_file(conn, sql_file, verbose=True):
    """Execute every named block of a DDL/build file in order."""
    for name, sql in named_queries(sql_file).items():
        t0 = time.time()
        conn.execute(sql)
        if verbose:
            print(f"  {sql_file}#{name:<32} {time.time() - t0:6.1f}s")


def _clean(v):
    if isinstance(v, Decimal):
        return int(v) if v == v.to_integral_value() and abs(v) < 2**53 else float(v)
    return v


def query_df(conn, sql):
    """Run one statement; return its result as a DataFrame, or None for DDL."""
    cur = conn.execute(sql)
    if cur.description is None:
        return None
    cols = [d.name for d in cur.description]
    rows = [[_clean(v) for v in r] for r in cur.fetchall()]
    return pd.DataFrame(rows, columns=cols)
