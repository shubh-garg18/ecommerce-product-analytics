-- Purchase cohorts: a customer's cohort is the calendar month (UTC) of their first observed order.
-- Monthly retention(k) = customers in the cohort with >= 1 order in month cohort+k / cohort size.
-- DN repeat-purchase retention = customers whose 2nd order is within N x 24h of the 1st order,
-- / customers whose first order is at least N days before the window end (2020-03-01), so every
-- customer in the denominator had the full N days to come back (no right-censoring).
-- Caveat: the 2019-10 cohort is left-censored (it includes customers acquired before the window).

-- name: cohort_summary
SELECT cohort_month,
       count(*)                                                        AS cohort_size,
       sum(n_orders)                                                   AS orders,
       sum(total_revenue)                                              AS revenue,
       round(sum(total_revenue) / count(*), 2)                         AS revenue_per_customer,
       round(avg(first_order_value), 2)                                AS first_order_aov,
       round(sum(n_orders)::numeric / count(*), 3)                     AS orders_per_customer,
       count(*) FILTER (WHERE n_orders >= 2)                           AS repeat_customers,
       round(100.0 * count(*) FILTER (WHERE n_orders >= 2) / count(*), 2) AS repeat_rate_in_window_pct,
       date '2020-03-01' - cohort_month                                AS days_observable_from_cohort_start
FROM mart.dim_customer
WHERE is_customer
GROUP BY cohort_month
ORDER BY cohort_month;

-- name: cohort_retention_matrix
WITH activity AS (
    SELECT DISTINCT o.user_id, c.cohort_month,
           ((extract(year FROM o.order_month) - extract(year FROM c.cohort_month)) * 12
             + extract(month FROM o.order_month) - extract(month FROM c.cohort_month))::int AS month_offset
    FROM mart.fact_orders o
    JOIN mart.dim_customer c USING (user_id)
),
sizes AS (
    SELECT cohort_month, count(*) AS cohort_size
    FROM mart.dim_customer WHERE is_customer GROUP BY cohort_month
)
SELECT a.cohort_month, a.month_offset, s.cohort_size,
       count(*)                                     AS active_customers,
       round(100.0 * count(*) / s.cohort_size, 2)   AS retention_pct
FROM activity a
JOIN sizes s USING (cohort_month)
GROUP BY a.cohort_month, a.month_offset, s.cohort_size
ORDER BY a.cohort_month, a.month_offset;

-- name: cohort_dn_retention
WITH c AS (
    SELECT cohort_month, first_order_ts, second_order_ts,
           first_order_ts + interval '7 days'  <= timestamp '2020-03-01' AS d7_eligible,
           first_order_ts + interval '30 days' <= timestamp '2020-03-01' AS d30_eligible
    FROM mart.dim_customer
    WHERE is_customer
),
agg AS (
    SELECT CASE WHEN GROUPING(cohort_month) = 1 THEN 'All' ELSE to_char(cohort_month, 'YYYY-MM') END AS cohort,
           count(*)                                                                                  AS customers,
           count(*) FILTER (WHERE d7_eligible)                                                       AS d7_eligible,
           count(*) FILTER (WHERE d7_eligible AND second_order_ts <= first_order_ts + interval '7 days')  AS d7_retained,
           count(*) FILTER (WHERE d30_eligible)                                                      AS d30_eligible,
           count(*) FILTER (WHERE d30_eligible AND second_order_ts <= first_order_ts + interval '30 days') AS d30_retained
    FROM c
    GROUP BY GROUPING SETS ((cohort_month), ())
)
SELECT cohort, customers,
       d7_eligible, d7_retained,
       round(100.0 * d7_retained / nullif(d7_eligible, 0), 2)     AS d7_retention_pct,
       d30_eligible, d30_retained,
       round(100.0 * d30_retained / nullif(d30_eligible, 0), 2)   AS d30_retention_pct
FROM agg
ORDER BY cohort;

-- name: cohort_cumulative_revenue
-- Cumulative revenue per cohort customer by months since first order (an observed LTV curve).
WITH rev AS (
    SELECT c.cohort_month,
           ((extract(year FROM o.order_month) - extract(year FROM c.cohort_month)) * 12
             + extract(month FROM o.order_month) - extract(month FROM c.cohort_month))::int AS month_offset,
           sum(o.order_value) AS revenue
    FROM mart.fact_orders o
    JOIN mart.dim_customer c USING (user_id)
    GROUP BY 1, 2
),
sizes AS (
    SELECT cohort_month, count(*) AS cohort_size
    FROM mart.dim_customer WHERE is_customer GROUP BY cohort_month
)
SELECT r.cohort_month, r.month_offset, s.cohort_size, r.revenue,
       round(sum(r.revenue) OVER (PARTITION BY r.cohort_month ORDER BY r.month_offset) / s.cohort_size, 2)
           AS cum_revenue_per_customer
FROM rev r
JOIN sizes s USING (cohort_month)
ORDER BY r.cohort_month, r.month_offset;

-- name: visitor_retention_matrix
-- Activity (any event) retention of users by first-seen month. Same left-censoring caveat.
WITH act AS (
    SELECT DISTINCT user_id, date_trunc('month', event_ts)::date AS month
    FROM mart.fact_events
),
joined AS (
    SELECT c.first_seen_month,
           ((extract(year FROM a.month) - extract(year FROM c.first_seen_month)) * 12
             + extract(month FROM a.month) - extract(month FROM c.first_seen_month))::int AS month_offset,
           a.user_id
    FROM act a
    JOIN mart.dim_customer c USING (user_id)
),
sizes AS (SELECT first_seen_month, count(*) AS cohort_size FROM mart.dim_customer GROUP BY 1)
SELECT j.first_seen_month, j.month_offset, s.cohort_size,
       count(*)                                    AS active_users,
       round(100.0 * count(*) / s.cohort_size, 2)  AS retention_pct
FROM joined j
JOIN sizes s USING (first_seen_month)
GROUP BY j.first_seen_month, j.month_offset, s.cohort_size
ORDER BY j.first_seen_month, j.month_offset;
