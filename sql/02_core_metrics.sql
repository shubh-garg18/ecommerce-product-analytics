-- Core business metrics. Revenue = GMV proxy = sum of valid purchase-event prices
-- (quantity is not recorded; one purchase event = one unit; currency not stated by the source).
-- Users = any user_id with a valid event. Customers = users with >= 1 valid order.

-- name: core_totals
WITH c AS (
    SELECT count(*)                                                    AS total_users,
           count(*) FILTER (WHERE is_customer)                         AS total_customers,
           count(*) FILTER (WHERE n_orders >= 2)                       AS repeat_customers,
           count(*) FILTER (WHERE is_customer AND recency_days <= 30)  AS active_customers_last_30d
    FROM mart.dim_customer
),
o AS (
    SELECT count(*)                                                    AS total_orders,
           sum(n_items)                                                AS total_items,
           sum(order_value)                                            AS total_revenue,
           percentile_cont(0.5) WITHIN GROUP (ORDER BY order_value)    AS median_order_value
    FROM mart.fact_orders
),
s AS (
    -- a session is (user_id, session_id): 272 session IDs are shared by more than one user
    SELECT count(DISTINCT (user_id, session_id)) FILTER (WHERE session_id IS NOT NULL) AS total_sessions,
           count(DISTINCT product_id) AS products_seen
    FROM mart.fact_events
)
SELECT c.total_users, s.total_sessions, s.products_seen,
       c.total_customers, o.total_orders, o.total_items, o.total_revenue,
       round(o.total_revenue / o.total_orders, 2)                      AS aov,
       round(o.median_order_value::numeric, 2)                         AS median_order_value,
       round(o.total_orders::numeric / c.total_customers, 3)           AS orders_per_customer,
       round(o.total_items::numeric / o.total_orders, 2)               AS items_per_order,
       round(o.total_revenue / c.total_customers, 2)                   AS revenue_per_customer,
       c.repeat_customers,
       round(100.0 * c.repeat_customers / c.total_customers, 2)        AS repeat_customer_rate_pct,
       round(100.0 * c.total_customers / c.total_users, 2)             AS user_to_customer_pct,
       c.active_customers_last_30d
FROM c, o, s;

-- name: monthly_kpis
-- new = first observed order in this month; returning = first order in an earlier month.
-- October has no "returning" customers by construction (window starts 2019-10-01).
WITH visitors AS (
    SELECT date_trunc('month', event_ts)::date AS month,
           count(DISTINCT user_id)             AS monthly_active_users,
           count(DISTINCT (user_id, session_id)) FILTER (WHERE session_id IS NOT NULL) AS sessions
    FROM mart.fact_events
    GROUP BY 1
),
orders AS (
    SELECT o.order_month                                                         AS month,
           count(*)                                                              AS orders,
           sum(o.order_value)                                                    AS revenue,
           count(DISTINCT o.user_id)                                             AS monthly_active_customers,
           count(DISTINCT o.user_id) FILTER (WHERE c.cohort_month = o.order_month) AS new_customers,
           count(DISTINCT o.user_id) FILTER (WHERE c.cohort_month < o.order_month) AS returning_customers,
           coalesce(sum(o.order_value) FILTER (WHERE c.cohort_month < o.order_month), 0) AS revenue_returning_customers
    FROM mart.fact_orders o
    JOIN mart.dim_customer c USING (user_id)
    GROUP BY 1
)
SELECT v.month, v.monthly_active_users, v.sessions,
       o.monthly_active_customers, o.new_customers, o.returning_customers,
       o.orders, o.revenue,
       round(o.revenue / o.orders, 2)                                              AS aov,
       round(100.0 * o.monthly_active_customers / v.monthly_active_users, 2)       AS user_to_customer_pct,
       round(100.0 * (o.orders - lag(o.orders) OVER w) / lag(o.orders) OVER w, 2)  AS orders_mom_pct,
       round(100.0 * (o.revenue - lag(o.revenue) OVER w) / lag(o.revenue) OVER w, 2) AS revenue_mom_pct,
       round(100.0 * o.revenue_returning_customers / o.revenue, 2)                 AS revenue_from_returning_pct
FROM visitors v
JOIN orders o USING (month)
WINDOW w AS (ORDER BY v.month)
ORDER BY v.month;

-- name: first_vs_repeat_orders
SELECT CASE WHEN customer_order_seq = 1 THEN 'first_order' ELSE 'repeat_order' END     AS order_type,
       count(*)                                                                        AS orders,
       sum(order_value)                                                                AS revenue,
       round(100.0 * count(*) / sum(count(*)) OVER (), 2)                              AS orders_pct,
       round(100.0 * sum(order_value) / sum(sum(order_value)) OVER (), 2)              AS revenue_pct,
       round(avg(order_value), 2)                                                      AS aov,
       round((percentile_cont(0.5) WITHIN GROUP (ORDER BY order_value))::numeric, 2)   AS median_order_value,
       round(avg(n_items), 2)                                                          AS items_per_order
FROM mart.fact_orders
GROUP BY 1
ORDER BY 1;

-- name: category_performance
-- category_id is the category recorded on the purchase event. Names (category_code)
-- exist for only 12 non-cosmetic categories, so most categories are anonymous IDs.
WITH items AS (
    SELECT i.category_id,
           count(*)                    AS items,
           count(DISTINCT i.order_id)  AS orders,
           count(DISTINCT i.user_id)   AS customers,
           sum(i.item_value)           AS revenue
    FROM mart.fact_order_items i
    GROUP BY 1
),
order_level AS (
    SELECT x.category_id, avg(o.order_value) AS aov_of_orders_containing
    FROM (SELECT DISTINCT category_id, order_id FROM mart.fact_order_items) x
    JOIN mart.fact_orders o USING (order_id)
    GROUP BY 1
),
repurchase AS (
    SELECT category_id, count(*) FILTER (WHERE n_orders >= 2) AS customers_repurchasing_category
    FROM (SELECT category_id, user_id, count(DISTINCT order_id) AS n_orders
          FROM mart.fact_order_items GROUP BY 1, 2) u
    GROUP BY 1
),
codes AS (
    SELECT category_id, string_agg(DISTINCT category_code, ', ') AS category_code
    FROM mart.dim_product
    GROUP BY 1
)
SELECT rank() OVER (ORDER BY items.revenue DESC, items.category_id)                    AS revenue_rank,
       items.category_id, codes.category_code,
       items.items, items.orders, items.customers, items.revenue,
       round(100.0 * items.revenue / sum(items.revenue) OVER (), 3)                     AS revenue_share_pct,
       round(100.0 * sum(items.revenue) OVER (ORDER BY items.revenue DESC, items.category_id)
             / sum(items.revenue) OVER (), 3)                                           AS cum_revenue_share_pct,
       round(100.0 * items.orders / (SELECT count(*) FROM mart.fact_orders), 3)        AS pct_of_orders_containing,
       round(items.revenue / items.items, 2)                                           AS avg_item_price,
       round(order_level.aov_of_orders_containing, 2)                                  AS aov_of_orders_containing,
       round(100.0 * repurchase.customers_repurchasing_category / items.customers, 2)  AS category_repurchase_rate_pct
FROM items
JOIN order_level USING (category_id)
JOIN repurchase USING (category_id)
LEFT JOIN codes USING (category_id)
ORDER BY revenue_rank;

-- name: category_concentration
WITH c AS (
    SELECT category_id, sum(item_value) AS revenue,
           sum(sum(item_value)) OVER (ORDER BY sum(item_value) DESC, category_id) AS cum_revenue
    FROM mart.fact_order_items
    GROUP BY category_id
)
SELECT count(*)                                                                    AS categories_with_sales,
       count(*) FILTER (WHERE cum_revenue - revenue < 0.5 * (SELECT sum(revenue) FROM c)) AS categories_for_50pct_revenue,
       count(*) FILTER (WHERE cum_revenue - revenue < 0.8 * (SELECT sum(revenue) FROM c)) AS categories_for_80pct_revenue,
       round(100.0 * sum(revenue) FILTER (WHERE category_id IN
             (SELECT category_id FROM c ORDER BY revenue DESC, category_id LIMIT 10))
             / sum(revenue), 2)                                                    AS top10_category_revenue_pct
FROM c;

-- name: brand_performance
SELECT rank() OVER (ORDER BY sum(item_value) DESC, coalesce(brand, '(unknown)'))       AS revenue_rank,
       coalesce(brand, '(unknown)')                                                     AS brand,
       count(*)                                                                         AS items,
       count(DISTINCT order_id)                                                         AS orders,
       count(DISTINCT user_id)                                                          AS customers,
       sum(item_value)                                                                  AS revenue,
       round(100.0 * sum(item_value) / sum(sum(item_value)) OVER (), 3)                 AS revenue_share_pct,
       round(sum(item_value) / count(*), 2)                                             AS avg_item_price
FROM mart.fact_order_items
GROUP BY coalesce(brand, '(unknown)')
ORDER BY revenue_rank;

-- name: customer_revenue_concentration
WITH r AS (
    SELECT total_revenue,
           row_number() OVER (ORDER BY total_revenue DESC, user_id) AS rn,
           count(*) OVER ()                                         AS n
    FROM mart.dim_customer
    WHERE is_customer
)
SELECT round(100.0 * sum(total_revenue) FILTER (WHERE rn <= ceil(0.01 * n)) / sum(total_revenue), 2) AS top_1pct_customers_revenue_pct,
       round(100.0 * sum(total_revenue) FILTER (WHERE rn <= ceil(0.10 * n)) / sum(total_revenue), 2) AS top_10pct_customers_revenue_pct,
       round(100.0 * sum(total_revenue) FILTER (WHERE rn <= ceil(0.20 * n)) / sum(total_revenue), 2) AS top_20pct_customers_revenue_pct
FROM r;

-- name: daily_orders_profile
WITH d AS (SELECT order_date, count(*) AS orders, sum(order_value) AS revenue
           FROM mart.fact_orders GROUP BY order_date)
SELECT d.order_date, dd.dow_name, d.orders, d.revenue,
       round(d.orders / avg(d.orders) OVER (), 2) AS orders_vs_daily_avg
FROM d JOIN mart.dim_date dd ON dd.date = d.order_date
ORDER BY d.orders DESC
LIMIT 10;
