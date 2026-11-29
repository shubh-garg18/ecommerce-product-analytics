# Resume metrics

Every number below comes from `outputs/metrics.json`. That file is produced by the SQL in
`sql/` (run by `src/analysis.py`) and recomputed independently from the raw CSVs by
`src/validation.py`. Each entry's **Key** is its path in `metrics.json`, and the validator
checks that the value shown here matches that key at the precision shown
(`outputs/validation_report.md`).

**Type** says whether a number is *directly calculated* from source fields, or depends on
an *assumption* documented in `data/README.md`. The assumptions are: the derived order
definition (30-minute split), revenue as the sum of purchase-event prices, and the D30
eligibility rule.

---

### 1. Events analysed
- **Value:** 20,692,840 raw events
- **Key:** `meta.raw_rows`
- **Definition:** Rows in the five monthly source CSVs (Oct 2019 – Feb 2020).
- **Query:** `sql/01_data_quality.sql#table_row_counts` (`raw.events`)
- **Source table:** `raw.events`
- **Why it's useful:** Shows the scale of data handled. Recruiters read it as "can work with real event logs".
- **Caveat:** 1,109,222 rows (5.36%) were excluded as exact duplicates or invalid prices; 19,583,618 valid events feed the analysis.
- **Type:** Directly calculated

### 2. Valid events after cleaning
- **Value:** 19,583,618
- **Key:** `meta.valid_events`
- **Definition:** Raw rows minus exact duplicates (1,109,098) and negative prices (131), with overlaps counted once.
- **Query:** `sql/01_data_quality.sql#table_row_counts` (`mart.fact_events`)
- **Source table:** `mart.fact_events`
- **Why it's useful:** Evidence of a documented data-quality step, not a silent filter.
- **Caveat:** 991,820 of the duplicates are `remove_from_cart` events.
- **Type:** Directly calculated

### 3. Users
- **Value:** 1,639,358
- **Key:** `core.total_users`
- **Definition:** Distinct `user_id` with at least one valid event.
- **Query:** `sql/02_core_metrics.sql#core_totals`
- **Source table:** `mart.dim_customer`
- **Why it's useful:** Size of the top of the funnel.
- **Caveat:** A `user_id` is a site identity, not necessarily a unique person.
- **Type:** Directly calculated

### 4. Customers
- **Value:** 110,518
- **Key:** `core.total_customers`
- **Definition:** Users with at least one valid purchase.
- **Query:** `sql/02_core_metrics.sql#core_totals`
- **Source table:** `mart.dim_customer` (`is_customer`)
- **Why it's useful:** The base for every retention and segmentation metric.
- **Caveat:** 6.74% of users became customers in the window (`core.user_to_customer_pct`).
- **Type:** Directly calculated

### 5. Orders
- **Value:** 157,793
- **Key:** `core.total_orders`
- **Definition:** Derived orders: a user's purchase events in one session, split when consecutive purchases are more than 30 minutes apart.
- **Query:** `sql/00_star_schema.sql#fact_orders`, counted in `sql/02_core_metrics.sql#core_totals`
- **Source table:** `mart.fact_orders`
- **Why it's useful:** Shows you can model an entity the source lacks.
- **Caveat:** **Assumption-based.** Alternatives give 155,617 orders (one per session) or 159,382 (one per purchase timestamp); see `sql/01_data_quality.sql#order_definition_sensitivity`.
- **Type:** Depends on the order-definition assumption

### 6. GMV (revenue proxy)
- **Value:** 6,348,267.70
- **Key:** `core.total_revenue`
- **Definition:** Sum of `price` over valid purchase events.
- **Query:** `sql/02_core_metrics.sql#core_totals`
- **Source table:** `mart.fact_orders` (= `mart.fact_order_items`)
- **Why it's useful:** Headline business size.
- **Caveat:** Quantity is not recorded (1 unit per event assumed). Currency is not stated by the source, so quote it without a currency symbol. Gross of cancellations and returns, which the data does not contain.
- **Type:** Directly calculated (with the quantity = 1 assumption)

### 7. Average order value
- **Value:** 40.23
- **Key:** `core.aov`
- **Definition:** GMV / orders.
- **Query:** `sql/02_core_metrics.sql#core_totals`
- **Source table:** `mart.fact_orders`
- **Why it's useful:** Core e-commerce KPI.
- **Caveat:** Skewed distribution. The median is 29.15 (`core.median_order_value`), and excluding the top 0.1% of orders gives 39.64.
- **Type:** Depends on the order-definition assumption

### 8. Largest funnel drop-off (user level)
- **Value:** 77.59% of product viewers never added anything to cart
- **Key:** `funnel.user_largest_dropoff_pct`
- **Definition:** Nested user funnel over the window: 1 − (users who viewed and carted / users who viewed) = 1 − 358,026 / 1,597,754.
- **Query:** `sql/03_funnel_analysis.sql#funnel_user_stages`
- **Source table:** `mart.fact_events`
- **Why it's useful:** Names the biggest leak in the purchase journey.
- **Caveat:** At **session** level the steepest step is instead cart → purchase (86.49%), because 31.55% of purchase sessions buy items carted in an earlier session. Say which unit you mean.
- **Type:** Directly calculated

### 9. Session cart-to-purchase drop-off
- **Value:** 86.49%
- **Key:** `funnel.session_largest_dropoff_pct`
- **Definition:** Share of sessions with a view and a cart that did not purchase in the same session (681,922 of 788,439).
- **Query:** `sql/03_funnel_analysis.sql#funnel_session_stages`
- **Source table:** `mart.session_funnel`
- **Why it's useful:** Classic in-session cart-abandonment number.
- **Caveat:** Overstates true abandonment because many carts convert in a later session (see #10).
- **Type:** Directly calculated

### 10. Cross-session purchases
- **Value:** 31.55% of purchase sessions had no view + cart in that same session
- **Key:** `funnel.purchase_sessions_outside_nested_funnel_pct`
- **Definition:** 49,100 of 155,617 sessions with a purchase.
- **Query:** `sql/03_funnel_analysis.sql#funnel_session_summary`
- **Source table:** `mart.session_funnel`
- **Why it's useful:** Shows judgement: a session-only funnel misreads the journey.
- **Caveat:** Session IDs are the source's own; their timeout rule is not documented.
- **Type:** Directly calculated

### 11. Item-level cart abandonment
- **Value:** 74.77%
- **Key:** `funnel.cart_abandonment_pct`
- **Definition:** Share of carted (user, product) pairs that the user never purchased within the window.
- **Query:** `sql/03_funnel_analysis.sql#cart_abandonment`
- **Source table:** `mart.user_product_funnel`
- **Why it's useful:** Sizes the recoverable cart opportunity.
- **Caveat:** 57.76% of abandoned pairs were explicitly removed; the rest were left in the cart.
- **Type:** Directly calculated

### 12. D7 repeat-purchase retention
- **Value:** 5.6%
- **Key:** `retention.d7_retention_pct`
- **Definition:** Customers whose 2nd order came within 7 × 24h of their 1st, ÷ customers whose 1st order was at least 7 days before the window end (5,954 / 106,409).
- **Query:** `sql/04_cohort_retention.sql#cohort_dn_retention`
- **Source table:** `mart.dim_customer`
- **Why it's useful:** Standard short-term retention metric.
- **Caveat:** Purchase-based, not visit-based retention.
- **Type:** Depends on the order-definition assumption

### 13. D30 repeat-purchase retention
- **Value:** 14.29%
- **Key:** `retention.d30_retention_pct`
- **Definition:** As #12 with a 30-day window (13,148 / 91,979 eligible customers).
- **Query:** `sql/04_cohort_retention.sql#cohort_dn_retention`
- **Source table:** `mart.dim_customer`
- **Why it's useful:** Headline retention KPI with an explicit, censoring-safe denominator.
- **Caveat:** The Feb-2020 cohort is excluded (no full 30 days observed).
- **Type:** Depends on the order-definition assumption

### 14. Best vs worst cohort (D30)
- **Value:** 14.68% (Nov-2019 cohort, best excluding left-censored Oct)
- **Key:** `retention.d30_retention_pct_2019-11`
- **Value:** 10.34% (Dec-2019 cohort, worst)
- **Key:** `retention.d30_retention_pct_2019-12`
- **Value:** 4.34pp gap (95% CI 3.74–4.94pp, two-proportion z-test p < 1e-40)
- **Key:** `stats.d30_retention_nov_vs_dec_cohort.diff_pp`
- **Definition:** D30 repeat-purchase rate per first-order cohort.
- **Query:** `sql/04_cohort_retention.sql#cohort_dn_retention`; test in `src/analysis.py#run_stats`
- **Source table:** `mart.dim_customer`
- **Why it's useful:** A segment difference that is both large and statistically solid.
- **Caveat:** The Oct cohort scores higher (18.07%) because it includes customers acquired before the window (left-censoring). The Nov and Dec windows cover different calendar periods, so seasonality cannot be separated from cohort quality.
- **Type:** Depends on the order-definition assumption

### 15. Month-1 retention, best vs worst cohort
- **Value:** 9.78% (Nov-2019)
- **Key:** `retention.best_cohort_m1_pct_excl_oct`
- **Value:** 8.52% (Dec-2019)
- **Key:** `retention.worst_cohort_m1_pct_excl_oct`
- **Definition:** % of a cohort with at least one order in the calendar month after the first-order month.
- **Query:** `sql/04_cohort_retention.sql#cohort_retention_matrix`
- **Source table:** `mart.fact_orders`, `mart.dim_customer`
- **Why it's useful:** The classic cohort heatmap number.
- **Caveat:** The difference is significant but small (1.27pp; `stats.m1_retention_best_vs_worst_cohort`).
- **Type:** Depends on the order-definition assumption

### 16. Repeat purchase rate
- **Value:** 21.81%
- **Key:** `repeat.repeat_rate_pct`
- **Definition:** Customers with 2+ orders in the window ÷ all customers (24,106 / 110,518).
- **Query:** `sql/05_repeat_purchase.sql#repeat_summary`
- **Source table:** `mart.dim_customer`
- **Why it's useful:** Headline loyalty KPI.
- **Caveat:** Window-dependent: early cohorts had more time to repeat. Use D30 (#13) for comparisons.
- **Type:** Depends on the order-definition assumption (one order per session would give 21.09%)

### 17. Revenue from repeat customers
- **Value:** 49.89%
- **Key:** `repeat.revenue_share_repeat_customers_pct`
- **Definition:** GMV from customers with 2+ orders (all of their orders) ÷ total GMV.
- **Query:** `sql/05_repeat_purchase.sql#repeat_summary`
- **Source table:** `mart.dim_customer`
- **Why it's useful:** The "21.8% of customers → half of revenue" story.
- **Caveat:** Counting only 2nd-and-later orders, the share is 32.4% (`repeat.revenue_share_repeat_orders_pct`).
- **Type:** Depends on the order-definition assumption

### 18. Time to second order
- **Value:** 21.86 days (median)
- **Key:** `repeat.median_days_to_second_order`
- **Value:** 60.49% of second orders within 30 days
- **Key:** `repeat.second_order_within_30d_pct`
- **Definition:** Days between the 1st and 2nd order among the 24,106 repeat customers.
- **Query:** `sql/05_repeat_purchase.sql#time_to_second_order`
- **Source table:** `mart.dim_customer`
- **Why it's useful:** Sets the timing of re-engagement nudges.
- **Caveat:** Only repeaters observed within the window; right-censored for late cohorts.
- **Type:** Depends on the order-definition assumption

### 19. D30 repeat by first-order basket size
- **Value:** 19.52% (11+ items)
- **Key:** `repeat.d30_repeat_pct_basket_11plus_items`
- **Value:** 8.59% (1 item)
- **Key:** `repeat.d30_repeat_pct_basket_1_item`
- **Definition:** D30 repeat rate of eligible customers, bucketed by number of purchase lines in the first order.
- **Query:** `sql/05_repeat_purchase.sql#repeat_by_first_basket_size`
- **Source table:** `mart.dim_customer`
- **Why it's useful:** An actionable lever: basket building on the first order.
- **Caveat:** Correlation, not causation. Basket size and value are correlated, but breadth still matters within each value half: 14.72% vs 10.57% below median value, 18.72% vs 12.82% above (`sql/05_repeat_purchase.sql#repeat_by_value_and_basket`).
- **Type:** Depends on the order-definition assumption

### 20. D30 repeat by first-order value
- **Value:** 18.75% (top quartile, first order ≥ 47.28)
- **Key:** `repeat.d30_repeat_q4_pct`
- **Value:** 10.19% (bottom quartile, ≤ 14.74)
- **Key:** `repeat.d30_repeat_q1_pct`
- **Value:** 8.56pp gap (95% CI 7.92–9.20pp)
- **Key:** `stats.d30_repeat_q4_vs_q1_first_order_value.diff_pp`
- **Definition:** Quartiles of first-order value; D30 repeat rate of eligible customers.
- **Query:** `sql/05_repeat_purchase.sql#repeat_by_first_order_value`
- **Source table:** `mart.dim_customer`
- **Why it's useful:** Segment-level difference with a significance test.
- **Caveat:** Correlational.
- **Type:** Depends on the order-definition assumption

### 21. New vs returning visitor conversion
- **Value:** 39.95% (returning visitors, cart → purchase)
- **Key:** `funnel.returning_cart_to_purchase_pct`
- **Value:** 28.5% (new visitors)
- **Key:** `funnel.new_cart_to_purchase_pct`
- **Definition:** Nov 2019–Feb 2020 user-months. *Returning* = user first seen in an earlier month. Cart → purchase = users who viewed, carted and purchased ÷ users who viewed and carted, within the month.
- **Query:** `sql/03_funnel_analysis.sql#funnel_visitor_type_nov_feb`
- **Source table:** `mart.fact_events`, `mart.dim_customer`
- **Why it's useful:** Segment comparison on the funnel itself.
- **Caveat:** A returning user can appear in several months; returning users are self-selected as more engaged.
- **Type:** Directly calculated

### 22. Price sensitivity sits at add-to-cart
- **Value:** 30.88% (products priced < 2)
- **Key:** `funnel.view_to_cart_pct_price_lt2`
- **Value:** 7.92% (products priced 25+)
- **Key:** `funnel.view_to_cart_pct_price_25plus`
- **Definition:** View → cart rate of (user, product) pairs by the product's latest price band. Cart → purchase stays within 25.84–33.29% across all bands.
- **Query:** `sql/03_funnel_analysis.sql#funnel_by_price_band`
- **Source table:** `mart.user_product_funnel`, `mart.dim_product`
- **Why it's useful:** Locates where price hurts conversion.
- **Caveat:** Bands are analyst-defined, in source currency units.
- **Type:** Directly calculated

### 23. Customer revenue concentration
- **Value:** 43.0% of GMV from the top 10% of customers
- **Key:** `core.top_10pct_customers_revenue_pct`
- **Definition:** Customers ranked by window spend; share of GMV from the top 10%.
- **Query:** `sql/02_core_metrics.sql#customer_revenue_concentration`
- **Source table:** `mart.dim_customer`
- **Why it's useful:** Pareto framing for prioritising high-value customers.
- **Caveat:** Within a 5-month window only.
- **Type:** Directly calculated

### 24. RFM: Champions and at-risk repeaters
- **Value:** 4.62% of customers are Champions
- **Key:** `segments.champions_customers_pct`
- **Value:** 18.62% of GMV comes from Champions
- **Key:** `segments.champions_revenue_pct`
- **Value:** 8,458 at-risk repeaters (2+ orders, none in the last 60 days)
- **Key:** `segments.at_risk_repeaters_customers`
- **Definition:** Rule-based RFM as of 2020-03-01 (Champions = 3+ orders and last order ≤ 30 days ago).
- **Query:** `sql/06_customer_segmentation.sql#rfm_segment_summary`
- **Source table:** `mart.customer_rfm`
- **Why it's useful:** Turns segmentation into a target list.
- **Caveat:** The thresholds are analyst choices; at-risk repeaters hold 13.56% of GMV.
- **Type:** Depends on the order-definition assumption

### 25. Category contribution
- **Value:** 32.52% of GMV from the top 10 of 468 categories
- **Key:** `core.top10_category_revenue_pct`
- **Value:** 5.54% of GMV from the #2 category, which appears in only 2.337% of orders
- **Key:** `core.cat_rank2_revenue_share_pct`
- **Definition:** Category = `category_id` on the purchase event.
- **Query:** `sql/02_core_metrics.sql#category_performance`, `#category_concentration`
- **Source table:** `mart.fact_order_items`
- **Why it's useful:** Revenue is fragmented, and one high-ticket category (average item price 92.30 vs 9.32 for #1) punches above its order share but has the lowest view → cart rate of the top-10 viewed categories (6.61%) and a 4.73% repurchase rate.
- **Caveat:** Categories are anonymous IDs. Do not name them ("skincare" etc.) on a resume.
- **Type:** Directly calculated

### 26. Peak month growth
- **Value:** 24.4% month-over-month order growth in Nov 2019 (36,861 orders)
- **Key:** `core.orders_mom_pct_2019-11`
- **Definition:** (Nov orders − Oct orders) / Oct orders.
- **Query:** `sql/02_core_metrics.sql#monthly_kpis`
- **Source table:** `mart.fact_orders`
- **Why it's useful:** Seasonality context. Dec then fell 21.11%.
- **Caveat:** No prior year, so promotion and seasonal effects can't be separated.
- **Type:** Depends on the order-definition assumption

### 27. Repeat orders are larger
- **Value:** 43.51 average repeat-order value
- **Key:** `core.repeat_order_aov`
- **Value:** 38.83 average first-order value
- **Key:** `core.first_order_aov`
- **Definition:** AOV of a customer's 1st order vs their 2nd and later orders.
- **Query:** `sql/02_core_metrics.sql#first_vs_repeat_orders`; Welch/Mann-Whitney tests in `src/analysis.py#run_stats`
- **Source table:** `mart.fact_orders`
- **Why it's useful:** Retention raises value per order as well as order count. The mean difference is 4.68 (95% CI 4.21–5.16).
- **Caveat:** Correlational.
- **Type:** Depends on the order-definition assumption

---

## Resume bullets

All five are ≤ 119 characters, and every number in them is checked against `metrics.json`
by `src/validation.py`. The `Metric source` line lists each number's `metrics.json` key.

Bullet 1: Analyzed 20.7M clickstream events (1.6M users) in PostgreSQL; found 77.6% of product viewers never add to cart
Characters: 110
Metric source: `meta.raw_rows` = 20.7M; `core.total_users` = 1.6M; `funnel.user_largest_dropoff_pct` = 77.6% (sql/01_data_quality.sql#table_row_counts, sql/02_core_metrics.sql#core_totals, sql/03_funnel_analysis.sql#funnel_user_stages)

Bullet 2: Built D7/D30 cohort retention: D30 repeat rate is 14.3%, and the Dec-acquired cohort retains 4.3pp below Nov
Characters: 108
Metric source: `retention.d30_retention_pct` = 14.3%; `stats.d30_retention_nov_vs_dec_cohort.diff_pp` = 4.3pp (sql/04_cohort_retention.sql#cohort_dn_retention, src/analysis.py#run_stats)

Bullet 3: Showed repeat buyers are 21.8% of customers but 49.9% of revenue; 60.5% of second orders land within 30 days
Characters: 108
Metric source: `repeat.repeat_rate_pct` = 21.8%; `repeat.revenue_share_repeat_customers_pct` = 49.9%; `repeat.second_order_within_30d_pct` = 60.5% (sql/05_repeat_purchase.sql#repeat_summary, #time_to_second_order)

Bullet 4: Found D30 repeat rises from 8.6% (1-item first order) to 19.5% (11+ items); proposed a first-basket bundle A/B test
Characters: 115
Metric source: `repeat.d30_repeat_pct_basket_1_item` = 8.6%; `repeat.d30_repeat_pct_basket_11plus_items` = 19.5% (sql/05_repeat_purchase.sql#repeat_by_first_basket_size; test design in outputs/recommendations.md #4)

Bullet 5: RFM-segmented 110.5K customers: 4.6% Champions drive 18.6% of GMV; flagged 8.5K at-risk repeat buyers for win-back
Characters: 114
Metric source: `core.total_customers` = 110.5K; `segments.champions_customers_pct` = 4.6%; `segments.champions_revenue_pct` = 18.6%; `segments.at_risk_repeaters_customers` = 8.5K (sql/06_customer_segmentation.sql#rfm_segment_summary)

### Strongest three

1. **Bullet 1** (funnel): scale, tool, and the single biggest journey leak in one line.
2. **Bullet 2** (retention): D7/D30 with a censoring-safe definition, plus a statistically solid cohort gap. This is the core Product Analyst skill.
3. **Bullet 4** (insight to experiment): a retention driver plus the A/B test that would prove it, which is what PA interviewers probe.

Bullets 3 and 5 are good substitutes when a role leans more toward business or CRM work.
