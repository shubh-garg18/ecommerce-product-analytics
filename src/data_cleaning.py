"""Load raw CSVs into PostgreSQL, build the cleaned star schema, run data-quality checks.

    python src/data_cleaning.py            # all steps
    python src/data_cleaning.py --step load|model|quality
"""
import argparse
import json
import time

from db import ROOT, connect, named_queries, query_df, run_file

RAW_DIR = ROOT / "data" / "raw"
OUTPUTS = ROOT / "outputs"
RAW_FILES = ["2019-Oct.csv", "2019-Nov.csv", "2019-Dec.csv", "2020-Jan.csv", "2020-Feb.csv"]
CSV_COLUMNS = "event_time, event_type, product_id, category_id, category_code, brand, price, user_id, user_session"


def load_raw(conn):
    run_file(conn, "00_raw_schema.sql")
    for name in RAW_FILES:
        t0 = time.time()
        conn.execute(f"ALTER TABLE raw.events ALTER COLUMN source_file SET DEFAULT '{name}'")
        with conn.cursor() as cur:
            with cur.copy(f"COPY raw.events ({CSV_COLUMNS}) FROM STDIN WITH (FORMAT csv, HEADER true)") as copy:
                with open(RAW_DIR / name, "rb") as f:
                    while chunk := f.read(1 << 20):
                        copy.write(chunk)
        n = conn.execute("SELECT count(*) FROM raw.events WHERE source_file = %s", (name,)).fetchone()[0]
        print(f"  loaded {name}: {n:,} rows in {time.time() - t0:.0f}s")
    conn.execute("ALTER TABLE raw.events ALTER COLUMN source_file DROP DEFAULT")
    conn.execute("ANALYZE raw.events")


def build_model(conn):
    run_file(conn, "00_star_schema.sql")


def run_quality(conn):
    report = {}
    for name, sql in named_queries("01_data_quality.sql").items():
        df = query_df(conn, sql)
        report[name] = df.to_dict(orient="records")
        print(f"\n-- {name}\n{df.to_string(index=False)}")
    (OUTPUTS / "data_quality.json").write_text(json.dumps(report, indent=2, default=str))


STEPS = {"load": load_raw, "model": build_model, "quality": run_quality}

if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--step", choices=list(STEPS))
    args = parser.parse_args()
    with connect() as conn:
        for step, fn in STEPS.items():
            if args.step in (None, step):
                print(f"[{step}]")
                fn(conn)
