# Power BI dashboard specification

Four report pages built on the cleaned star schema. This is a build spec: every visual
names its table, fields, measure, filter and the business question it answers. The
expected values for each card are in `outputs/metrics.json`, so the finished report can be
checked number by number against the SQL.

## 1. Data source and model

**Option A (preferred): DirectQuery/Import from PostgreSQL** (`Get Data → PostgreSQL`,
server `localhost:5440`, database `ecom`, schema `mart`). Import these tables:

| Table | Grain | Rows (approx.) | Role |
|---|---|---|---|
| `fact_orders` | one order | see `outputs/data_quality.json` | fact |
| `fact_order_items` | one purchase event (order line) | 〃 | fact |
| `agg_daily_funnel` | one day | 152 | pre-aggregated fact (session funnel, orders, revenue) |
| `dim_customer` | one user_id (visitors + customers) | 〃 | dimension |
| `customer_rfm` | one customer | 〃 | dimension (segments) |
| `dim_product` | one product | 〃 | dimension |
| `dim_date` | one day, 2019-10-01 → 2020-02-29 | 152 | date dimension (mark as date table) |

`fact_events` (≈19.6M rows) is **not** imported. The funnel page uses `agg_daily_funnel`
plus the small analysis tables below, which keeps the .pbix small.

**Option B: CSV.** `python src/analysis.py` writes the same tables to `data/processed/*.csv`.
The analysis result tables (cohort matrix, funnel by segment, RFM summary…) are in
`outputs/tables/*.csv`. Import them as stand-alone tables for the visuals that need them.

**Relationships** (single direction, many-to-one):

```
fact_order_items[order_id]   → fact_orders[order_id]
fact_orders[user_id]         → dim_customer[user_id]
fact_orders[order_date]      → dim_date[date]
fact_order_items[product_id] → dim_product[product_id]
customer_rfm[user_id]        → dim_customer[user_id]   (1:1)
agg_daily_funnel[event_date] → dim_date[date]
```

## 2. Measures (DAX)

Each measure mirrors a SQL definition; the SQL file is noted so the two can be reconciled.

```DAX
Revenue          = SUM ( fact_orders[order_value] )                        -- 02#core_totals
Orders           = COUNTROWS ( fact_orders )
Customers        = DISTINCTCOUNT ( fact_orders[user_id] )
AOV              = DIVIDE ( [Revenue], [Orders] )
Orders per Customer = DIVIDE ( [Orders], [Customers] )
Items per Order  = DIVIDE ( SUM ( fact_orders[n_items] ), [Orders] )

New Customers    = CALCULATE ( [Customers], fact_orders[customer_order_seq] = 1 )
Returning Customers =                                                      -- 02#monthly_kpis
    VAR m = SELECTEDVALUE ( dim_date[month_start] )
    RETURN CALCULATE ( [Customers], FILTER ( fact_orders,
        RELATED ( dim_customer[cohort_month] ) < m ) )

Repeat Customers = CALCULATE ( COUNTROWS ( dim_customer ), dim_customer[n_orders] >= 2 )
All Customers (dim) = CALCULATE ( COUNTROWS ( dim_customer ), dim_customer[is_customer] = TRUE () )
Repeat Purchase Rate = DIVIDE ( [Repeat Customers], [All Customers (dim)] ) -- 05#repeat_summary
Revenue from Repeat Orders % =
    DIVIDE ( CALCULATE ( [Revenue], fact_orders[customer_order_seq] >= 2 ), [Revenue] )

Sessions               = SUM ( agg_daily_funnel[sessions] )                -- 03 (daily grain)
Viewing Sessions       = SUM ( agg_daily_funnel[sessions_view] )
View→Cart Sessions     = SUM ( agg_daily_funnel[sessions_view_cart] )
View→Cart→Purchase Sessions = SUM ( agg_daily_funnel[sessions_view_cart_purchase] )
View→Cart %            = DIVIDE ( [View→Cart Sessions], [Viewing Sessions] )
Cart→Purchase %        = DIVIDE ( [View→Cart→Purchase Sessions], [View→Cart Sessions] )
Session Conversion %   = DIVIDE ( SUM ( agg_daily_funnel[sessions_purchase] ), [Sessions] )

Revenue Share %  = DIVIDE ( [Revenue], CALCULATE ( [Revenue], ALL ( dim_product ) ) )
```

> **Reconciliation note.** `agg_daily_funnel` counts a session on each UTC day it is
> active, so a session that crosses midnight is counted on both days. Summed over the
> whole window, the daily funnel therefore counts slightly more sessions than the
> distinct-session funnel in `sql/03_funnel_analysis.sql`. Headline funnel cards should
> show the whole-window values from `outputs/tables/03_funnel_analysis__funnel_session_stages.csv`.
> Use the daily table only for trends and date filtering.

## 3. Global filters (one row, top of every page)

| Filter | Field | Default |
|---|---|---|
| Date range | `dim_date[date]` (between slicer) | 2019-10-01 → 2020-02-29 |
| Month | `dim_date[year_month]` | all |
| Cohort month | `dim_customer[cohort_month]` | all (pages 3–4 only) |

Filters sit in one row above the visuals they scope; no visual carries its own filter.

## 4. Page 1: Executive overview

*Question: how big is the business, is it growing, and where does revenue come from?*

| # | Visual | Chart type | Dimension(s) | Measure(s) | Filters | Business question |
|---|---|---|---|---|---|---|
| 1.1 | KPI cards (row of 6) | Card | n/a | Customers, Orders, Revenue, AOV, Repeat Purchase Rate, Orders per Customer | global | What is the size and health of the customer base? |
| 1.2 | Monthly orders | Column | `dim_date[year_month]` | Orders | global | Are orders growing month over month? |
| 1.3 | Monthly revenue | Column | `dim_date[year_month]` | Revenue | global | Is revenue tracking orders, or is AOV moving? |
| 1.4 | Monthly active customers, new vs returning | Stacked column | `dim_date[year_month]` | New Customers, Returning Customers | global | How much of each month comes from customers acquired earlier? |
| 1.5 | AOV trend | Line | `dim_date[year_month]` | AOV | global | Is basket value stable across the season? |
| 1.6 | Top 15 categories by revenue | Bar (horizontal) | `dim_product[category_id]` (label `category_code` when present) | Revenue, Revenue Share % | global, Top N = 15 | Which categories drive revenue, and how concentrated is it? |
| 1.7 | Daily orders | Line | `dim_date[date]` | Orders | global | Which days spike (promotions/seasonality)? |

Two measures with different scales (e.g. orders and revenue) are never put on one dual-axis chart; they get separate visuals (1.2, 1.3).

## 5. Page 2: Funnel

*Question: where do shoppers drop out between viewing a product and buying it?*

| # | Visual | Chart type | Dimension(s) | Measure(s) | Filters | Business question |
|---|---|---|---|---|---|---|
| 2.1 | Session funnel | Funnel | Stage (View, Cart, Purchase) from `funnel_session_stages.csv` | sessions, step_conversion_pct | none (whole window) | What is the stage-to-stage conversion and the biggest leak? |
| 2.2 | User funnel | Funnel | Stage from `funnel_user_stages.csv` | users, step_conversion_pct | none | Does the leak look the same per user as per session? |
| 2.3 | KPI cards | Card | n/a | Session Conversion %, View→Cart %, Cart→Purchase %, Cart abandonment % | global | Headline conversion health |
| 2.4 | Daily conversion trend | Line (2 small multiples) | `dim_date[date]` | View→Cart %, Cart→Purchase % | global | Did conversion change around peak days? |
| 2.5 | New vs returning visitors | Clustered bar | visitor_type × stage (`funnel_user_monthly_by_visitor_type.csv`) | view_to_cart_pct, cart_to_purchase_pct | month | Do returning visitors convert better than new ones? |
| 2.6 | Conversion by price band | Clustered column | price_band (`funnel_by_price_band.csv`) | view_to_cart_pct, cart_to_purchase_pct | n/a | Do expensive products leak more at cart? |
| 2.7 | Conversion by category (top 10 by views) | Table with data bars | category_id (`funnel_by_category.csv`) | viewed_pairs, view_to_cart_pct, cart_to_purchase_pct | n/a | Which high-traffic categories under-convert? |

No checkout stage is shown: the source does not log checkout, so the funnel has three stages only.

## 6. Page 3: Retention

*Question: do customers come back, and does that differ by cohort?*

| # | Visual | Chart type | Dimension(s) | Measure(s) | Filters | Business question |
|---|---|---|---|---|---|---|
| 3.1 | Cohort retention heatmap | Matrix with conditional formatting (single-hue blue scale) | rows `cohort_month`, columns `month_offset` (`cohort_retention_matrix.csv`) | retention_pct | n/a | How does monthly retention decay, and which cohort holds best? |
| 3.2 | D7 / D30 repeat-purchase cards | Card | n/a | d7_retention_pct, d30_retention_pct (row `All` of `cohort_dn_retention.csv`) | n/a | Headline short-term retention |
| 3.3 | D30 by cohort | Column | cohort | d30_retention_pct, with `d30_eligible` in tooltip | n/a | Is retention improving or worsening for newer cohorts? |
| 3.4 | Cumulative revenue per customer | Line, one line per cohort | month_offset (`cohort_cumulative_revenue.csv`) | cum_revenue_per_customer | cohort | How fast does each cohort's value build? |
| 3.5 | Orders per customer distribution | Column | orders_bucket (`order_frequency_distribution.csv`) | customers_pct, revenue_pct (two visuals or small multiples) | n/a | How much revenue depends on the few who repeat? |
| 3.6 | Time to second order | Card + histogram | gap bucket | median_days, within_7d/30d % (`time_to_second_order.csv`) | n/a | When should a re-engagement nudge fire? |

Tooltip on 3.1 and 3.3: the cohort's size and eligible-customer count, so a small
denominator is visible. Footnote on the page: "2019-10 cohort is left-censored; D30 counts only customers whose
first order was at least 30 days before the window end (≤ 2020-01-31 00:00 UTC)."

## 7. Page 4: Customer segments

*Question: which customers create value, and who is slipping away?*

| # | Visual | Chart type | Dimension(s) | Measure(s) | Filters | Business question |
|---|---|---|---|---|---|---|
| 4.1 | Segment size vs revenue | Clustered bar | `customer_rfm[rfm_segment]` | % of customers, % of revenue | cohort | Which segments punch above their size? |
| 4.2 | Segment table | Table | rfm_segment | customers, revenue, avg_orders, AOV, avg_recency_days | cohort | Profile of each segment |
| 4.3 | Frequency × recency grid | Matrix heatmap | rows `f_score`, columns `r_score` | customers (colour), revenue (tooltip) | cohort | Where are repeaters going quiet? |
| 4.4 | Value tiers | Column | `customer_rfm[m_score]` | revenue %, repeat rate % | n/a | How concentrated is value in the top spend quartile? |
| 4.5 | D30 repeat by first-order value | Column | quartile (`repeat_by_first_order_value.csv`) | d30_repeat_pct | n/a | Do bigger first baskets predict return? |
| 4.6 | D30 repeat by first basket size | Column | basket bucket (`repeat_by_first_basket_size.csv`) | d30_repeat_pct | n/a | Is basket breadth a retention lever? |
| 4.7 | Active vs inactive | Card pair | status (`activity_status.csv`) | customers_pct, revenue_pct | n/a | How much of the base is currently active? |

## 8. Design rules

- One y-axis per visual; no dual axes.
- One colour for single-series visuals. Categorical colours stay fixed per entity (e.g. "new"
  is always the same colour on every page). Heatmaps use one hue, light to dark.
- Data labels only on totals or endpoints, never on every point. Every visual has a
  "show as table" option enabled for accessibility.
- Every page footer: "Source: REES46 cosmetics-shop events (Kaggle), Oct 2019–Feb 2020, UTC.
  Revenue = sum of purchase-event prices; currency not stated by the source."
