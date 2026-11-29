-- Repeat-purchase behaviour. "Repeat customer" = 2+ orders inside the 5-month window.
-- Window-level repeat rates favour early cohorts (more time to repeat), so segment
-- comparisons use D30 repeat rate on eligible customers (first order <= 2020-01-31 00:00 UTC,
-- i.e. at least 30 days before the window end).

-- name: repeat_summary
WITH c AS (
    SELECT count(*)                                                                    AS customers,
           count(*) FILTER (WHERE n_orders = 1)                                        AS one_time_customers,
           count(*) FILTER (WHERE n_orders >= 2)                                       AS customers_2plus,
           count(*) FILTER (WHERE n_orders >= 3)                                       AS customers_3plus,
           avg(n_orders) FILTER (WHERE n_orders >= 2)                                  AS avg_orders_per_repeat_customer,
           sum(total_revenue)                                                          AS revenue,
           sum(total_revenue) FILTER (WHERE n_orders >= 2)                             AS revenue_from_repeat_customers
    FROM mart.dim_customer
    WHERE is_customer
),
o AS (
    SELECT count(*) FILTER (WHERE customer_order_seq >= 2)                             AS repeat_orders,
           count(*)                                                                    AS orders,
           sum(order_value) FILTER (WHERE customer_order_seq >= 2)                     AS revenue_from_repeat_orders
    FROM mart.fact_orders
)
SELECT c.customers, c.one_time_customers, c.customers_2plus, c.customers_3plus,
       round(100.0 * c.one_time_customers / c.customers, 2)              AS one_time_pct,
       round(100.0 * c.customers_2plus / c.customers, 2)                 AS repeat_rate_pct,
       round(100.0 * c.customers_3plus / c.customers, 2)                 AS rate_3plus_pct,
       round(c.avg_orders_per_repeat_customer, 3)                        AS avg_orders_per_repeat_customer,
       round(100.0 * c.revenue_from_repeat_customers / c.revenue, 2)     AS revenue_share_repeat_customers_pct,
       o.repeat_orders,
       round(100.0 * o.repeat_orders / o.orders, 2)                      AS repeat_orders_pct_of_orders,
       round(100.0 * o.revenue_from_repeat_orders / c.revenue, 2)        AS revenue_share_repeat_orders_pct
FROM c, o;

-- name: order_frequency_distribution
SELECT CASE WHEN n_orders >= 5 THEN '5+' ELSE n_orders::text END                   AS orders_bucket,
       count(*)                                                                    AS customers,
       round(100.0 * count(*) / sum(count(*)) OVER (), 2)                          AS customers_pct,
       sum(total_revenue)                                                          AS revenue,
       round(100.0 * sum(total_revenue) / sum(sum(total_revenue)) OVER (), 2)      AS revenue_pct
FROM mart.dim_customer
WHERE is_customer
GROUP BY 1
ORDER BY 1;

-- name: time_to_second_order
SELECT count(*)                                                                               AS repeat_customers,
       round((percentile_cont(0.25) WITHIN GROUP (ORDER BY gap_days))::numeric, 2)            AS p25_days,
       round((percentile_cont(0.50) WITHIN GROUP (ORDER BY gap_days))::numeric, 2)            AS median_days,
       round((percentile_cont(0.75) WITHIN GROUP (ORDER BY gap_days))::numeric, 2)            AS p75_days,
       round(100.0 * count(*) FILTER (WHERE gap_days <= 1) / count(*), 2)                     AS within_1d_pct,
       round(100.0 * count(*) FILTER (WHERE gap_days <= 7) / count(*), 2)                     AS within_7d_pct,
       round(100.0 * count(*) FILTER (WHERE gap_days <= 30) / count(*), 2)                    AS within_30d_pct
FROM (SELECT extract(epoch FROM second_order_ts - first_order_ts) / 86400.0 AS gap_days
      FROM mart.dim_customer WHERE n_orders >= 2) g;

-- name: repeat_by_first_order_value
-- Quartiles of first-order value (ties make bucket sizes slightly unequal).
WITH c AS (SELECT * FROM mart.dim_customer WHERE is_customer),
q AS (
    SELECT percentile_cont(0.25) WITHIN GROUP (ORDER BY first_order_value) AS q1,
           percentile_cont(0.50) WITHIN GROUP (ORDER BY first_order_value) AS q2,
           percentile_cont(0.75) WITHIN GROUP (ORDER BY first_order_value) AS q3
    FROM c
),
b AS (
    SELECT c.*,
           CASE WHEN first_order_value <= q.q1 THEN 'Q1 (lowest)'
                WHEN first_order_value <= q.q2 THEN 'Q2'
                WHEN first_order_value <= q.q3 THEN 'Q3'
                ELSE 'Q4 (highest)' END                                           AS segment,
           first_order_ts + interval '30 days' <= timestamp '2020-03-01'           AS d30_eligible
    FROM c CROSS JOIN q
)
SELECT segment,
       min(first_order_value)                                                     AS min_first_order_value,
       max(first_order_value)                                                     AS max_first_order_value,
       count(*)                                                                   AS customers,
       round(100.0 * count(*) FILTER (WHERE n_orders >= 2) / count(*), 2)         AS repeat_rate_in_window_pct,
       count(*) FILTER (WHERE d30_eligible)                                       AS d30_eligible,
       count(*) FILTER (WHERE d30_eligible AND second_order_ts <= first_order_ts + interval '30 days') AS d30_retained,
       round(100.0 * count(*) FILTER (WHERE d30_eligible AND second_order_ts <= first_order_ts + interval '30 days')
             / count(*) FILTER (WHERE d30_eligible), 2)                           AS d30_repeat_pct,
       round(avg(total_revenue - first_order_value), 2)                           AS post_first_order_revenue_per_customer
FROM b
GROUP BY segment
ORDER BY segment;

-- name: repeat_by_first_basket_size
WITH b AS (
    SELECT *,
           CASE WHEN first_order_items = 1 THEN '1 item'
                WHEN first_order_items <= 3 THEN '2-3 items'
                WHEN first_order_items <= 6 THEN '4-6 items'
                WHEN first_order_items <= 10 THEN '7-10 items'
                ELSE '11+ items' END                                              AS segment,
           first_order_ts + interval '30 days' <= timestamp '2020-03-01'           AS d30_eligible
    FROM mart.dim_customer
    WHERE is_customer
)
SELECT segment,
       count(*)                                                                   AS customers,
       round(avg(first_order_value), 2)                                           AS avg_first_order_value,
       count(*) FILTER (WHERE d30_eligible)                                       AS d30_eligible,
       count(*) FILTER (WHERE d30_eligible AND second_order_ts <= first_order_ts + interval '30 days') AS d30_retained,
       round(100.0 * count(*) FILTER (WHERE d30_eligible AND second_order_ts <= first_order_ts + interval '30 days')
             / count(*) FILTER (WHERE d30_eligible), 2)                           AS d30_repeat_pct,
       round(100.0 * count(*) FILTER (WHERE n_orders >= 2) / count(*), 2)         AS repeat_rate_in_window_pct
FROM b
GROUP BY segment
ORDER BY min(first_order_items);

-- name: repeat_by_value_and_basket
-- First-order value and basket size are correlated. Splitting D30-eligible customers at the
-- median of both shows whether each still matters when the other is held roughly fixed.
WITH c AS (
    SELECT * FROM mart.dim_customer
    WHERE is_customer AND first_order_ts + interval '30 days' <= timestamp '2020-03-01'
),
med AS (
    SELECT percentile_cont(0.5) WITHIN GROUP (ORDER BY first_order_value) AS mv,
           percentile_cont(0.5) WITHIN GROUP (ORDER BY first_order_items) AS mi
    FROM c
)
SELECT CASE WHEN c.first_order_value > med.mv THEN 'above-median value' ELSE 'at/below-median value' END AS value_half,
       CASE WHEN c.first_order_items > med.mi THEN 'above-median items' ELSE 'at/below-median items' END AS basket_half,
       max(med.mv)                                                                AS median_value,
       max(med.mi)                                                                AS median_items,
       count(*)                                                                   AS d30_eligible,
       count(*) FILTER (WHERE c.second_order_ts <= c.first_order_ts + interval '30 days') AS d30_retained,
       round(100.0 * count(*) FILTER (WHERE c.second_order_ts <= c.first_order_ts + interval '30 days')
             / count(*), 2)                                                       AS d30_repeat_pct,
       round(avg(c.first_order_value), 2)                                         AS avg_first_order_value,
       round(avg(c.first_order_items), 2)                                         AS avg_first_order_items
FROM c CROSS JOIN med
GROUP BY 1, 2
ORDER BY 1, 2;

-- name: repeat_by_first_order_category
-- First order's dominant category = the category with the most value in that order.
-- Categories with >= 1,000 D30-eligible first-time customers.
WITH first_lines AS (
    SELECT o.user_id, i.category_id, sum(i.item_value) AS v, count(*) AS n
    FROM mart.fact_orders o
    JOIN mart.fact_order_items i USING (order_id)
    WHERE o.customer_order_seq = 1
    GROUP BY 1, 2
),
dominant AS (
    SELECT DISTINCT ON (user_id) user_id, category_id
    FROM first_lines
    ORDER BY user_id, v DESC, n DESC, category_id
),
b AS (
    SELECT d.category_id, c.*,
           c.first_order_ts + interval '30 days' <= timestamp '2020-03-01' AS d30_eligible
    FROM dominant d
    JOIN mart.dim_customer c USING (user_id)
)
SELECT category_id,
       count(*)                                                                   AS customers,
       round(avg(first_order_value), 2)                                           AS avg_first_order_value,
       count(*) FILTER (WHERE d30_eligible)                                       AS d30_eligible,
       count(*) FILTER (WHERE d30_eligible AND second_order_ts <= first_order_ts + interval '30 days') AS d30_retained,
       round(100.0 * count(*) FILTER (WHERE d30_eligible AND second_order_ts <= first_order_ts + interval '30 days')
             / count(*) FILTER (WHERE d30_eligible), 2)                           AS d30_repeat_pct
FROM b
GROUP BY category_id
HAVING count(*) FILTER (WHERE d30_eligible) >= 1000
ORDER BY d30_repeat_pct DESC;

-- name: repeat_by_purchase_timing
-- Time from first observed visit to first order. Restricted to users first seen on/after
-- 2019-11-01 so that "first seen" is plausibly a real first visit (October is left-censored).
WITH b AS (
    SELECT *,
           CASE WHEN first_order_ts - first_seen_ts <= interval '1 hour' THEN '1: bought within 1h of first visit'
                WHEN first_order_ts - first_seen_ts <= interval '7 days' THEN '2: bought 1h-7d after first visit'
                ELSE '3: bought 7d+ after first visit' END                         AS segment,
           first_order_ts + interval '30 days' <= timestamp '2020-03-01'           AS d30_eligible
    FROM mart.dim_customer
    WHERE is_customer AND first_seen_ts >= '2019-11-01'
)
SELECT segment,
       count(*)                                                                   AS customers,
       round(avg(first_order_value), 2)                                           AS avg_first_order_value,
       count(*) FILTER (WHERE d30_eligible)                                       AS d30_eligible,
       count(*) FILTER (WHERE d30_eligible AND second_order_ts <= first_order_ts + interval '30 days') AS d30_retained,
       round(100.0 * count(*) FILTER (WHERE d30_eligible AND second_order_ts <= first_order_ts + interval '30 days')
             / count(*) FILTER (WHERE d30_eligible), 2)                           AS d30_repeat_pct
FROM b
GROUP BY segment
ORDER BY segment;
