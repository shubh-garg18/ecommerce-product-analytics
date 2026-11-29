# E-commerce Product Analytics: Funnel, Retention and Customer Value

End-to-end product analytics on a **real 20.7M-event clickstream** from an online cosmetics
store (Oct 2019 – Feb 2020): data modelling in PostgreSQL, a behavioural funnel, cohort
retention, repeat-purchase and RFM analysis, statistical tests, a Power BI spec, and
recommendations. Every number in this repo is produced by a named SQL query and
**independently recomputed from the raw files** in pandas (`outputs/validation_report.md`).

## Business problem

> An e-commerce company is acquiring customers and generating orders, but management wants
> to understand where customers drop out of the purchase journey, how retention varies
> across cohorts, which segments generate repeat purchases, and where product/business
> teams should focus to improve customer value.

## Key findings

| # | Finding | Evidence |
|---|---|---|
| 1 | **The biggest leak is add-to-cart, and it is price-shaped.** 77.59% of product viewers never add to cart. View → cart falls from 30.88% (items under 2) to 7.92% (25+), while cart → purchase holds at 25.84–33.29% in every price band. | `funnel.user_largest_dropoff_pct`, `sql/03#funnel_by_price_band` |
| 2 | **Journeys span sessions.** Per session, cart → purchase looks worst (86.49% drop), but 31.55% of purchase sessions buy items carted earlier. A session-only funnel overstates abandonment. | `sql/03#funnel_session_summary` |
| 3 | **Retention is the growth lever.** D30 repeat-purchase is 14.29% (D7 5.6%). Repeat buyers are 21.81% of customers but **49.89% of GMV**, and their repeat orders are larger (AOV 43.51 vs 38.83). | `sql/04#cohort_dn_retention`, `sql/05#repeat_summary` |
| 4 | **Peak-season customers retain worse.** The Dec-2019 cohort's D30 is 10.34% vs 14.68% for Nov-2019 (−4.34pp, 95% CI 3.74–4.94). | `stats.d30_retention_nov_vs_dec_cohort` |
| 5 | **Bigger first baskets predict return.** D30 rises from 8.59% (1-item first order) to 19.52% (11+ items), and breadth still matters at similar order value. | `sql/05#repeat_by_first_basket_size`, `#repeat_by_value_and_basket` |
| 6 | **Value is concentrated.** The top 10% of customers bring 43.0% of GMV. Champions (4.62% of customers) bring 18.62%, and 8,458 at-risk repeat buyers hold 13.56%. | `sql/02#customer_revenue_concentration`, `sql/06#rfm_segment_summary` |
| 7 | **New visitors convert far worse.** View → purchase is 4.71% for new visitors vs 16.28% for returning ones (Nov–Feb), and the new-visitor rate fell every month. | `sql/03#funnel_visitor_type_nov_feb` |

Recommendations with actions, KPIs and guardrails: **[`outputs/recommendations.md`](outputs/recommendations.md)**.

## Dataset

**[eCommerce Events History in Cosmetics Shop](https://www.kaggle.com/datasets/mkechinov/ecommerce-events-history-in-cosmetics-shop)**
(REES46 / Open CDP, Kaggle). Five monthly CSVs, **20,692,840 events**, 1,639,358 users,
54,571 products. Event types are `view`, `cart`, `remove_from_cart` and `purchase`, with UTC
timestamps and permanent user IDs.

I chose it because it is one of the few public e-commerce datasets with **real funnel
events**, so no funnel stage is invented. What it lacks, and how that's handled, is in
**[`data/README.md`](data/README.md)**: no order ID, quantity, order status, geography,
device or channel; categories are mostly anonymous IDs; and the currency is not stated.

## Approach

```mermaid
flowchart LR
    A[5 raw CSVs<br/>20.7M rows] -->|COPY as TEXT| B[raw.events]
    B -->|type-check + dq_* flags<br/>nothing deleted| C[stg.events]
    C -->|is_valid rows| D[mart star schema]
    D --> E[sql/02-06<br/>named queries]
    E --> F[outputs/tables/*.csv<br/>metrics.json]
    F --> G[charts, stats tests,<br/>recommendations]
    A -->|pandas, no SQL| H[src/validation.py]
    F --> H
    H --> I[validation_report.md]
```

1. **Load** each file into `raw.events` with every column as TEXT, so no row is rejected.
2. **Clean** into `stg.events` with explicit flags. 1,109,098 exact duplicates and 131
   negative prices are excluded; zero prices and missing sessions are kept but flagged. Zero
   timestamps, IDs or event types failed type checks (verified with `pg_input_is_valid`).
3. **Model** a star schema. The source has no order ID, so an **order** is a user's purchase
   events in one session, split when consecutive purchases are more than 30 minutes apart
   (sensitivity: 155,617–159,382 orders across definitions).
4. **Analyse** in SQL: core KPIs, funnel, cohorts, repeat purchase, RFM.
5. **Test** differences with two-proportion z-tests, chi-square, Mann-Whitney and Welch, and
   report effect sizes with 95% CIs.
6. **Validate**: an independent pandas recomputation from the raw CSVs, document checks, and
   a trace of every number in the docs back to `metrics.json` or `data_quality.json`.

## Data model (PostgreSQL, schema `mart`)

```mermaid
erDiagram
    dim_customer ||--o{ fact_orders : places
    dim_customer ||--o{ fact_events : generates
    fact_orders ||--|{ fact_order_items : contains
    dim_product ||--o{ fact_order_items : "sold as"
    dim_product ||--o{ fact_events : "acted on"
    dim_date ||--o{ fact_orders : "order_date"
    dim_customer ||--|| customer_rfm : "segment"
    fact_events {
        bigint event_id PK
        timestamp event_ts
        text event_type
        bigint product_id FK
        bigint user_id FK
        text session_id
        numeric price
    }
    fact_orders {
        bigint order_id PK
        bigint user_id FK
        timestamp order_ts
        int n_items
        numeric order_value
        int customer_order_seq
    }
    fact_order_items {
        bigint order_item_id PK
        bigint order_id FK
        bigint product_id FK
        bigint category_id
        numeric item_value
    }
    dim_customer {
        bigint user_id PK
        date cohort_month
        timestamp first_order_ts
        timestamp second_order_ts
        int n_orders
        numeric total_revenue
    }
```

| Table | Grain | Rows |
|---|---|---:|
| `fact_events` | valid event | 19,583,618 |
| `fact_order_items` | purchase event (order line) | 1,285,983 |
| `fact_orders` | derived order | 157,793 |
| `dim_customer` | user (visitors + customers) | 1,639,358 |
| `dim_product` | product | 54,566 |
| `dim_date` | day | 152 |

## Key metrics

| Metric | Value | Definition | Query |
|---|---:|---|---|
| Users | 1,639,358 | distinct `user_id` with a valid event | `sql/02#core_totals` |
| Customers | 110,518 | users with ≥ 1 order | `sql/02#core_totals` |
| Orders | 157,793 | derived orders (30-min split) | `sql/02#core_totals` |
| GMV (proxy) | 6,348,267.70 | sum of purchase-event prices (currency not stated) | `sql/02#core_totals` |
| AOV | 40.23 | GMV / orders (median 29.15) | `sql/02#core_totals` |
| Orders per customer | 1.428 | orders / customers | `sql/02#core_totals` |
| Session conversion | 3.431% | sessions with a purchase / all sessions | `sql/03#funnel_session_summary` |
| Repeat purchase rate | 21.81% | customers with 2+ orders in the window | `sql/05#repeat_summary` |
| D7 / D30 repeat | 5.6% / 14.29% | 2nd order within 7/30 days, eligible customers only | `sql/04#cohort_dn_retention` |
| Revenue from repeat customers | 49.89% | GMV from customers with 2+ orders | `sql/05#repeat_summary` |
| Peak month | Nov 2019: 36,861 orders | +24.4% MoM, then −21.11% in Dec | `sql/02#monthly_kpis` |

![Monthly trend](outputs/charts/01_monthly_trend.png)

## Funnel analysis

The source logs **view → cart → purchase** and has no checkout event, so the funnel has three
stages. Both funnels are *nested*: a unit counts at a stage only if it also reached every
earlier stage.

| Stage | Users (whole window) | Step conversion | Sessions | Step conversion |
|---|---:|---:|---:|---:|
| Viewed a product | 1,597,754 | n/a | 4,280,999 | n/a |
| Added to cart | 358,026 | 22.41% | 788,439 | 18.42% |
| Purchased | 104,757 | 29.26% | 106,517 | 13.51% |

- **Largest drop-off, user level:** view → cart, at 77.59%. Per session it is cart → purchase
  (86.49%). The two disagree because 31.55% of purchase sessions buy from a cart filled in an
  earlier session.
- **By price:** the add-to-cart rate falls with price but cart → purchase does not, which
  points to the product page.
- **By visitor type** (Nov–Feb): returning visitors convert cart → purchase at 39.95% vs 28.5%
  for new visitors.
- **Cart abandonment:** 74.77% of carted (user, product) pairs were never bought.

![User funnel](outputs/charts/02b_user_funnel.png)
![Price bands](outputs/charts/08_funnel_by_price_band.png)

## Cohort analysis

A cohort is the month of a customer's first observed order. Two retention definitions are
used, each with an explicit denominator:

- **Monthly retention(k):** cohort customers with an order in month k / cohort size.
- **DN repeat-purchase:** customers whose 2nd order came within N days / customers whose
  first order was at least N days before the window end (no right-censoring).

| Cohort | Size | M1 | D7 | D30 |
|---|---:|---:|---:|---:|
| 2019-10* | 25,762 | 18.49% | 6.08% | 18.07% |
| 2019-11 | 26,761 | 9.78% | 5.88% | 14.68% |
| 2019-12 | 19,702 | 8.52% | 4.9% | 10.34% |
| 2020-01 | 20,427 | 8.86% | 5.55% | 12.79% |
| 2020-02 | 17,866 | n/a | 5.2% | n/a |

\*Left-censored: the data starts on 2019-10-01, so October's "first orders" include
pre-existing customers. Best and worst cohorts are therefore judged on Nov–Jan:
**best = Nov 2019, worst = Dec 2019**.

![Cohort heatmap](outputs/charts/03_cohort_retention_heatmap.png)

## Repeat purchase and segmentation

- 78.19% of customers bought once. Among those who returned, the median gap to the 2nd order
  is 21.86 days, and 60.49% returned within 30 days.
- D30 repeat by first-order value runs from Q1 10.19% to Q4 18.75% (+8.56pp, CI 7.92–9.20).
  By first-basket size it runs from 8.59% (1 item) to 19.52% (11+).
- Rule-based RFM as of 2020-03-01:

| Segment | % customers | % GMV | AOV |
|---|---:|---:|---:|
| Champions (3+ orders, ordered ≤ 30d ago) | 4.62% | 18.62% | 46.77 |
| Active repeaters | 9.53% | 17.72% | 43.39 |
| At-risk repeaters (2+ orders, none in 60d) | 7.65% | 13.56% | 42.61 |
| Recent one-timers | 15.48% | 9.99% | 37.07 |
| Lapsing one-timers | 29.33% | 18.36% | 35.96 |
| Dormant one-timers | 33.38% | 21.76% | 37.44 |

![D30 by segment](outputs/charts/04_d30_repeat_by_segment.png)
![RFM](outputs/charts/06_rfm_segments.png)

## Category analysis

Revenue is fragmented: 468 categories sold something, the top 10 bring 32.52% of GMV, and 25
categories make up half of it. Category names exist for only 12 non-cosmetic categories, so
categories are reported by ID.

- **#1 `1487580005092295511`:** 6.589% of GMV, in 19.371% of orders, average item price 9.32,
  repurchase rate 18.21%.
- **#2 `1487580006300255120`:** 5.54% of GMV from only 2.337% of orders. It is high-ticket
  (average item 92.30) with the lowest view → cart rate of the 10 most-viewed categories
  (6.61%) and a 4.73% repurchase rate.
- **Most items sold `1487580007675986893`:** 80,135 items at an average of 1.28. It has the
  highest view → cart rate (34.93%), and orders containing it average 56.48.

![Categories](outputs/charts/05_category_revenue.png)

## Statistical tests

| Question | Test | Result |
|---|---|---|
| D30 repeat: top vs bottom first-order-value quartile | two-proportion z | 18.75% vs 10.19%, +8.56pp (CI 7.92–9.20) |
| D30 repeat across the four value quartiles | chi-square, dof 3 | χ² = 746.8 |
| D30 repeat: Nov vs Dec 2019 cohort | two-proportion z | 14.68% vs 10.34%, +4.34pp (CI 3.74–4.94) |
| M1 retention: Nov vs Dec 2019 cohort | two-proportion z | 9.78% vs 8.52%, +1.27pp (CI 0.74–1.79) |
| Cart → purchase: returning vs new visitors | two-proportion z | 39.95% vs 28.5%, +11.45pp (CI 11.11–11.80) |
| Order value: repeat vs first orders | Mann-Whitney U, Welch t | mean 43.51 vs 38.83, diff 4.68 (CI 4.21–5.16) |

All p-values are far below 0.05 (`metrics.json → stats`). With samples this large I lead with
effect sizes. The M1 cohort gap, for example, is statistically real but small.

## Dashboard

A four-page Power BI build spec covers the Executive overview, Funnel, Retention and Customer
segments pages. It names the chart type, fields, measures (DAX), filters and business question
for every visual: **[`dashboards/dashboard_spec.md`](dashboards/dashboard_spec.md)**. The model
tables are exported to `data/processed/` for direct import.

## Limitations

- **Five-month window.** No year-over-year comparison, so seasonality and cohort quality
  can't be separated.
- **Left-censored October.** It includes pre-window customers. Later cohorts are
  right-censored, which is handled with D30 eligibility.
- **No order ID, quantity, status, returns or currency.** Orders are derived, revenue is a
  gross GMV proxy, and the currency is unknown.
- **No checkout stage, device, channel or geography.** Segments are behavioural only.
- **Categories are anonymous IDs** (98.29% of rows have no category name). Brand is missing on
  42.32% of rows.
- **All findings are observational.** Recommendations are framed as experiments.

## Validation

`src/validation.py` independently rebuilds the headline metrics from the raw CSVs with
pyarrow and pandas (no SQL) using the same cleaning rules, and compares them with
`metrics.json`. It also checks every resume number and bullet length, and traces every number
in these documents back to a generated output. See
**[`outputs/validation_report.md`](outputs/validation_report.md)**.

## How to reproduce

Requires Python 3.11+, PostgreSQL 16+ (the cleaning SQL uses `pg_input_is_valid`), about 8 GB
RAM, and a Kaggle API token.

```bash
python -m venv .venv && .venv/bin/pip install -r requirements.txt

# PostgreSQL: any server works; set ECOM_DSN if not localhost:5440/ecom
createdb ecom
export ECOM_DSN="host=localhost port=5440 dbname=ecom"

.venv/bin/python src/download_data.py    # Kaggle -> data/raw/ (checks archive contents)
.venv/bin/python src/data_cleaning.py    # load raw, build star schema, data-quality report (~25 min)
.venv/bin/python src/analysis.py         # SQL 02-06 -> tables, metrics.json, stats, charts (~6 min)
.venv/bin/python src/validation.py       # independent pandas recomputation (~3 min)
```

`python src/analysis.py --from-tables` rebuilds `metrics.json` and the charts from
`outputs/tables/` without a database.

## Repository structure

```
ecommerce-product-analytics/
├── data/README.md            dataset card: source, files, columns, cleaning decisions, limits
├── sql/
│   ├── 00_raw_schema.sql      raw landing table (all TEXT)
│   ├── 00_star_schema.sql     staging with dq flags -> star schema
│   ├── 01_data_quality.sql    profiling, sensitivity and integrity checks
│   ├── 02_core_metrics.sql    KPIs, monthly trend, category/brand, concentration
│   ├── 03_funnel_analysis.sql session/user funnels, segments, cart abandonment
│   ├── 04_cohort_retention.sql cohort matrix, D7/D30, cumulative revenue
│   ├── 05_repeat_purchase.sql repeat rate, timing, first-order segments
│   └── 06_customer_segmentation.sql RFM segments
├── src/
│   ├── download_data.py   Kaggle download + archive check
│   ├── db.py              connection + named-query runner
│   ├── data_cleaning.py   load -> model -> quality
│   ├── analysis.py        queries -> metrics.json, stats tests, charts
│   └── validation.py      independent recomputation + document audit
├── dashboards/dashboard_spec.md
├── outputs/
│   ├── metrics.json          every metric with its source query
│   ├── data_quality.json     data-quality profile
│   ├── tables/               every query result as CSV
│   ├── charts/               PNG charts
│   ├── resume_metrics.md     27 verified resume facts + bullets
│   ├── recommendations.md
│   ├── interview_questions.md
│   └── validation_report.md
└── requirements.txt
```
