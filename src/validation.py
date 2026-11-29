"""Independent validation of outputs/metrics.json.

1. Recomputes the headline metrics straight from the raw CSVs with pyarrow/pandas
   (no SQL, no PostgreSQL) using the same documented cleaning rules, and compares.
2. Checks the documents: every `**Value:**`/`**Key:**` pair in outputs/resume_metrics.md
   matches metrics.json, and every resume bullet is <= 119 characters.

    python src/validation.py   ->  outputs/validation_report.md (exit 1 on any failure)
"""
import json
import re
import sys
from pathlib import Path

import numpy as np
import pandas as pd
import pyarrow as pa
import pyarrow.csv as pacsv

ROOT = Path(__file__).resolve().parents[1]
RAW_DIR = ROOT / "data" / "raw"
OUTPUTS = ROOT / "outputs"
RAW_FILES = ["2019-Oct.csv", "2019-Nov.csv", "2019-Dec.csv", "2020-Jan.csv", "2020-Feb.csv"]
COLS = ["event_time", "event_type", "product_id", "category_id", "category_code",
        "brand", "price", "user_id", "user_session"]
WINDOW_START, WINDOW_END = pd.Timestamp("2019-10-01"), pd.Timestamp("2020-03-01")
ORDER_GAP = pd.Timedelta(minutes=30)
PRODUCT_BITS = 2 ** 23   # product_id < 8.4M, so (user, product) packs into one int64 key


def load_month(path, offset):
    """Read one file as text, drop exact duplicates (keep first) and invalid rows."""
    opts = pacsv.ConvertOptions(column_types={c: pa.string() for c in COLS}, strings_can_be_null=True)
    tbl = pacsv.read_csv(path, convert_options=opts)
    raw_rows = tbl.num_rows
    tbl = tbl.append_column("idx", pa.array(np.arange(offset, offset + raw_rows)))
    first = tbl.group_by(COLS, use_threads=False).aggregate([("idx", "min")])["idx_min"].to_numpy()
    tbl = tbl.take(pa.array(np.sort(first) - offset))
    df = pd.DataFrame({
        "ts": pd.to_datetime(tbl["event_time"].to_pandas(), format="%Y-%m-%d %H:%M:%S UTC"),
        "type": tbl["event_type"].to_pandas(),
        "product": tbl["product_id"].to_pandas().astype("int64"),
        "category": tbl["category_id"].to_pandas().astype("int64"),
        "cents": (tbl["price"].to_pandas().astype(float) * 100).round().astype("int64"),
        "user": tbl["user_id"].to_pandas().astype("int64"),
        "session": tbl["user_session"].to_pandas(),
        "idx": tbl["idx"].to_numpy(),
    })
    del tbl
    valid = (df.cents >= 0) & (df.ts >= WINDOW_START) & (df.ts < WINDOW_END) \
        & df.type.isin(["view", "cart", "remove_from_cart", "purchase"]) & (df["user"] > 0) & (df["product"] > 0)
    df = df[valid]
    assert df["product"].max() < PRODUCT_BITS
    # compact keys (memory): 64-bit hash of the session string, packed (user, product) pair
    df = df.assign(type=df.type.astype("category"),
                   skey=pd.util.hash_array(df.session.fillna("").to_numpy(dtype=object)),
                   pkey=df["user"] * PRODUCT_BITS + df["product"])
    return df, raw_rows


def flags(df, keys):
    g = df.assign(v=df.type.eq("view"), c=df.type.eq("cart"), p=df.type.eq("purchase"))
    return g.groupby(keys, dropna=False)[["v", "c", "p"]].any()


def nested(f):
    s1 = int(f.v.sum())
    s2 = int((f.v & f.c).sum())
    s3 = int((f.v & f.c & f.p).sum())
    return s1, s2, s3


def recompute():
    offset, raw_total = 0, 0
    users, sessions, user_months, pairs, purchases, latest = [], [], [], [], [], []
    for name in RAW_FILES:
        df, raw_rows = load_month(RAW_DIR / name, offset)
        offset += raw_rows
        raw_total += raw_rows
        month = df.ts.dt.to_period("M").iloc[0]
        users.append(df.groupby("user").ts.min().rename("first_seen"))
        sessions.append(flags(df[df.session.notna()], ["user", "skey"]))
        um = flags(df, ["user"])
        um["month"] = month
        user_months.append(um)
        pr = flags(df, ["pkey"])
        pr["cart_cents"] = df[df.type.eq("cart")].groupby("pkey").cents.max()
        pairs.append(pr)
        purchases.append(df[df.type.eq("purchase")][["user", "session", "ts", "idx", "category", "cents"]])
        latest.append(df.sort_values(["ts", "idx"]).groupby("product").tail(1)[["product", "ts", "idx", "cents"]])
        print(f"  read {name}: {raw_rows:,} raw rows, {len(df):,} valid")
        del df

    out = {"raw_rows": raw_total}
    first_seen = pd.concat(users).groupby(level=0).min()
    out["total_users"] = len(first_seen)

    sess = pd.concat(sessions).groupby(level=[0, 1]).any()
    out["session_funnel"] = nested(sess)
    out["total_sessions"] = len(sess)
    out["sessions"] = len(sess)
    out["sessions_with_purchase"] = int(sess.p.sum())
    out["outside_nested_pct"] = 100 * (sess.p & ~(sess.v & sess.c)).sum() / sess.p.sum()
    um = pd.concat(user_months)
    ufl = um[["v", "c", "p"]].groupby(level=0).any()
    out["user_funnel"] = nested(ufl)

    # new vs returning visitor-months, Nov-Feb pooled
    um = um.join(first_seen.dt.to_period("M").rename("first_month"))
    late = um[um.month >= pd.Period("2019-11", "M")]
    for label, part in [("new", late[late.first_month == late.month]),
                        ("returning", late[late.first_month < late.month])]:
        _, s2, s3 = nested(part)
        out[f"{label}_cart_to_purchase_pct"] = 100 * s3 / s2

    pr = pd.concat(pairs)
    pr = pr.groupby(level=0).agg({"v": "any", "c": "any", "p": "any", "cart_cents": "max"})
    carted = pr[pr.c]
    last_price = (pd.concat(latest).sort_values(["ts", "idx"]).groupby("product").tail(1)
                  .set_index("product").cents / 100)
    band = pd.cut(last_price, [-np.inf, 2, 5, 10, 25, np.inf], right=False,
                  labels=["lt2", "2_5", "5_10", "10_25", "25plus"])
    pr_band = pr.assign(product=pr.index.to_numpy() % PRODUCT_BITS).join(band.rename("band"), on="product")
    for b, part in pr_band.groupby("band", observed=True):
        s1, s2, s3 = nested(part)
        out[f"view_to_cart_pct_price_{b}"] = 100 * s2 / s1
        out[f"cart_to_purchase_pct_price_{b}"] = 100 * s3 / s2
    out["cart_abandonment_pct"] = 100 * (~carted.p).sum() / len(carted)
    out["abandoned_cart_value"] = carted.loc[~carted.p, "cart_cents"].sum() / 100

    # orders: split a user's session when consecutive purchases are > 30 minutes apart
    p = pd.concat(purchases).sort_values(["user", "session", "ts", "idx"])
    gap = p.groupby(["user", "session"], dropna=False).ts.diff()
    p["new_order"] = gap.isna() | (gap > ORDER_GAP)
    p["order_in_session"] = p.groupby(["user", "session"], dropna=False).new_order.cumsum()
    orders = (p.groupby(["user", "session", "order_in_session"], dropna=False)
                .agg(order_ts=("ts", "min"), cents=("cents", "sum"), items=("idx", "size")).reset_index()
                .sort_values(["user", "order_ts", "session", "order_in_session"]))
    orders["seq"] = orders.groupby("user").cumcount() + 1
    orders["month"] = orders.order_ts.dt.to_period("M")

    out["total_orders"] = len(orders)
    out["total_revenue"] = orders.cents.sum() / 100
    out["aov"] = out["total_revenue"] / out["total_orders"]
    out["median_order_value"] = orders.cents.median() / 100
    out["monthly_orders"] = orders.groupby("month").size().rename(str).to_dict()
    out["monthly_revenue"] = (orders.groupby("month").cents.sum() / 100).rename(str).to_dict()

    cust = orders.groupby("user").agg(n_orders=("seq", "size"), revenue=("cents", "sum"),
                                      first_ts=("order_ts", "min"))
    cust["second_ts"] = orders[orders.seq == 2].set_index("user").order_ts
    cust["first_value"] = orders[orders.seq == 1].set_index("user").cents / 100
    cust["first_items"] = orders[orders.seq == 1].set_index("user")["items"]
    cust["last_ts"] = orders.groupby("user").order_ts.max()
    cust["cohort"] = cust.first_ts.dt.to_period("M")
    n = len(cust)
    out["total_customers"] = n
    out["repeat_rate_pct"] = 100 * (cust.n_orders >= 2).sum() / n
    out["customers_2plus"] = int((cust.n_orders >= 2).sum())
    out["customers_3plus"] = int((cust.n_orders >= 3).sum())
    out["revenue_share_repeat_customers_pct"] = 100 * cust.revenue[cust.n_orders >= 2].sum() / cust.revenue.sum()
    out["revenue_share_repeat_orders_pct"] = 100 * orders.cents[orders.seq >= 2].sum() / orders.cents.sum()
    out["median_days_to_second_order"] = ((cust.second_ts - cust.first_ts).dt.total_seconds() / 86400).median()

    for days in (7, 30):
        eligible = cust[cust.first_ts + pd.Timedelta(days=days) <= WINDOW_END]
        retained = eligible.second_ts <= eligible.first_ts + pd.Timedelta(days=days)
        out[f"d{days}_eligible"] = len(eligible)
        out[f"d{days}_retention_pct"] = 100 * retained.sum() / len(eligible)
        by_cohort = retained.groupby(eligible.cohort).mean() * 100
        out[f"d{days}_by_cohort"] = by_cohort.rename(str).to_dict()

    act = orders[["user", "month"]].drop_duplicates().join(cust.cohort, on="user")
    act["offset"] = (act.month - act.cohort).apply(lambda x: x.n)
    sizes = cust.groupby("cohort").size()
    out["cohort_sizes"] = sizes.rename(str).to_dict()
    m1 = act[act.offset == 1].groupby("cohort").size() / sizes * 100
    out["m1_retention_by_cohort"] = m1.dropna().rename(str).to_dict()

    q1, q3 = cust.first_value.quantile([0.25, 0.75])
    d30 = cust[cust.first_ts + pd.Timedelta(days=30) <= WINDOW_END]
    hit = d30.second_ts <= d30.first_ts + pd.Timedelta(days=30)
    out["d30_repeat_q1_pct"] = 100 * hit[d30.first_value <= q1].mean()
    out["d30_repeat_q4_pct"] = 100 * hit[d30.first_value > q3].mean()

    elig = cust[cust.first_ts + pd.Timedelta(days=30) <= WINDOW_END].copy()
    elig["hit"] = elig.second_ts <= elig.first_ts + pd.Timedelta(days=30)
    buckets = pd.cut(elig.first_items, [0, 1, 3, 6, 10, np.inf], labels=["1_item", "2-3_items", "4-6_items",
                                                                          "7-10_items", "11plus_items"])
    for b, part in elig.groupby(buckets, observed=True):
        out[f"d30_repeat_pct_basket_{b}"] = 100 * part.hit.mean()
    mv, mi = elig.first_value.median(), elig.first_items.median()
    for v_label, v_mask in [("high_value", elig.first_value > mv), ("low_value", elig.first_value <= mv)]:
        for i_label, i_mask in [("many_items", elig.first_items > mi), ("few_items", elig.first_items <= mi)]:
            out[f"d30_repeat_pct_{v_label}_{i_label}"] = 100 * elig.hit[v_mask & i_mask].mean()
    late = elig.join(first_seen, how="left")
    late = late[late.first_seen >= pd.Timestamp("2019-11-01")]
    to_first = late.first_ts - late.first_seen
    for k, mask in [("1", to_first <= pd.Timedelta(hours=1)),
                    ("2", (to_first > pd.Timedelta(hours=1)) & (to_first <= pd.Timedelta(days=7))),
                    ("3", to_first > pd.Timedelta(days=7))]:
        out[f"d30_repeat_pct_timing_{k}"] = 100 * late.hit[mask].mean()

    orders = orders.join(cust.cohort, on="user")
    for mon, g in orders.groupby("month"):
        out.setdefault("revenue_from_returning_pct", {})[str(mon)] = \
            100 * g.cents[g.cohort < mon].sum() / g.cents.sum()

    recency = (WINDOW_END - cust.last_ts).dt.total_seconds() / 86400
    f = cust.n_orders
    seg = np.select([(f >= 3) & (recency <= 30), (f >= 2) & (recency <= 60), f >= 2, recency <= 30, recency <= 90],
                    ["champions", "active_repeaters", "at_risk_repeaters", "recent_one_timers",
                     "lapsing_one_timers"], "dormant_one_timers")
    by_seg = cust.groupby(seg).agg(customers=("n_orders", "size"), revenue=("revenue", "sum"))
    for name, r in by_seg.iterrows():
        out[f"{name}_customers"] = int(r.customers)
        out[f"{name}_customers_pct"] = 100 * r.customers / n
        out[f"{name}_revenue_pct"] = 100 * r.revenue / by_seg.revenue.sum()

    p = p.merge(orders[["user", "session", "order_in_session"]].assign(order=np.arange(len(orders))),
                on=["user", "session", "order_in_session"], how="left")
    cat = p.groupby("category").agg(rev=("cents", "sum"), items=("idx", "size"), orders=("order", "nunique"))
    second = cat.sort_values("rev", ascending=False).iloc[1]
    out["cat_rank2_revenue_share_pct"] = 100 * second.rev / cat.rev.sum()
    out["cat_rank2_pct_of_orders_containing"] = 100 * second.orders / len(orders)
    out["cat_rank2_avg_item_price"] = second.rev / second["items"] / 100

    items = p.groupby("category").cents.sum().sort_values(ascending=False)
    out["top_category_revenue_share_pct"] = 100 * items.iloc[0] / items.sum()
    out["top10_category_revenue_pct"] = 100 * items.iloc[:10].sum() / items.sum()
    rev = cust.revenue.sort_values(ascending=False).to_numpy()
    out["top_10pct_customers_revenue_pct"] = 100 * rev[: int(np.ceil(0.10 * n))].sum() / rev.sum()
    return out


def get(metrics, path):
    node = metrics
    for part in path.split("."):
        node = node[part]
    return node["value"] if isinstance(node, dict) and "value" in node else node


def comparisons(metrics, ind):
    t = metrics["tables"]
    sf, uf = ind["session_funnel"], ind["user_funnel"]
    rows = [
        ("core.total_users", ind["total_users"], 0),
        ("core.total_sessions", ind["total_sessions"], 0),
        ("core.total_customers", ind["total_customers"], 0),
        ("core.total_orders", ind["total_orders"], 0),
        ("core.total_revenue", ind["total_revenue"], 0.005),
        ("core.aov", ind["aov"], 0.006),
        ("core.median_order_value", ind["median_order_value"], 0.006),
        ("core.repeat_customer_rate_pct", ind["repeat_rate_pct"], 0.006),
        ("core.top_category_revenue_share_pct", ind["top_category_revenue_share_pct"], 0.0006),
        ("core.top10_category_revenue_pct", ind["top10_category_revenue_pct"], 0.006),
        ("core.top_10pct_customers_revenue_pct", ind["top_10pct_customers_revenue_pct"], 0.006),
        ("funnel.session_viewed", sf[0], 0),
        ("funnel.session_carted", sf[1], 0),
        ("funnel.session_purchased", sf[2], 0),
        ("funnel.session_view_to_cart_pct", 100 * sf[1] / sf[0], 0.006),
        ("funnel.session_cart_to_purchase_pct", 100 * sf[2] / sf[1], 0.006),
        ("funnel.sessions", ind["sessions"], 0),
        ("funnel.session_conversion_rate_pct", 100 * ind["sessions_with_purchase"] / ind["sessions"], 0.0006),
        ("funnel.user_viewed", uf[0], 0),
        ("funnel.user_carted", uf[1], 0),
        ("funnel.user_purchased", uf[2], 0),
        ("funnel.user_view_to_cart_pct", 100 * uf[1] / uf[0], 0.006),
        ("funnel.user_cart_to_purchase_pct", 100 * uf[2] / uf[1], 0.006),
        ("funnel.new_cart_to_purchase_pct", ind["new_cart_to_purchase_pct"], 0.006),
        ("funnel.returning_cart_to_purchase_pct", ind["returning_cart_to_purchase_pct"], 0.006),
        ("funnel.cart_abandonment_pct", ind["cart_abandonment_pct"], 0.006),
        ("funnel.abandoned_cart_value", ind["abandoned_cart_value"], 0.005),
        ("retention.d7_eligible", ind["d7_eligible"], 0),
        ("retention.d7_retention_pct", ind["d7_retention_pct"], 0.006),
        ("retention.d30_eligible", ind["d30_eligible"], 0),
        ("retention.d30_retention_pct", ind["d30_retention_pct"], 0.006),
        ("repeat.customers_2plus", ind["customers_2plus"], 0),
        ("repeat.customers_3plus", ind["customers_3plus"], 0),
        ("repeat.revenue_share_repeat_customers_pct", ind["revenue_share_repeat_customers_pct"], 0.006),
        ("repeat.revenue_share_repeat_orders_pct", ind["revenue_share_repeat_orders_pct"], 0.006),
        ("repeat.median_days_to_second_order", ind["median_days_to_second_order"], 0.006),
        ("repeat.d30_repeat_q1_pct", ind["d30_repeat_q1_pct"], 0.006),
        ("repeat.d30_repeat_q4_pct", ind["d30_repeat_q4_pct"], 0.006),
        ("meta.raw_rows", ind["raw_rows"], 0),
        ("funnel.purchase_sessions_outside_nested_funnel_pct", ind["outside_nested_pct"], 0.006),
        ("stats.d30_retention_nov_vs_dec_cohort.diff_pp",
         ind["d30_by_cohort"]["2019-11"] - ind["d30_by_cohort"]["2019-12"], 0.006),
        ("funnel.user_largest_dropoff_pct", 100 - 100 * uf[1] / uf[0], 0.006),
        ("funnel.session_largest_dropoff_pct", 100 - 100 * sf[2] / sf[1], 0.006),
        ("core.cat_rank2_revenue_share_pct", ind["cat_rank2_revenue_share_pct"], 0.0006),
        ("core.cat_rank2_pct_of_orders_containing", ind["cat_rank2_pct_of_orders_containing"], 0.0006),
        ("core.cat_rank2_avg_item_price", ind["cat_rank2_avg_item_price"], 0.006),
    ]
    for b in ["lt2", "2_5", "5_10", "10_25", "25plus"]:
        rows.append((f"funnel.view_to_cart_pct_price_{b}", ind[f"view_to_cart_pct_price_{b}"], 0.006))
        rows.append((f"funnel.cart_to_purchase_pct_price_{b}", ind[f"cart_to_purchase_pct_price_{b}"], 0.006))
    for b in ["1_item", "2-3_items", "4-6_items", "7-10_items", "11plus_items"]:
        rows.append((f"repeat.d30_repeat_pct_basket_{b}", ind[f"d30_repeat_pct_basket_{b}"], 0.006))
    for k in ["high_value_many_items", "high_value_few_items", "low_value_many_items", "low_value_few_items"]:
        rows.append((f"repeat.d30_repeat_pct_{k}", ind[f"d30_repeat_pct_{k}"], 0.006))
    for k in ["1", "2", "3"]:
        rows.append((f"repeat.d30_repeat_pct_timing_{k}", ind[f"d30_repeat_pct_timing_{k}"], 0.006))
    for seg in ["champions", "active_repeaters", "at_risk_repeaters", "recent_one_timers",
                "lapsing_one_timers", "dormant_one_timers"]:
        rows.append((f"segments.{seg}_customers", ind[f"{seg}_customers"], 0))
        rows.append((f"segments.{seg}_customers_pct", ind[f"{seg}_customers_pct"], 0.006))
        rows.append((f"segments.{seg}_revenue_pct", ind[f"{seg}_revenue_pct"], 0.006))
    for mon, val in ind["revenue_from_returning_pct"].items():
        rows.append((f"core.revenue_from_returning_pct_{mon}", val, 0.006))
    for r in t["monthly_kpis"]:
        m = r["month"][:7]
        rows.append((f"tables.monthly_kpis[{m}].orders", ind["monthly_orders"][m], 0, r["orders"]))
        rows.append((f"tables.monthly_kpis[{m}].revenue", ind["monthly_revenue"][m], 0.005, r["revenue"]))
    for r in t["cohort_dn_retention"]:
        c = r["cohort"]
        if c in ind["d30_by_cohort"] and r["d30_retention_pct"] is not None:
            rows.append((f"tables.cohort_dn_retention[{c}].d30_retention_pct", ind["d30_by_cohort"][c], 0.006,
                         r["d30_retention_pct"]))
    for r in t["cohort_summary"]:
        c = r["cohort_month"][:7]
        rows.append((f"tables.cohort_summary[{c}].cohort_size", ind["cohort_sizes"][c], 0, r["cohort_size"]))
    for r in t["cohort_retention_matrix"]:
        c = r["cohort_month"][:7]
        if r["month_offset"] == 1:
            rows.append((f"tables.cohort_retention_matrix[{c}].m1_pct", ind["m1_retention_by_cohort"][c], 0.006,
                         r["retention_pct"]))
    results = []
    for row in rows:
        key, independent, tol = row[:3]
        reported = row[3] if len(row) == 4 else get(metrics, key)
        ok = abs(float(reported) - float(independent)) <= tol
        results.append((key, reported, independent, ok))
    return results


SHOWN = re.compile(r"^(-?[\d,]*\.?\d+)(M|K|%|pp|x| days)?$")


def matches(shown, actual):
    """Does a displayed number (e.g. '20.7M', '77.6%', '4.3pp') equal `actual` at its precision?"""
    m = SHOWN.match(shown)
    if m is None or not isinstance(actual, (int, float)):
        return False
    digits = m.group(1).replace(",", "")
    scale = {"M": 1e6, "K": 1e3}.get(m.group(2), 1)
    decimals = len(digits.split(".")[1]) if "." in digits else 0
    return abs(float(digits) * scale - float(actual)) <= 0.5 * 10 ** -decimals * scale + 1e-9


def check_documents(metrics):
    """Every Value/Key pair in resume_metrics.md, and every bullet's length and cited numbers."""
    issues, checked = [], 0
    rm = OUTPUTS / "resume_metrics.md"
    if not rm.exists():
        return ["outputs/resume_metrics.md not found"], 0, []
    text = rm.read_text()
    for value, key in re.findall(r"\*\*Value:\*\*\s*([^\n]+?)\s*\n- \*\*Key:\*\*\s*`([^`]+)`", text):
        checked += 1
        shown = re.match(r"-?[\d,]*\.?\d+(M|K|%|pp)?", value.strip())
        try:
            actual = get(metrics, key)
        except KeyError:
            issues.append(f"resume_metrics.md: unknown key `{key}`")
            continue
        if shown is None or not matches(shown.group(), actual):
            issues.append(f"resume_metrics.md: `{key}` shows '{value}' but metrics.json has {actual}")
    bullets = re.findall(r"^Bullet (\d+): (.+)\nCharacters: (\d+)\nMetric source: (.+)$", text, re.M)
    for num, bullet, chars, source in bullets:
        if len(bullet) > 119:
            issues.append(f"bullet {num} too long ({len(bullet)} chars)")
        if int(chars) != len(bullet):
            issues.append(f"bullet {num}: states {chars} characters, actual {len(bullet)}")
        pairs = re.findall(r"`([^`]+)`\s*=\s*([^;\s]+)", source)
        if not pairs:
            issues.append(f"bullet {num}: no metric sources listed")
        for key, shown in pairs:
            checked += 1
            if shown not in bullet:
                issues.append(f"bullet {num}: cited value '{shown}' does not appear in the bullet")
            if not matches(shown, get(metrics, key)):
                issues.append(f"bullet {num}: '{shown}' does not match `{key}` = {get(metrics, key)}")
    return issues, checked, [b[1] for b in bullets]


AUDITED_DOCS = ["README.md", "data/README.md", "dashboards/dashboard_spec.md", "outputs/resume_metrics.md",
                "outputs/recommendations.md", "outputs/interview_questions.md"]
TOKEN = re.compile(r"(?<![\w.\-/#`:])\d[\d,.]*[\w/:]*")       # greedy: 20.7M, 4.94pp, 23:59:54, 2nd
NUMERIC = re.compile(r"(\d[\d,]*(?:\.\d+)?)(K|M|pp)?")            # what a reportable number looks like
# Not results (each is a definition, limit or labelled assumption): bullet character limit, years\n# (incl. the 2026 download date), Python version 3.11,
# DB ports, alpha = 0.05, the "top 0.1%" outlier cut, 80% power, a 72h send-delay option, and the
# two sample sizes in interview Q18 that are explicitly labelled as design assumptions.
# Integers 0-31 are also skipped: they are day/threshold/label values (D7, 30 days, 11+ items...).
ALLOWED = {119.0, 2019.0, 2020.0, 2026.0, 3.11, 5440.0, 5432.0, 0.05, 0.1, 80.0, 72.0, 19779.0, 5079.0}


def known_numbers():
    values = []

    def walk(x):
        if isinstance(x, dict):
            for v in x.values():
                walk(v)
        elif isinstance(x, list):
            for v in x:
                walk(v)
        elif isinstance(x, bool):
            return
        elif isinstance(x, (int, float)):
            values.append(float(x))
        elif isinstance(x, str):
            try:
                values.append(float(x))
            except ValueError:
                pass

    for name in ["metrics.json", "data_quality.json"]:
        walk(json.loads((OUTPUTS / name).read_text()))
    return np.array(sorted(set(values)))


def audit_numbers():
    """Every number in the documents must trace to metrics.json / data_quality.json."""
    known = known_numbers()
    unmatched = []
    for doc in AUDITED_DOCS:
        path = ROOT / doc
        if not path.exists():
            continue
        for line_no, line in enumerate(path.read_text().splitlines(), 1):
            if re.search(r"[0-9a-f]{64}", line) or line.startswith("Characters:"):
                continue                         # hashes; bullet lengths are checked separately
            line = re.sub(r"`[^`]*`", "", line)  # code spans: identifiers, keys, types, paths
            line = re.sub(r"^\|\s*\d+\.\d+\s*\|", "|", line)  # dashboard visual numbers (1.1, 2.6...)
            for t in TOKEN.finditer(line):
                token = t.group().rstrip(".,")
                m = NUMERIC.fullmatch(token)
                if m is None:          # identifiers/labels/times: 2nd, 1h, 7d, 23:59:54, 3e-6
                    continue
                digits, suffix = m.group(1).replace(",", ""), m.group(2)
                value = float(digits)
                if value in ALLOWED or (value.is_integer() and 0 <= value <= 31 and not suffix):
                    continue
                scale = {"M": 1e6, "K": 1e3}.get(suffix, 1)
                decimals = len(digits.split(".")[1]) if "." in digits else 0
                tol = 0.5 * 10 ** -decimals * scale + 1e-9
                target = value * scale
                if not np.any(np.abs(np.abs(known) - target) <= tol):
                    unmatched.append(f"{doc}:{line_no}: '{token}' in: {line.strip()[:110]}")
    return unmatched


def main():
    metrics = json.loads((OUTPUTS / "metrics.json").read_text())
    print("[recompute from raw CSVs]")
    ind = recompute()
    results = comparisons(metrics, ind)
    doc_issues, n_doc, bullets = check_documents(metrics)
    failed = [r for r in results if not r[3]]
    orphans = audit_numbers()

    lines = ["# Validation report", "",
             "Independent recomputation from the raw CSVs (pyarrow/pandas, no SQL) vs `outputs/metrics.json`",
             "(produced by the SQL in `sql/`). Same cleaning rules: exact duplicates and negative prices",
             "removed; orders = a user's purchase events in one session, split at gaps > 30 minutes.", "",
             f"Raw rows read: {ind['raw_rows']:,}", "",
             f"**Metric checks: {len(results) - len(failed)}/{len(results)} passed**", "",
             "| Metric | SQL (metrics.json) | Independent (pandas) | Match |", "|---|---|---|---|"]
    for key, reported, independent, ok in results:
        lines.append(f"| `{key}` | {reported} | {round(float(independent), 4)} | {'PASS' if ok else 'FAIL'} |")
    lines += ["", f"**Document checks:** {n_doc} resume values/bullet numbers compared, "
                  f"{len(bullets)} bullets length-checked, {len(doc_issues)} issue(s)", ""]
    lines += [f"- {i}" for i in doc_issues] or ["- none"]
    lines += ["", "| Bullet | Characters |", "|---|---|"] + [f"| {b} | {len(b)} |" for b in bullets]
    lines += ["", f"**Number audit:** every numeric token in {len(AUDITED_DOCS)} documents traced to "
                  f"metrics.json / data_quality.json; {len(orphans)} untraced", ""]
    lines += [f"- {o}" for o in orphans] or ["- none"]
    (OUTPUTS / "validation_report.md").write_text("\n".join(lines) + "\n")
    print("\n".join(lines))
    sys.exit(1 if failed or doc_issues or orphans else 0)


if __name__ == "__main__":
    main()
