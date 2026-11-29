-- Data-quality profile of the raw load and integrity checks on the cleaned model.
-- Read-only; run via `python src/data_cleaning.py --step quality` -> outputs/data_quality.json

-- name: table_row_counts
SELECT 'raw.events' AS table_name, count(*) AS row_count FROM raw.events
UNION ALL SELECT 'stg.events',            count(*) FROM stg.events
UNION ALL SELECT 'mart.fact_events',      count(*) FROM mart.fact_events
UNION ALL SELECT 'mart.fact_order_items', count(*) FROM mart.fact_order_items
UNION ALL SELECT 'mart.fact_orders',      count(*) FROM mart.fact_orders
UNION ALL SELECT 'mart.dim_customer',     count(*) FROM mart.dim_customer
UNION ALL SELECT 'mart.dim_product',      count(*) FROM mart.dim_product
UNION ALL SELECT 'mart.dim_date',         count(*) FROM mart.dim_date;

-- name: schema_columns
SELECT table_schema || '.' || table_name AS table_name, column_name, data_type
FROM information_schema.columns
WHERE table_schema IN ('raw', 'mart')
ORDER BY table_schema, table_name, ordinal_position;

-- name: row_reconciliation_by_file
SELECT source_file,
       count(*)                                  AS raw_rows,
       count(*) FILTER (WHERE is_valid)          AS valid_rows,
       count(*) FILTER (WHERE NOT is_valid)      AS excluded_rows,
       round(100.0 * count(*) FILTER (WHERE NOT is_valid) / count(*), 3) AS excluded_pct,
       min(event_ts)                             AS min_event_ts,
       max(event_ts)                             AS max_event_ts
FROM stg.events
GROUP BY source_file
ORDER BY min(event_ts);

-- name: flag_summary_by_event_type
SELECT coalesce(event_type, 'ALL')                          AS event_type,
       count(*)                                             AS raw_rows,
       count(*) FILTER (WHERE dq_exact_duplicate)           AS exact_duplicates,
       count(*) FILTER (WHERE dq_invalid_ts)                AS invalid_or_out_of_window_ts,
       count(*) FILTER (WHERE dq_invalid_event_type)        AS invalid_event_type,
       count(*) FILTER (WHERE dq_invalid_user)              AS invalid_user_id,
       count(*) FILTER (WHERE dq_invalid_product)           AS invalid_product_id,
       count(*) FILTER (WHERE dq_invalid_price)             AS negative_or_missing_price,
       count(*) FILTER (WHERE dq_zero_price)                AS zero_price_kept,
       count(*) FILTER (WHERE dq_missing_session)           AS missing_session_kept,
       count(*) FILTER (WHERE is_valid)                     AS valid_rows,
       count(*) FILTER (WHERE NOT is_valid)                 AS excluded_rows
FROM stg.events
GROUP BY GROUPING SETS ((event_type), ())
ORDER BY raw_rows DESC;

-- name: missing_values
SELECT count(*)                                          AS rows,
       count(*) - count(event_ts)                        AS event_ts_null,
       count(*) - count(event_type)                      AS event_type_null,
       count(*) - count(product_id)                      AS product_id_null,
       count(*) - count(category_id)                     AS category_id_null,
       count(*) - count(category_code)                   AS category_code_null,
       round(100.0 * (count(*) - count(category_code)) / count(*), 2) AS category_code_null_pct,
       count(*) - count(brand)                           AS brand_null,
       round(100.0 * (count(*) - count(brand)) / count(*), 2)         AS brand_null_pct,
       count(*) - count(price)                           AS price_null,
       count(*) - count(user_id)                         AS user_id_null,
       count(*) - count(session_id)                      AS session_id_null
FROM stg.events;

-- name: price_distribution_valid
SELECT event_type,
       count(*)                                                        AS rows,
       min(price)                                                      AS min_price,
       percentile_cont(0.25)  WITHIN GROUP (ORDER BY price)            AS p25,
       percentile_cont(0.50)  WITHIN GROUP (ORDER BY price)            AS p50,
       percentile_cont(0.75)  WITHIN GROUP (ORDER BY price)            AS p75,
       percentile_cont(0.99)  WITHIN GROUP (ORDER BY price)            AS p99,
       percentile_cont(0.999) WITHIN GROUP (ORDER BY price)            AS p999,
       max(price)                                                      AS max_price
FROM mart.fact_events
GROUP BY event_type
ORDER BY rows DESC;

-- name: order_value_distribution
WITH q AS (
    SELECT percentile_cont(0.25) WITHIN GROUP (ORDER BY order_value) AS q1,
           percentile_cont(0.75) WITHIN GROUP (ORDER BY order_value) AS q3
    FROM mart.fact_orders
)
SELECT count(*)                                                                AS orders,
       min(order_value)                                                        AS min_value,
       percentile_cont(0.50)  WITHIN GROUP (ORDER BY order_value)              AS p50,
       percentile_cont(0.90)  WITHIN GROUP (ORDER BY order_value)              AS p90,
       percentile_cont(0.99)  WITHIN GROUP (ORDER BY order_value)              AS p99,
       percentile_cont(0.999) WITHIN GROUP (ORDER BY order_value)              AS p999,
       max(order_value)                                                        AS max_value,
       max(q.q3 + 1.5 * (q.q3 - q.q1))                                         AS iqr_upper_fence,
       count(*) FILTER (WHERE order_value > q.q3 + 1.5 * (q.q3 - q.q1))        AS orders_above_iqr_fence,
       count(*) FILTER (WHERE order_value > q.q3 + 3.0 * (q.q3 - q.q1))        AS orders_above_3iqr,
       round(100.0 * sum(order_value) FILTER (WHERE order_value > q.q3 + 1.5 * (q.q3 - q.q1))
             / sum(order_value), 2)                                            AS revenue_pct_above_iqr_fence,
       percentile_cont(0.50) WITHIN GROUP (ORDER BY n_items)                   AS items_p50,
       percentile_cont(0.99) WITHIN GROUP (ORDER BY n_items)                   AS items_p99,
       max(n_items)                                                            AS items_max
FROM mart.fact_orders CROSS JOIN q;

-- name: aov_outlier_sensitivity
-- Outlier orders are kept in every metric; this shows how much they move AOV.
WITH p AS (SELECT percentile_cont(0.999) WITHIN GROUP (ORDER BY order_value) AS p999 FROM mart.fact_orders)
SELECT round(avg(order_value), 2)                                             AS aov_all_orders,
       round(avg(order_value) FILTER (WHERE order_value <= p.p999), 2)        AS aov_excl_top_0_1pct,
       count(*) FILTER (WHERE order_value > p.p999)                           AS orders_above_p999,
       round((percentile_cont(0.5) WITHIN GROUP (ORDER BY order_value))::numeric, 2) AS median_order_value
FROM mart.fact_orders CROSS JOIN p
GROUP BY p.p999;

-- name: order_definition_sensitivity
-- Order counts under three possible order definitions (the model uses the 30-minute split).
WITH p AS (SELECT user_id, session_id, event_ts FROM mart.fact_events WHERE event_type = 'purchase'),
by_session AS (SELECT user_id, count(DISTINCT session_id) AS n FROM p GROUP BY user_id)
SELECT (SELECT count(*) FROM (SELECT DISTINCT user_id, session_id FROM p) a)            AS orders_if_one_per_session,
       (SELECT count(*) FROM (SELECT DISTINCT user_id, session_id, event_ts FROM p) b)  AS orders_if_one_per_timestamp,
       (SELECT count(*) FROM mart.fact_orders)                                         AS orders_30min_split_used,
       (SELECT round(100.0 * count(*) FILTER (WHERE n >= 2) / count(*), 2) FROM by_session) AS repeat_rate_pct_if_one_per_session,
       (SELECT round(100.0 * count(*) FILTER (WHERE n_orders >= 2) / count(*), 2)
          FROM mart.dim_customer WHERE is_customer)                                    AS repeat_rate_pct_used;

-- name: duplicate_purchase_sensitivity
-- Exact-duplicate purchase rows are excluded; this is the GMV they would add back.
SELECT count(*)                                                    AS duplicate_purchase_rows,
       sum(price)                                                  AS duplicate_purchase_value,
       (SELECT sum(order_value) FROM mart.fact_orders)             AS gmv_used,
       round(100.0 * sum(price) / (SELECT sum(order_value) FROM mart.fact_orders), 3) AS pct_of_gmv
FROM stg.events
WHERE event_type = 'purchase' AND dq_exact_duplicate AND NOT dq_invalid_price;

-- name: excluded_negative_price_purchases
SELECT count(*) AS rows, sum(price) AS total_price, count(DISTINCT session_id) AS sessions,
       count(DISTINCT product_id) AS products
FROM stg.events
WHERE event_type = 'purchase' AND dq_invalid_price;

-- name: model_integrity_checks
SELECT
    (SELECT count(*) FROM mart.fact_order_items i LEFT JOIN mart.fact_orders o USING (order_id)
      WHERE o.order_id IS NULL)                                                        AS orphan_order_items,
    (SELECT count(*) FROM mart.fact_orders o LEFT JOIN mart.dim_customer c USING (user_id)
      WHERE c.user_id IS NULL)                                                         AS orders_without_customer,
    (SELECT count(*) FROM mart.fact_events e LEFT JOIN mart.dim_product p USING (product_id)
      WHERE p.product_id IS NULL)                                                      AS events_without_product,
    (SELECT sum(item_value) FROM mart.fact_order_items)
        = (SELECT sum(order_value) FROM mart.fact_orders)                              AS revenue_reconciles,
    (SELECT count(*) FROM mart.fact_events WHERE event_type = 'purchase')
        = (SELECT count(*) FROM mart.fact_order_items)                                 AS purchase_lines_reconcile,
    (SELECT count(*) FROM mart.dim_customer WHERE is_customer)
        = (SELECT count(DISTINCT user_id) FROM mart.fact_orders)                       AS customers_reconcile,
    (SELECT count(*) FROM stg.events WHERE is_valid)
        = (SELECT count(*) FROM mart.fact_events)                                      AS valid_events_reconcile,
    (SELECT count(*) FROM mart.fact_orders WHERE order_value < 0)                      AS negative_value_orders,
    (SELECT count(*) FROM (SELECT session_id FROM mart.fact_events WHERE session_id IS NOT NULL
                           GROUP BY session_id HAVING count(DISTINCT user_id) > 1) s)  AS sessions_shared_by_users;

-- name: funnel_consistency
-- How often a purchaser skipped a logged view/cart (e.g. bought straight from a saved cart).
WITH u AS (
    SELECT user_id,
           min(event_ts) FILTER (WHERE event_type = 'view')     AS first_view,
           min(event_ts) FILTER (WHERE event_type = 'cart')     AS first_cart,
           min(event_ts) FILTER (WHERE event_type = 'purchase') AS first_purchase
    FROM mart.fact_events
    GROUP BY user_id
)
SELECT count(*) FILTER (WHERE first_purchase IS NOT NULL)                              AS purchasers,
       count(*) FILTER (WHERE first_purchase IS NOT NULL AND first_view IS NULL)       AS purchasers_never_viewed,
       count(*) FILTER (WHERE first_purchase IS NOT NULL AND first_cart IS NULL)       AS purchasers_never_carted,
       count(*) FILTER (WHERE first_purchase IS NOT NULL AND first_cart > first_purchase) AS first_cart_after_first_purchase,
       count(*) FILTER (WHERE first_cart IS NOT NULL AND first_view IS NULL)           AS carters_never_viewed
FROM u;

-- name: first_seen_by_month
-- Left-censoring check: October "first seen" users include everyone active before the window.
SELECT first_seen_month, count(*) AS users, count(*) FILTER (WHERE is_customer) AS of_which_customers
FROM mart.dim_customer
GROUP BY first_seen_month
ORDER BY first_seen_month;

-- name: column_profile
-- Distinct counts over all raw rows (before exclusions).
SELECT count(DISTINCT product_id)    AS products,
       count(DISTINCT category_id)   AS category_ids,
       count(DISTINCT category_code) AS category_codes,
       count(DISTINCT brand)         AS brands,
       count(DISTINCT user_id)       AS users
FROM stg.events;

-- name: product_attribute_drift
-- Products whose category / brand / price differ across events (why the facts keep event-time values).
SELECT count(*)                                                     AS products,
       count(*) FILTER (WHERE n_category > 1)                       AS products_multi_category,
       count(*) FILTER (WHERE n_brand > 1)                          AS products_multi_brand,
       count(*) FILTER (WHERE n_price > 1)                          AS products_multi_price,
       round(100.0 * count(*) FILTER (WHERE n_price > 1) / count(*), 2) AS products_multi_price_pct
FROM (SELECT product_id, count(DISTINCT category_id) AS n_category, count(DISTINCT brand) AS n_brand,
             count(DISTINCT price) AS n_price
      FROM stg.events GROUP BY product_id) p;

-- name: purchase_session_checkouts
-- Basis for the order definition: how many purchase sessions contain a single checkout
-- timestamp, and how many contain purchases a day or more apart.
SELECT count(*)                                                        AS purchase_sessions,
       count(*) FILTER (WHERE n_ts = 1)                                AS single_timestamp_sessions,
       round(100.0 * count(*) FILTER (WHERE n_ts = 1) / count(*), 2)   AS single_timestamp_pct,
       count(*) FILTER (WHERE span >= interval '1 day')                AS sessions_spanning_1d_plus
FROM (SELECT user_id, session_id, count(DISTINCT event_ts) AS n_ts, max(event_ts) - min(event_ts) AS span
      FROM mart.fact_events WHERE event_type = 'purchase'
      GROUP BY user_id, session_id) s;
