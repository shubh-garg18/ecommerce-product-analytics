"""Run the analysis SQL (02-06), then build outputs/metrics.json, statistical tests and charts.

    python src/analysis.py                # query Postgres, save tables, metrics, tests, charts
    python src/analysis.py --from-tables  # reuse outputs/tables/*.csv and data/processed (no database)

Every value in metrics.json carries a `source`: the `sql/<file>#<query>` that produced it,
or the function here that derived it from those query results.
"""
import argparse
import json
import math
import time
from datetime import date

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np
import pandas as pd
from matplotlib.colors import LinearSegmentedColormap
from matplotlib.ticker import MaxNLocator
from scipy import stats

from db import ROOT, connect, named_queries, query_df

OUTPUTS = ROOT / "outputs"
TABLES = OUTPUTS / "tables"
CHARTS = OUTPUTS / "charts"
PROCESSED = ROOT / "data" / "processed"
ANALYSIS_FILES = ["02_core_metrics.sql", "03_funnel_analysis.sql", "04_cohort_retention.sql",
                  "05_repeat_purchase.sql", "06_customer_segmentation.sql"]
# Model + segment tables exported for Power BI; fact_events (20M rows) stays in Postgres.
EXPORT_TABLES = ["mart.dim_date", "mart.dim_customer", "mart.dim_product", "mart.fact_orders",
                 "mart.fact_order_items", "mart.agg_daily_funnel", "mart.customer_rfm"]


# ---------------------------------------------------------------- SQL
def run_sql():
    """Execute every named block; save each SELECT result to outputs/tables/<file>__<query>.csv."""
    TABLES.mkdir(parents=True, exist_ok=True)
    results = {}
    with connect() as conn:
        for sql_file in ["01_data_quality.sql"] + ANALYSIS_FILES:
            for name, sql in named_queries(sql_file).items():
                if sql_file.startswith("01") and name != "table_row_counts":
                    continue
                t0 = time.time()
                df = query_df(conn, sql)
                print(f"  {sql_file}#{name:<40} {time.time() - t0:6.1f}s", flush=True)
                if df is not None:
                    df.to_csv(TABLES / f"{sql_file[:-4]}__{name}.csv", index=False)
                    results[name] = (sql_file, df)
        export_processed(conn)
    return results


def export_processed(conn):
    PROCESSED.mkdir(parents=True, exist_ok=True)
    for table in EXPORT_TABLES:
        out = PROCESSED / f"{table.split('.')[1]}.csv"
        with conn.cursor() as cur, open(out, "wb") as f:
            with cur.copy(f"COPY {table} TO STDOUT WITH (FORMAT csv, HEADER true)") as copy:
                for chunk in copy:
                    f.write(chunk)
        print(f"  exported {table} -> {out.relative_to(ROOT)}", flush=True)


def load_tables():
    results = {}
    for path in sorted(TABLES.glob("*.csv")):
        sql_file, name = path.stem.split("__")
        results[name] = (f"{sql_file}.sql", pd.read_csv(path))
    return results


# ---------------------------------------------------------------- metrics.json
def py(v):
    if isinstance(v, (np.integer,)):
        return int(v)
    if isinstance(v, (np.floating, float)):
        return None if math.isnan(v) else float(v)
    if isinstance(v, (np.bool_,)):
        return bool(v)
    if isinstance(v, (pd.Timestamp, date)):
        return v.isoformat()[:10]
    return v


class Metrics:
    def __init__(self, results):
        self.r = results
        self.data = {}

    def df(self, query):
        return self.r[query][1]

    def put(self, section, key, value, query, note=None):
        source = f"sql/{self.r[query][0]}#{query}" if query in self.r else query
        entry = {"value": py(value), "source": source}
        if note:
            entry["note"] = note
        self.data.setdefault(section, {})[key] = entry

    def table(self, query):
        df = self.df(query)
        self.data.setdefault("tables", {})[query] = [
            {k: py(v) for k, v in row.items()} for row in df.to_dict(orient="records")]


class Row(dict):
    """A result row with per-column types preserved (df.iloc / iterrows upcast mixed rows to
    float64, which silently corrupts 19-digit category IDs)."""
    __getattr__ = dict.__getitem__


def records(df):
    return [Row(r) for r in df.to_dict(orient="records")]


def first(df):
    return records(df)[0]


def row_where(df, col, val):
    return first(df[df[col].astype(str) == str(val)])


def build_metrics(results):
    m = Metrics(results)
    counts = m.df("table_row_counts").set_index("table_name").row_count
    m.data["meta"] = {
        "dataset": "eCommerce Events History in Cosmetics Shop (REES46 / Open CDP)",
        "source_url": "https://www.kaggle.com/datasets/mkechinov/ecommerce-events-history-in-cosmetics-shop",
        "window_utc": "2019-10-01 00:00 to 2020-03-01 00:00 (exclusive)",
        "revenue_definition": "sum of valid purchase-event prices (GMV proxy; quantity not recorded; "
                              "currency not stated by the source)",
        "order_definition": "a user's purchase events within one session, split when consecutive "
                            "purchases are > 30 minutes apart (source has no order ID)",
    }
    m.put("meta", "raw_rows", counts["raw.events"], "table_row_counts")
    m.put("meta", "valid_events", counts["mart.fact_events"], "table_row_counts")
    m.put("meta", "excluded_events", counts["raw.events"] - counts["mart.fact_events"], "table_row_counts")
    m.put("meta", "valid_events_pct",
          round(100 * counts["mart.fact_events"] / counts["raw.events"], 2), "table_row_counts")
    m.put("meta", "excluded_events_pct",
          round(100 * (counts["raw.events"] - counts["mart.fact_events"]) / counts["raw.events"], 2), "table_row_counts")

    # --- core
    core = first(m.df("core_totals"))
    for k in ["total_users", "total_sessions", "products_seen", "total_customers", "total_orders",
              "total_items", "total_revenue", "aov", "median_order_value", "orders_per_customer",
              "items_per_order", "revenue_per_customer", "repeat_customer_rate_pct",
              "user_to_customer_pct", "active_customers_last_30d"]:
        m.put("core", k, core[k], "core_totals")
    m.table("monthly_kpis")
    mk = m.df("monthly_kpis")
    peak = first(mk.loc[[mk.orders.idxmax()]])
    m.put("core", "peak_month_by_orders", str(peak.month)[:7], "monthly_kpis")
    m.put("core", "peak_month_orders", peak.orders, "monthly_kpis")
    for r in records(mk):
        mon = str(r.month)[:7]
        if not pd.isna(r.orders_mom_pct):
            m.put("core", f"orders_mom_pct_{mon}", r.orders_mom_pct, "monthly_kpis")
            m.put("core", f"revenue_mom_pct_{mon}", r.revenue_mom_pct, "monthly_kpis")
        m.put("core", f"revenue_from_returning_pct_{mon}", r.revenue_from_returning_pct, "monthly_kpis")
    fr = m.df("first_vs_repeat_orders").set_index("order_type")
    m.put("core", "first_order_aov", fr.loc["first_order", "aov"], "first_vs_repeat_orders")
    m.put("core", "repeat_order_aov", fr.loc["repeat_order", "aov"], "first_vs_repeat_orders")
    m.put("core", "first_order_items_per_order", fr.loc["first_order", "items_per_order"], "first_vs_repeat_orders")
    m.put("core", "repeat_order_items_per_order", fr.loc["repeat_order", "items_per_order"], "first_vs_repeat_orders")
    m.table("first_vs_repeat_orders")

    cat = m.df("category_performance")
    top = first(cat)
    m.put("core", "top_category_id", str(top.category_id), "category_performance")
    m.put("core", "top_category_revenue_share_pct", top.revenue_share_pct, "category_performance")
    cc = first(m.df("category_concentration"))
    for k in ["categories_with_sales", "categories_for_50pct_revenue", "categories_for_80pct_revenue",
              "top10_category_revenue_pct"]:
        m.put("core", k, cc[k], "category_concentration")
    m.data["tables"]["category_performance_top15"] = [
        {k: py(v) for k, v in r.items()} for r in cat.head(15).to_dict(orient="records")]
    cats = records(cat)
    most_items = max(cats, key=lambda r: r["items"])
    for label, r in [("cat_rank1", cats[0]), ("cat_rank2", cats[1]), ("cat_most_items", most_items)]:
        m.put("core", f"{label}_id", str(r.category_id), "category_performance")
        for k in ["revenue_rank", "items", "revenue_share_pct", "pct_of_orders_containing", "avg_item_price",
                  "aov_of_orders_containing", "category_repurchase_rate_pct"]:
            m.put("core", f"{label}_{k}", r[k], "category_performance")
    brand = m.df("brand_performance")
    unknown = row_where(brand, "brand", "(unknown)")
    m.put("core", "unknown_brand_revenue_share_pct", unknown.revenue_share_pct, "brand_performance")
    named = first(brand[brand.brand != "(unknown)"])
    m.put("core", "top_named_brand", named.brand, "brand_performance")
    m.put("core", "top_named_brand_revenue_share_pct", named.revenue_share_pct, "brand_performance")
    conc = first(m.df("customer_revenue_concentration"))
    for k in conc:
        m.put("core", k, conc[k], "customer_revenue_concentration")
    day = first(m.df("daily_orders_profile"))
    m.put("core", "peak_order_date", str(day.order_date)[:10], "daily_orders_profile")
    m.put("core", "peak_day_orders", day.orders, "daily_orders_profile")
    m.put("core", "peak_day_orders_vs_daily_avg", day.orders_vs_daily_avg, "daily_orders_profile")

    # --- funnel
    fs = m.df("funnel_session_stages").set_index("step")
    m.table("funnel_session_stages")
    m.put("funnel", "session_viewed", fs.loc[1, "sessions"], "funnel_session_stages")
    m.put("funnel", "session_carted", fs.loc[2, "sessions"], "funnel_session_stages")
    m.put("funnel", "session_purchased", fs.loc[3, "sessions"], "funnel_session_stages")
    m.put("funnel", "session_view_to_cart_pct", fs.loc[2, "step_conversion_pct"], "funnel_session_stages")
    m.put("funnel", "session_cart_to_purchase_pct", fs.loc[3, "step_conversion_pct"], "funnel_session_stages")
    m.put("funnel", "session_view_to_purchase_pct", fs.loc[3, "pct_of_viewing_sessions"], "funnel_session_stages")
    worst = fs.loc[[2, 3], "step_drop_off_pct"].idxmax()
    m.put("funnel", "session_largest_dropoff_stage", f"{fs.loc[worst - 1, 'stage']} -> {fs.loc[worst, 'stage']}",
          "funnel_session_stages", "session-level; the step with the highest step_drop_off_pct")
    m.put("funnel", "session_largest_dropoff_pct", fs.loc[worst, "step_drop_off_pct"], "funnel_session_stages")
    m.put("funnel", "session_largest_dropoff_sessions", int(fs.loc[worst, "dropped"]), "funnel_session_stages")
    ss = first(m.df("funnel_session_summary"))
    for k in ss:
        m.put("funnel", k, ss[k], "funnel_session_summary")
    fu = m.df("funnel_user_stages").set_index("step")
    m.table("funnel_user_stages")
    m.put("funnel", "user_viewed", fu.loc[1, "users"], "funnel_user_stages")
    m.put("funnel", "user_carted", fu.loc[2, "users"], "funnel_user_stages")
    m.put("funnel", "user_purchased", fu.loc[3, "users"], "funnel_user_stages")
    m.put("funnel", "user_view_to_cart_pct", fu.loc[2, "step_conversion_pct"], "funnel_user_stages")
    m.put("funnel", "user_cart_to_purchase_pct", fu.loc[3, "step_conversion_pct"], "funnel_user_stages")
    m.put("funnel", "user_view_to_purchase_pct", fu.loc[3, "pct_of_viewers"], "funnel_user_stages")
    uworst = fu.loc[[2, 3], "step_drop_off_pct"].idxmax()
    m.put("funnel", "user_largest_dropoff_stage", f"{fu.loc[uworst - 1, 'stage']} -> {fu.loc[uworst, 'stage']}",
          "funnel_user_stages", "user-level (whole window); the step with the highest step_drop_off_pct")
    m.put("funnel", "user_largest_dropoff_pct", fu.loc[uworst, "step_drop_off_pct"], "funnel_user_stages")
    m.put("funnel", "user_largest_dropoff_users", int(fu.loc[uworst, "dropped"]), "funnel_user_stages")
    vt = m.df("funnel_visitor_type_nov_feb").set_index("visitor_type")
    for t in ["new", "returning"]:
        for k in ["view_to_cart_pct", "cart_to_purchase_pct", "view_to_purchase_pct"]:
            m.put("funnel", f"{t}_{k}", vt.loc[t, k], "funnel_visitor_type_nov_feb",
                  "user-months Nov 2019-Feb 2020 pooled")
    m.table("funnel_user_monthly_by_visitor_type")
    m.table("funnel_by_price_band")
    for r in records(m.df("funnel_by_price_band")):
        band = r.price_band[3:].replace("<", "lt").replace("+", "plus").replace("-", "_")
        m.put("funnel", f"view_to_cart_pct_price_{band}", r.view_to_cart_pct, "funnel_by_price_band")
        m.put("funnel", f"cart_to_purchase_pct_price_{band}", r.cart_to_purchase_pct, "funnel_by_price_band")
    m.table("funnel_by_category")
    fc = records(m.df("funnel_by_category"))
    for label, r in [("highest", max(fc, key=lambda x: x["view_to_cart_pct"])),
                     ("lowest", min(fc, key=lambda x: x["view_to_cart_pct"]))]:
        note = "among the 10 categories with the most viewed (user, product) pairs"
        m.put("funnel", f"{label}_view_to_cart_category", str(r.category_id), "funnel_by_category", note)
        m.put("funnel", f"{label}_view_to_cart_category_pct", r.view_to_cart_pct, "funnel_by_category", note)
    ca = first(m.df("cart_abandonment"))
    for k in ca:
        m.put("funnel", k, ca[k], "cart_abandonment")

    # --- retention
    dn = m.df("cohort_dn_retention")
    m.table("cohort_dn_retention")
    allrow = row_where(dn, "cohort", "All")
    for k in ["d7_eligible", "d7_retained", "d7_retention_pct", "d30_eligible", "d30_retained", "d30_retention_pct"]:
        m.put("retention", k, allrow[k], "cohort_dn_retention")
    m.table("cohort_summary")
    m.table("cohort_retention_matrix")
    m.table("cohort_cumulative_revenue")
    mat = m.df("cohort_retention_matrix")
    m1 = mat[mat.month_offset == 1].copy()
    m1["cohort"] = m1.cohort_month.astype(str).str[:7]
    for r in records(m1):
        m.put("retention", f"m1_retention_pct_{r.cohort}", r.retention_pct, "cohort_retention_matrix")
    for label, pool in [("", m1), ("_excl_oct", m1[m1.cohort != "2019-10"])]:
        best, worst_c = first(pool.loc[[pool.retention_pct.idxmax()]]), first(pool.loc[[pool.retention_pct.idxmin()]])
        note = "M1 retention, cohorts with an observable month 1" + (
            "; excludes the left-censored 2019-10 cohort" if label else "")
        m.put("retention", f"best_cohort_m1{label}", best.cohort, "cohort_retention_matrix", note)
        m.put("retention", f"best_cohort_m1_pct{label}", best.retention_pct, "cohort_retention_matrix", note)
        m.put("retention", f"worst_cohort_m1{label}", worst_c.cohort, "cohort_retention_matrix", note)
        m.put("retention", f"worst_cohort_m1_pct{label}", worst_c.retention_pct, "cohort_retention_matrix", note)
    d30 = dn[(dn.cohort != "All") & dn.d30_retention_pct.notna()]
    for r in records(d30):
        m.put("retention", f"d30_retention_pct_{r.cohort}", r.d30_retention_pct, "cohort_dn_retention")
    for r in records(dn[dn.cohort != "All"]):
        if not pd.isna(r.d7_retention_pct):
            m.put("retention", f"d7_retention_pct_{r.cohort}", r.d7_retention_pct, "cohort_dn_retention")
    m.table("visitor_retention_matrix")

    # --- repeat
    rs = first(m.df("repeat_summary"))
    for k in rs:
        m.put("repeat", k, rs[k], "repeat_summary")
    t2 = first(m.df("time_to_second_order"))
    m.put("repeat", "median_days_to_second_order", t2.median_days, "time_to_second_order")
    for k in ["p25_days", "p75_days", "within_1d_pct", "within_7d_pct", "within_30d_pct"]:
        m.put("repeat", f"second_order_{k}", t2[k], "time_to_second_order")
    m.table("order_frequency_distribution")
    fov = m.df("repeat_by_first_order_value")
    m.table("repeat_by_first_order_value")
    q1, q4 = row_where(fov, "segment", "Q1 (lowest)"), row_where(fov, "segment", "Q4 (highest)")
    m.put("repeat", "d30_repeat_q1_pct", q1.d30_repeat_pct, "repeat_by_first_order_value")
    m.put("repeat", "d30_repeat_q4_pct", q4.d30_repeat_pct, "repeat_by_first_order_value")
    m.put("repeat", "first_order_value_q1_max", q1.max_first_order_value, "repeat_by_first_order_value")
    m.put("repeat", "first_order_value_q4_min", q4.min_first_order_value, "repeat_by_first_order_value")
    for q in ["repeat_by_first_basket_size", "repeat_by_first_order_category", "repeat_by_purchase_timing",
              "repeat_by_value_and_basket"]:
        m.table(q)
    for r in records(m.df("repeat_by_value_and_basket")):
        key = ("high_value" if r.value_half.startswith("above") else "low_value") + "_" + \
              ("many_items" if r.basket_half.startswith("above") else "few_items")
        m.put("repeat", f"d30_repeat_pct_{key}", r.d30_repeat_pct, "repeat_by_value_and_basket",
              f"split at median first-order value {r.median_value} and median items {r.median_items}")
    bs = m.df("repeat_by_first_basket_size")
    for r in records(bs):
        m.put("repeat", f"d30_repeat_pct_basket_{r.segment.replace(' ', '_').replace('+', 'plus')}",
              r.d30_repeat_pct, "repeat_by_first_basket_size")
    tm = m.df("repeat_by_purchase_timing")
    for r in records(tm):
        m.put("repeat", f"d30_repeat_pct_timing_{r.segment[0]}", r.d30_repeat_pct, "repeat_by_purchase_timing",
              r.segment[3:])
    rc = m.df("repeat_by_first_order_category")
    rc_best, rc_worst = records(rc)[0], records(rc)[-1]
    m.put("repeat", "best_first_category", str(rc_best.category_id), "repeat_by_first_order_category")
    m.put("repeat", "best_first_category_d30_pct", rc_best.d30_repeat_pct, "repeat_by_first_order_category")
    m.put("repeat", "worst_first_category", str(rc_worst.category_id), "repeat_by_first_order_category")
    m.put("repeat", "worst_first_category_d30_pct", rc_worst.d30_repeat_pct, "repeat_by_first_order_category")

    # --- segments
    for q in ["rfm_segment_definitions", "rfm_segment_summary", "value_tier_summary",
              "frequency_recency_grid", "activity_status"]:
        m.table(q)
    for r in records(m.df("rfm_segment_summary")):
        slug = r.rfm_segment[2:].lower().replace(" ", "_").replace("-", "_")
        m.put("segments", f"{slug}_customers", r.customers, "rfm_segment_summary")
        m.put("segments", f"{slug}_customers_pct", r.customers_pct, "rfm_segment_summary")
        m.put("segments", f"{slug}_revenue_pct", r.revenue_pct, "rfm_segment_summary")
        m.put("segments", f"{slug}_aov", r.aov, "rfm_segment_summary")
    vt4 = row_where(m.df("value_tier_summary"), "m_score", 4)
    m.put("segments", "top_spend_quartile_revenue_pct", vt4.revenue_pct, "value_tier_summary")
    m.put("segments", "top_spend_quartile_repeat_rate_pct", vt4.repeat_rate_pct, "value_tier_summary")
    act = row_where(m.df("activity_status"), "status", "active (ordered in last 30d)")
    m.put("segments", "active_last_30d_customers_pct", act.customers_pct, "activity_status")
    m.put("segments", "active_last_30d_revenue_pct", act.revenue_pct, "activity_status")
    return m


# ---------------------------------------------------------------- statistics
def two_proportion(x1, n1, x2, n2):
    p1, p2 = x1 / n1, x2 / n2
    pooled = (x1 + x2) / (n1 + n2)
    z = (p1 - p2) / math.sqrt(pooled * (1 - pooled) * (1 / n1 + 1 / n2))
    se = math.sqrt(p1 * (1 - p1) / n1 + p2 * (1 - p2) / n2)
    diff = p1 - p2
    return {"rate_a_pct": round(100 * p1, 2), "rate_b_pct": round(100 * p2, 2),
            "diff_pp": round(100 * diff, 2),
            "ci95_pp": [round(100 * (diff - 1.96 * se), 2), round(100 * (diff + 1.96 * se), 2)],
            "z": round(z, 2), "p_value": fmt_p(2 * stats.norm.sf(abs(z))),
            "n_a": int(n1), "n_b": int(n2), "relative_lift_pct": round(100 * (p1 / p2 - 1), 1)}


def fmt_p(p):
    return "<1e-300" if p == 0 else float(f"{p:.3g}")


def run_stats(m):
    tests = {}
    fov = m.df("repeat_by_first_order_value")
    q1, q4 = row_where(fov, "segment", "Q1 (lowest)"), row_where(fov, "segment", "Q4 (highest)")
    tests["d30_repeat_q4_vs_q1_first_order_value"] = {
        "question": "Do customers with a top-quartile first order repeat within 30 days more than bottom-quartile?",
        "test": "two-proportion z-test", "a": "Q4 (highest)", "b": "Q1 (lowest)",
        "inputs": "sql/05_repeat_purchase.sql#repeat_by_first_order_value",
        **two_proportion(q4.d30_retained, q4.d30_eligible, q1.d30_retained, q1.d30_eligible)}
    table = np.array([[r.d30_retained, r.d30_eligible - r.d30_retained] for r in records(fov)])
    chi2, p, dof, _ = stats.chi2_contingency(table)
    tests["d30_repeat_across_first_order_value_quartiles"] = {
        "question": "Does D30 repeat rate differ across the four first-order-value quartiles?",
        "test": "chi-square test of independence", "chi2": round(chi2, 1), "dof": int(dof),
        "p_value": fmt_p(p), "inputs": "sql/05_repeat_purchase.sql#repeat_by_first_order_value"}

    vt = m.df("funnel_visitor_type_nov_feb").set_index("visitor_type")
    tests["cart_to_purchase_returning_vs_new"] = {
        "question": "Do returning visitors convert cart -> purchase more than new visitors (Nov-Feb)?",
        "test": "two-proportion z-test", "a": "returning", "b": "new",
        "inputs": "sql/03_funnel_analysis.sql#funnel_visitor_type_nov_feb",
        "caveat": "unit is a user-month; a returning user can appear in several months",
        **two_proportion(vt.loc["returning", "view_cart_purchase"], vt.loc["returning", "view_cart"],
                         vt.loc["new", "view_cart_purchase"], vt.loc["new", "view_cart"])}

    mat = m.df("cohort_retention_matrix")
    m1 = mat[(mat.month_offset == 1) & (mat.cohort_month.astype(str).str[:7] != "2019-10")]
    best, worst = first(m1.loc[[m1.retention_pct.idxmax()]]), first(m1.loc[[m1.retention_pct.idxmin()]])
    tests["m1_retention_best_vs_worst_cohort"] = {
        "question": "Is the gap in month-1 retention between the best and worst cohort (Nov-Jan) real?",
        "test": "two-proportion z-test", "a": str(best.cohort_month)[:7], "b": str(worst.cohort_month)[:7],
        "inputs": "sql/04_cohort_retention.sql#cohort_retention_matrix",
        **two_proportion(best.active_customers, best.cohort_size, worst.active_customers, worst.cohort_size)}

    dn = m.df("cohort_dn_retention")
    nov, dec = row_where(dn, "cohort", "2019-11"), row_where(dn, "cohort", "2019-12")
    tests["d30_retention_nov_vs_dec_cohort"] = {
        "question": "Do Dec-2019 first-time customers repeat within 30 days less than Nov-2019 ones?",
        "test": "two-proportion z-test", "a": "2019-11", "b": "2019-12",
        "inputs": "sql/04_cohort_retention.sql#cohort_dn_retention",
        "caveat": "the two 30-day windows fall in different calendar periods (seasonality not separable)",
        **two_proportion(nov.d30_retained, nov.d30_eligible, dec.d30_retained, dec.d30_eligible)}

    orders = pd.read_csv(PROCESSED / "fact_orders.csv", usecols=["order_value", "customer_order_seq"])
    first_o = orders.order_value[orders.customer_order_seq == 1]
    rep = orders.order_value[orders.customer_order_seq > 1]
    u = stats.mannwhitneyu(rep, first_o, alternative="two-sided")
    welch = stats.ttest_ind(rep, first_o, equal_var=False)
    diff = rep.mean() - first_o.mean()
    se = math.sqrt(rep.var() / len(rep) + first_o.var() / len(first_o))
    tests["order_value_repeat_vs_first"] = {
        "question": "Are repeat orders different in value from first orders?",
        "test": "Mann-Whitney U (distribution) + Welch t (mean)",
        "inputs": "mart.fact_orders (data/processed/fact_orders.csv)",
        "mean_repeat": round(rep.mean(), 2), "mean_first": round(first_o.mean(), 2),
        "median_repeat": round(rep.median(), 2), "median_first": round(first_o.median(), 2),
        "mean_diff": round(diff, 2), "mean_diff_ci95": [round(diff - 1.96 * se, 2), round(diff + 1.96 * se, 2)],
        "mannwhitney_p": fmt_p(u.pvalue), "welch_p": fmt_p(welch.pvalue),
        "n_repeat": int(len(rep)), "n_first": int(len(first_o))}
    m.data["stats"] = tests
    return tests


# ---------------------------------------------------------------- charts
SURFACE, INK, INK2, MUTED, GRID, AXIS = "#fcfcfb", "#0b0b0b", "#52514e", "#898781", "#e1e0d9", "#c3c2b7"
BLUE, ORANGE = "#2a78d6", "#eb6834"
SEQ = ["#cde2fb", "#b7d3f6", "#9ec5f4", "#86b6ef", "#6da7ec", "#5598e7", "#3987e5", "#2a78d6",
       "#256abf", "#1c5cab", "#184f95", "#104281", "#0d366b"]
SOURCE = "Source: REES46 cosmetics-shop events (Kaggle), Oct 2019 - Feb 2020, UTC"


def style():
    plt.rcParams.update({
        "figure.facecolor": SURFACE, "axes.facecolor": SURFACE, "savefig.facecolor": SURFACE,
        "font.family": "DejaVu Sans", "font.size": 10, "text.color": INK, "axes.labelcolor": INK2,
        "xtick.color": INK2, "ytick.color": INK2, "axes.edgecolor": AXIS, "axes.linewidth": 1,
        "axes.grid": False, "grid.color": GRID, "grid.linewidth": 1, "grid.linestyle": "-",
        "axes.spines.top": False, "axes.spines.right": False, "axes.spines.left": False,
        "axes.titlesize": 11, "axes.titleweight": "bold", "axes.titlelocation": "left",
        "axes.titlecolor": INK, "axes.axisbelow": True, "legend.frameon": False,
        "xtick.major.size": 0, "ytick.major.size": 0,
    })


def finish(fig, name, title, subtitle):
    h = fig.get_figheight()  # title block positioned in inches so it never collides
    fig.text(0.01, 1 - 0.18 / h, title, ha="left", va="top", fontsize=13, fontweight="bold", color=INK)
    fig.text(0.01, 1 - 0.48 / h, subtitle, ha="left", va="top", fontsize=9.5, color=INK2)
    fig.text(0.01, 0.1 / h, SOURCE, ha="left", va="bottom", fontsize=8, color=MUTED)
    fig.tight_layout(rect=(0, 0.3 / h, 1, 1 - 0.8 / h))
    fig.savefig(CHARTS / name, dpi=160)
    plt.close(fig)


def compact(v, axis=False):
    if v >= 1e6:
        return f"{v / 1e6:.2f}M"
    if v >= 1e3:
        return f"{v / 1e3:.0f}K" if axis else f"{v / 1e3:.1f}K"
    return f"{v:,.0f}"


def pct_axis(axis):
    axis.set_major_locator(MaxNLocator(nbins=5, steps=[1, 2, 5, 10], integer=True))
    axis.set_major_formatter(lambda v, _: f"{v:.0f}%")


def bar_labels(ax, bars, labels, horizontal=False):
    for b, label in zip(bars, labels):
        if horizontal:
            ax.text(b.get_width(), b.get_y() + b.get_height() / 2, f"  {label}", va="center",
                    ha="left", fontsize=8.5, color=INK2)
        else:
            ax.text(b.get_x() + b.get_width() / 2, b.get_height(), label, va="bottom", ha="center",
                    fontsize=8.5, color=INK2)


def funnel_chart(df, unit, name, title, subtitle):
    top_pct = df.columns[3]  # pct_of_viewing_sessions / pct_of_viewers
    fig, ax = plt.subplots(figsize=(9, 3.6))
    y = np.arange(len(df))[::-1]
    bars = ax.barh(y, df[unit], height=0.5, color=BLUE)
    ax.set_yticks(y, df.stage)
    labels = [f"{compact(v)} {unit}" + (f" ({p:.1f}% of stage 1)" if i else "")
              for i, (v, p) in enumerate(zip(df[unit], df[top_pct]))]
    bar_labels(ax, bars, labels, horizontal=True)
    for i in range(1, len(df)):
        ax.text(0, y[i] + 0.5, f"   {df.step_conversion_pct[i]:.1f}% continue  |  "
                              f"{df.step_drop_off_pct[i]:.1f}% drop off", va="center", fontsize=8.5, color=MUTED)
    ax.set_xlim(0, df[unit].max() * 1.45)
    ax.xaxis.set_major_formatter(lambda v, _: compact(v, axis=True))
    ax.grid(axis="x")
    finish(fig, name, title, subtitle)


def charts(m):
    CHARTS.mkdir(parents=True, exist_ok=True)
    style()
    mk = m.df("monthly_kpis").copy()
    mk["label"] = pd.to_datetime(mk.month).dt.strftime("%b %y")

    fig, axes = plt.subplots(1, 3, figsize=(13, 4.2))
    for ax, col, title in [(axes[0], "orders", "Orders"), (axes[1], "revenue", "Revenue (GMV proxy)")]:
        bars = ax.bar(mk.label, mk[col], width=0.55, color=BLUE)
        bar_labels(ax, bars, [compact(v) for v in mk[col]])
        ax.set_title(title)
        ax.grid(axis="y")
        ax.yaxis.set_major_formatter(lambda v, _: compact(v, axis=True))
    ax = axes[2]
    ax.bar(mk.label, mk.new_customers, width=0.55, color=BLUE, label="New (first order this month)")
    ax.bar(mk.label, mk.returning_customers, width=0.55, bottom=mk.new_customers, color=ORANGE,
           label="Returning", edgecolor=SURFACE, linewidth=2)
    for x, total in enumerate(mk.monthly_active_customers):
        ax.text(x, total, compact(total), ha="center", va="bottom", fontsize=8.5, color=INK2)
    ax.set_title("Monthly active customers")
    ax.grid(axis="y")
    ax.yaxis.set_major_formatter(lambda v, _: compact(v, axis=True))
    ax.legend(loc="upper center", bbox_to_anchor=(0.5, -0.08), ncol=2, fontsize=8.5)
    finish(fig, "01_monthly_trend.png", "Monthly orders, revenue and active customers",
           "October has no 'returning' customers by construction: the data starts on 2019-10-01")

    funnel_chart(m.df("funnel_session_stages"), "sessions", "02_session_funnel.png",
                 "Session funnel: view -> cart -> purchase",
                 "Nested within a session: a session counts at a stage only if it also reached every earlier stage")
    funnel_chart(m.df("funnel_user_stages"), "users", "02b_user_funnel.png",
                 "User funnel: view -> cart -> purchase (Oct 2019 - Feb 2020)",
                 "Nested per user over the whole window: journeys that span several sessions are counted once")

    mat = m.df("cohort_retention_matrix").copy()
    mat["cohort"] = mat.cohort_month.astype(str).str[:7]
    piv = mat[mat.month_offset >= 1].pivot(index="cohort", columns="month_offset", values="retention_pct")
    sizes = mat.groupby("cohort").cohort_size.first()
    piv = piv.reindex(sizes.index).dropna(how="all")
    fig, ax = plt.subplots(figsize=(8, 4))
    cmap = LinearSegmentedColormap.from_list("seq", SEQ)
    vmax = np.nanmax(piv.values)
    ax.imshow(piv.values, cmap=cmap, vmin=0, vmax=vmax, aspect="auto")
    for (i, j), v in np.ndenumerate(piv.values):
        if not np.isnan(v):
            ax.text(j, i, f"{v:.1f}%", ha="center", va="center", fontsize=9,
                    color="white" if v > 0.55 * vmax else INK)
    ax.set_xticks(range(piv.shape[1]), [f"Month {c}" for c in piv.columns])
    ax.set_yticks(range(piv.shape[0]), [f"{c}{'*' if c == '2019-10' else ''}  (n={sizes[c]:,})"
                                         for c in piv.index])
    ax.spines["bottom"].set_visible(False)
    finish(fig, "03_cohort_retention_heatmap.png", "Monthly purchase retention by first-order cohort",
           "% of cohort with >= 1 order in month k. *2019-10 is left-censored; 2020-02 has no month 1 yet")

    fov = m.df("repeat_by_first_order_value")
    bs = m.df("repeat_by_first_basket_size")
    fig, axes = plt.subplots(1, 2, figsize=(12, 4))
    for ax, df, title in [(axes[0], fov, "By first-order value quartile"),
                          (axes[1], bs, "By number of items in first order")]:
        bars = ax.bar(df.segment, df.d30_repeat_pct, width=0.55, color=BLUE)
        bar_labels(ax, bars, [f"{v:.1f}%" for v in df.d30_repeat_pct])
        ax.set_title(title)
        ax.grid(axis="y")
        pct_axis(ax.yaxis)
    finish(fig, "04_d30_repeat_by_segment.png", "D30 repeat-purchase rate by first-order segment",
           "Customers whose first order was >= 30 days before window end; % with a 2nd order within 30 days")

    cat = m.df("category_performance").head(15).iloc[::-1]
    fig, ax = plt.subplots(figsize=(9, 5.5))
    names = [str(c) + (f"  ({code})" if isinstance(code, str) else "") for c, code in
             zip(cat.category_id, cat.category_code)]
    bars = ax.barh(names, cat.revenue_share_pct, height=0.55, color=BLUE)
    bar_labels(ax, bars, [f"{v:.1f}%" for v in cat.revenue_share_pct], horizontal=True)
    ax.grid(axis="x")
    pct_axis(ax.xaxis)
    cc = first(m.df("category_concentration"))
    finish(fig, "05_category_revenue.png", "Top 15 categories by share of revenue",
           f"Top 10 of {cc.categories_with_sales} categories = {cc.top10_category_revenue_pct:.1f}% of revenue; "
           "most categories are anonymous IDs in the source")

    rfm = m.df("rfm_segment_summary").iloc[::-1]
    fig, ax = plt.subplots(figsize=(9, 4.5))
    y = np.arange(len(rfm))
    b1 = ax.barh(y + 0.18, rfm.customers_pct, height=0.34, color=BLUE, label="% of customers")
    b2 = ax.barh(y - 0.18, rfm.revenue_pct, height=0.34, color=ORANGE, label="% of revenue")
    bar_labels(ax, b1, [f"{v:.1f}%" for v in rfm.customers_pct], horizontal=True)
    bar_labels(ax, b2, [f"{v:.1f}%" for v in rfm.revenue_pct], horizontal=True)
    ax.set_yticks(y, [s[2:] for s in rfm.rfm_segment])
    ax.grid(axis="x")
    pct_axis(ax.xaxis)
    ax.legend(loc="upper right", fontsize=8.5)
    finish(fig, "06_rfm_segments.png", "RFM segments: share of customers vs share of revenue",
           "Recency as of 2020-03-01; rules in sql/06_customer_segmentation.sql")

    fd = m.df("order_frequency_distribution")
    fig, ax = plt.subplots(figsize=(8, 4))
    x = np.arange(len(fd))
    b1 = ax.bar(x - 0.18, fd.customers_pct, width=0.34, color=BLUE, label="% of customers")
    b2 = ax.bar(x + 0.18, fd.revenue_pct, width=0.34, color=ORANGE, label="% of revenue")
    bar_labels(ax, b1, [f"{v:.1f}%" for v in fd.customers_pct])
    bar_labels(ax, b2, [f"{v:.1f}%" for v in fd.revenue_pct])
    ax.set_xticks(x, [f"{b} order{'s' if b != '1' else ''}" for b in fd.orders_bucket.astype(str)])
    ax.grid(axis="y")
    pct_axis(ax.yaxis)
    ax.legend(loc="upper right", fontsize=8.5)
    finish(fig, "07_orders_per_customer.png", "Orders per customer in the 5-month window",
           "Share of customers vs share of revenue")

    pb = m.df("funnel_by_price_band")
    fig, axes = plt.subplots(1, 2, figsize=(12, 4))
    for ax, col, title in [(axes[0], "view_to_cart_pct", "Viewed -> carted"),
                           (axes[1], "cart_to_purchase_pct", "Carted -> purchased")]:
        bars = ax.bar([s[3:] for s in pb.price_band], pb[col], width=0.55, color=BLUE)
        bar_labels(ax, bars, [f"{v:.1f}%" for v in pb[col]])
        ax.set_title(title)
        ax.grid(axis="y")
        pct_axis(ax.yaxis)
        ax.set_xlabel("Product price band (latest price, source currency)")
    finish(fig, "08_funnel_by_price_band.png", "Conversion by product price band",
           "Unit: (user, product) pairs within the window")
    print(f"  charts -> {CHARTS.relative_to(ROOT)}/")


def summary(m):
    print("\n=== headline ===")
    for section in ["core", "funnel", "retention", "repeat", "segments"]:
        for k, e in m.data[section].items():
            print(f"  {section}.{k} = {e['value']}")
    for k, t in m.data["stats"].items():
        print(f"  stats.{k}: " + json.dumps({a: b for a, b in t.items() if a not in ("question", "inputs")}))


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--from-tables", action="store_true")
    args = parser.parse_args()
    results = load_tables() if args.from_tables else run_sql()
    metrics = build_metrics(results)
    run_stats(metrics)
    (OUTPUTS / "metrics.json").write_text(json.dumps(metrics.data, indent=2))
    print("  wrote outputs/metrics.json")
    charts(metrics)
    summary(metrics)
