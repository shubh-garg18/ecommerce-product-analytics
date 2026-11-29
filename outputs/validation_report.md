# Validation report

Independent recomputation from the raw CSVs (pyarrow/pandas, no SQL) vs `outputs/metrics.json`
(produced by the SQL in `sql/`). Same cleaning rules: exact duplicates and negative prices
removed; orders = a user's purchase events in one session, split at gaps > 30 minutes.

Raw rows read: 20,692,840

**Metric checks: 114/114 passed**

| Metric | SQL (metrics.json) | Independent (pandas) | Match |
|---|---|---|---|
| `core.total_users` | 1639358 | 1639358.0 | PASS |
| `core.total_sessions` | 4536271 | 4536271.0 | PASS |
| `core.total_customers` | 110518 | 110518.0 | PASS |
| `core.total_orders` | 157793 | 157793.0 | PASS |
| `core.total_revenue` | 6348267.7 | 6348267.7 | PASS |
| `core.aov` | 40.23 | 40.2316 | PASS |
| `core.median_order_value` | 29.15 | 29.15 | PASS |
| `core.repeat_customer_rate_pct` | 21.81 | 21.8118 | PASS |
| `core.top_category_revenue_share_pct` | 6.589 | 6.5893 | PASS |
| `core.top10_category_revenue_pct` | 32.52 | 32.5215 | PASS |
| `core.top_10pct_customers_revenue_pct` | 43 | 42.9966 | PASS |
| `funnel.session_viewed` | 4280999 | 4280999.0 | PASS |
| `funnel.session_carted` | 788439 | 788439.0 | PASS |
| `funnel.session_purchased` | 106517 | 106517.0 | PASS |
| `funnel.session_view_to_cart_pct` | 18.42 | 18.4172 | PASS |
| `funnel.session_cart_to_purchase_pct` | 13.51 | 13.5099 | PASS |
| `funnel.sessions` | 4536271 | 4536271.0 | PASS |
| `funnel.session_conversion_rate_pct` | 3.431 | 3.4305 | PASS |
| `funnel.user_viewed` | 1597754 | 1597754.0 | PASS |
| `funnel.user_carted` | 358026 | 358026.0 | PASS |
| `funnel.user_purchased` | 104757 | 104757.0 | PASS |
| `funnel.user_view_to_cart_pct` | 22.41 | 22.4081 | PASS |
| `funnel.user_cart_to_purchase_pct` | 29.26 | 29.2596 | PASS |
| `funnel.new_cart_to_purchase_pct` | 28.5 | 28.4966 | PASS |
| `funnel.returning_cart_to_purchase_pct` | 39.95 | 39.9514 | PASS |
| `funnel.cart_abandonment_pct` | 74.77 | 74.774 | PASS |
| `funnel.abandoned_cart_value` | 18078374.96 | 18078374.96 | PASS |
| `retention.d7_eligible` | 106409 | 106409.0 | PASS |
| `retention.d7_retention_pct` | 5.6 | 5.5954 | PASS |
| `retention.d30_eligible` | 91979 | 91979.0 | PASS |
| `retention.d30_retention_pct` | 14.29 | 14.2946 | PASS |
| `repeat.customers_2plus` | 24106 | 24106.0 | PASS |
| `repeat.customers_3plus` | 9725 | 9725.0 | PASS |
| `repeat.revenue_share_repeat_customers_pct` | 49.89 | 49.8897 | PASS |
| `repeat.revenue_share_repeat_orders_pct` | 32.4 | 32.403 | PASS |
| `repeat.median_days_to_second_order` | 21.86 | 21.8611 | PASS |
| `repeat.d30_repeat_q1_pct` | 10.19 | 10.1915 | PASS |
| `repeat.d30_repeat_q4_pct` | 18.75 | 18.7521 | PASS |
| `meta.raw_rows` | 20692840 | 20692840.0 | PASS |
| `funnel.purchase_sessions_outside_nested_funnel_pct` | 31.55 | 31.5518 | PASS |
| `stats.d30_retention_nov_vs_dec_cohort.diff_pp` | 4.34 | 4.3377 | PASS |
| `funnel.user_largest_dropoff_pct` | 77.59 | 77.5919 | PASS |
| `funnel.session_largest_dropoff_pct` | 86.49 | 86.4901 | PASS |
| `core.cat_rank2_revenue_share_pct` | 5.54 | 5.5397 | PASS |
| `core.cat_rank2_pct_of_orders_containing` | 2.337 | 2.3366 | PASS |
| `core.cat_rank2_avg_item_price` | 92.3 | 92.3024 | PASS |
| `funnel.view_to_cart_pct_price_lt2` | 30.88 | 30.8764 | PASS |
| `funnel.cart_to_purchase_pct_price_lt2` | 33.29 | 33.2894 | PASS |
| `funnel.view_to_cart_pct_price_2_5` | 25.64 | 25.6424 | PASS |
| `funnel.cart_to_purchase_pct_price_2_5` | 28.83 | 28.8291 | PASS |
| `funnel.view_to_cart_pct_price_5_10` | 21.45 | 21.4502 | PASS |
| `funnel.cart_to_purchase_pct_price_5_10` | 28.61 | 28.6055 | PASS |
| `funnel.view_to_cart_pct_price_10_25` | 15.58 | 15.5781 | PASS |
| `funnel.cart_to_purchase_pct_price_10_25` | 29.71 | 29.7103 | PASS |
| `funnel.view_to_cart_pct_price_25plus` | 7.92 | 7.9195 | PASS |
| `funnel.cart_to_purchase_pct_price_25plus` | 25.84 | 25.8364 | PASS |
| `repeat.d30_repeat_pct_basket_1_item` | 8.59 | 8.5877 | PASS |
| `repeat.d30_repeat_pct_basket_2-3_items` | 10.84 | 10.8398 | PASS |
| `repeat.d30_repeat_pct_basket_4-6_items` | 13.89 | 13.8889 | PASS |
| `repeat.d30_repeat_pct_basket_7-10_items` | 16.34 | 16.3425 | PASS |
| `repeat.d30_repeat_pct_basket_11plus_items` | 19.52 | 19.5172 | PASS |
| `repeat.d30_repeat_pct_high_value_many_items` | 18.72 | 18.7163 | PASS |
| `repeat.d30_repeat_pct_high_value_few_items` | 12.82 | 12.8233 | PASS |
| `repeat.d30_repeat_pct_low_value_many_items` | 14.72 | 14.7182 | PASS |
| `repeat.d30_repeat_pct_low_value_few_items` | 10.57 | 10.5743 | PASS |
| `repeat.d30_repeat_pct_timing_1` | 8.38 | 8.3783 | PASS |
| `repeat.d30_repeat_pct_timing_2` | 12.55 | 12.5475 | PASS |
| `repeat.d30_repeat_pct_timing_3` | 16.12 | 16.1167 | PASS |
| `segments.champions_customers` | 5111 | 5111.0 | PASS |
| `segments.champions_customers_pct` | 4.62 | 4.6246 | PASS |
| `segments.champions_revenue_pct` | 18.62 | 18.6163 | PASS |
| `segments.active_repeaters_customers` | 10537 | 10537.0 | PASS |
| `segments.active_repeaters_customers_pct` | 9.53 | 9.5342 | PASS |
| `segments.active_repeaters_revenue_pct` | 17.72 | 17.7165 | PASS |
| `segments.at_risk_repeaters_customers` | 8458 | 8458.0 | PASS |
| `segments.at_risk_repeaters_customers_pct` | 7.65 | 7.6531 | PASS |
| `segments.at_risk_repeaters_revenue_pct` | 13.56 | 13.5568 | PASS |
| `segments.recent_one_timers_customers` | 17106 | 17106.0 | PASS |
| `segments.recent_one_timers_customers_pct` | 15.48 | 15.478 | PASS |
| `segments.recent_one_timers_revenue_pct` | 9.99 | 9.9894 | PASS |
| `segments.lapsing_one_timers_customers` | 32414 | 32414.0 | PASS |
| `segments.lapsing_one_timers_customers_pct` | 29.33 | 29.3292 | PASS |
| `segments.lapsing_one_timers_revenue_pct` | 18.36 | 18.3617 | PASS |
| `segments.dormant_one_timers_customers` | 36892 | 36892.0 | PASS |
| `segments.dormant_one_timers_customers_pct` | 33.38 | 33.381 | PASS |
| `segments.dormant_one_timers_revenue_pct` | 21.76 | 21.7592 | PASS |
| `core.revenue_from_returning_pct_2019-10` | 0.0 | 0.0 | PASS |
| `core.revenue_from_returning_pct_2019-11` | 21.07 | 21.0706 | PASS |
| `core.revenue_from_returning_pct_2019-12` | 28.94 | 28.9379 | PASS |
| `core.revenue_from_returning_pct_2020-01` | 34.48 | 34.4773 | PASS |
| `core.revenue_from_returning_pct_2020-02` | 37.96 | 37.9597 | PASS |
| `tables.monthly_kpis[2019-10].orders` | 29630 | 29630.0 | PASS |
| `tables.monthly_kpis[2019-10].revenue` | 1210921.55 | 1210921.55 | PASS |
| `tables.monthly_kpis[2019-11].orders` | 36861 | 36861.0 | PASS |
| `tables.monthly_kpis[2019-11].revenue` | 1530831.06 | 1530831.06 | PASS |
| `tables.monthly_kpis[2019-12].orders` | 29080 | 29080.0 | PASS |
| `tables.monthly_kpis[2019-12].revenue` | 1077689.23 | 1077689.23 | PASS |
| `tables.monthly_kpis[2020-01].orders` | 32592 | 32592.0 | PASS |
| `tables.monthly_kpis[2020-01].revenue` | 1321825.06 | 1321825.06 | PASS |
| `tables.monthly_kpis[2020-02].orders` | 29630 | 29630.0 | PASS |
| `tables.monthly_kpis[2020-02].revenue` | 1207000.8 | 1207000.8 | PASS |
| `tables.cohort_dn_retention[2019-10].d30_retention_pct` | 18.07 | 18.0692 | PASS |
| `tables.cohort_dn_retention[2019-11].d30_retention_pct` | 14.68 | 14.6818 | PASS |
| `tables.cohort_dn_retention[2019-12].d30_retention_pct` | 10.34 | 10.3441 | PASS |
| `tables.cohort_dn_retention[2020-01].d30_retention_pct` | 12.79 | 12.7873 | PASS |
| `tables.cohort_summary[2019-10].cohort_size` | 25762 | 25762.0 | PASS |
| `tables.cohort_summary[2019-11].cohort_size` | 26761 | 26761.0 | PASS |
| `tables.cohort_summary[2019-12].cohort_size` | 19702 | 19702.0 | PASS |
| `tables.cohort_summary[2020-01].cohort_size` | 20427 | 20427.0 | PASS |
| `tables.cohort_summary[2020-02].cohort_size` | 17866 | 17866.0 | PASS |
| `tables.cohort_retention_matrix[2019-10].m1_pct` | 18.49 | 18.4885 | PASS |
| `tables.cohort_retention_matrix[2019-11].m1_pct` | 9.78 | 9.7829 | PASS |
| `tables.cohort_retention_matrix[2019-12].m1_pct` | 8.52 | 8.5169 | PASS |
| `tables.cohort_retention_matrix[2020-01].m1_pct` | 8.86 | 8.8608 | PASS |

**Document checks:** 54 resume values/bullet numbers compared, 5 bullets length-checked, 0 issue(s)

- none

| Bullet | Characters |
|---|---|
| Analyzed 20.7M clickstream events (1.6M users) in PostgreSQL; found 77.6% of product viewers never add to cart | 110 |
| Built D7/D30 cohort retention: D30 repeat rate is 14.3%, and the Dec-acquired cohort retains 4.3pp below Nov | 108 |
| Showed repeat buyers are 21.8% of customers but 49.9% of revenue; 60.5% of second orders land within 30 days | 108 |
| Found D30 repeat rises from 8.6% (1-item first order) to 19.5% (11+ items); proposed a first-basket bundle A/B test | 115 |
| RFM-segmented 110.5K customers: 4.6% Champions drive 18.6% of GMV; flagged 8.5K at-risk repeat buyers for win-back | 114 |

**Number audit:** every numeric token in 6 documents traced to metrics.json / data_quality.json; 0 untraced

- none
