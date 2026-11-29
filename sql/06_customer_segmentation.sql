-- Rule-based RFM segmentation of customers as of the window end (2020-03-01 00:00 UTC).
-- R = days since last order, F = orders in window, M = total spend in window.
-- Rules are deliberately simple and readable; M uses quartiles, R and F use fixed cut-offs
-- because most customers have F = 1 (see 05#repeat_summary), which makes F quantiles degenerate.

-- name: build_customer_rfm
DROP TABLE IF EXISTS mart.customer_rfm CASCADE;
CREATE TABLE mart.customer_rfm AS
WITH base AS (
    SELECT user_id, cohort_month, recency_days, n_orders AS frequency, total_revenue AS monetary
    FROM mart.dim_customer
    WHERE is_customer
),
m AS (
    SELECT percentile_cont(0.25) WITHIN GROUP (ORDER BY monetary) AS m_q1,
           percentile_cont(0.50) WITHIN GROUP (ORDER BY monetary) AS m_q2,
           percentile_cont(0.75) WITHIN GROUP (ORDER BY monetary) AS m_q3
    FROM base
)
SELECT b.user_id, b.cohort_month, b.recency_days, b.frequency, b.monetary,
       CASE WHEN b.recency_days <= 30 THEN 4 WHEN b.recency_days <= 60 THEN 3
            WHEN b.recency_days <= 90 THEN 2 ELSE 1 END                          AS r_score,
       CASE WHEN b.frequency >= 4 THEN 4 ELSE b.frequency END                  AS f_score,
       CASE WHEN b.monetary > m.m_q3 THEN 4 WHEN b.monetary > m.m_q2 THEN 3
            WHEN b.monetary > m.m_q1 THEN 2 ELSE 1 END                          AS m_score,
       CASE WHEN b.frequency >= 3 AND b.recency_days <= 30 THEN '1 Champions'
            WHEN b.frequency >= 2 AND b.recency_days <= 60 THEN '2 Active repeaters'
            WHEN b.frequency >= 2                         THEN '3 At-risk repeaters'
            WHEN b.recency_days <= 30                     THEN '4 Recent one-timers'
            WHEN b.recency_days <= 90                     THEN '5 Lapsing one-timers'
            ELSE                                               '6 Dormant one-timers' END AS rfm_segment
FROM base b CROSS JOIN m;
ALTER TABLE mart.customer_rfm ADD PRIMARY KEY (user_id);

-- name: rfm_segment_definitions
SELECT * FROM (VALUES
    ('1 Champions',          'F >= 3 and last order <= 30 days ago'),
    ('2 Active repeaters',   'F >= 2 and last order <= 60 days ago (not Champions)'),
    ('3 At-risk repeaters',  'F >= 2 and last order > 60 days ago'),
    ('4 Recent one-timers',  'F = 1 and order <= 30 days ago'),
    ('5 Lapsing one-timers', 'F = 1 and order 31-90 days ago'),
    ('6 Dormant one-timers', 'F = 1 and order > 90 days ago')
) AS t(rfm_segment, rule);

-- name: rfm_segment_summary
SELECT rfm_segment,
       count(*)                                                                 AS customers,
       round(100.0 * count(*) / sum(count(*)) OVER (), 2)                       AS customers_pct,
       sum(monetary)                                                            AS revenue,
       round(100.0 * sum(monetary) / sum(sum(monetary)) OVER (), 2)             AS revenue_pct,
       round(avg(frequency), 2)                                                 AS avg_orders,
       round(sum(monetary) / sum(frequency), 2)                                 AS aov,
       round(avg(monetary), 2)                                                  AS revenue_per_customer,
       round(avg(recency_days)::numeric, 1)                                     AS avg_recency_days
FROM mart.customer_rfm
GROUP BY rfm_segment
ORDER BY rfm_segment;

-- name: value_tier_summary
-- Customers split by quartile of total spend (m_score 4 = top 25%).
SELECT m_score,
       min(monetary)                                                            AS min_spend,
       max(monetary)                                                            AS max_spend,
       count(*)                                                                 AS customers,
       round(100.0 * sum(monetary) / sum(sum(monetary)) OVER (), 2)             AS revenue_pct,
       round(avg(frequency), 2)                                                 AS avg_orders,
       round(100.0 * count(*) FILTER (WHERE frequency >= 2) / count(*), 2)      AS repeat_rate_pct,
       round(sum(monetary) / sum(frequency), 2)                                 AS aov
FROM mart.customer_rfm
GROUP BY m_score
ORDER BY m_score DESC;

-- name: frequency_recency_grid
SELECT f_score, r_score, count(*) AS customers, sum(monetary) AS revenue
FROM mart.customer_rfm
GROUP BY f_score, r_score
ORDER BY f_score DESC, r_score DESC;

-- name: activity_status
-- Active = ordered in the last 30 days of the window; inactive otherwise.
SELECT CASE WHEN recency_days <= 30 THEN 'active (ordered in last 30d)' ELSE 'inactive (no order in last 30d)' END AS status,
       count(*)                                                                 AS customers,
       round(100.0 * count(*) / sum(count(*)) OVER (), 2)                       AS customers_pct,
       round(100.0 * sum(monetary) / sum(sum(monetary)) OVER (), 2)             AS revenue_pct
FROM mart.customer_rfm
GROUP BY 1
ORDER BY 1;
