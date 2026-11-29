-- Build the cleaned analytical model from raw.events.
-- Nothing is deleted: every raw row survives in stg.events with explicit dq_* flags,
-- and the marts are built only from rows where is_valid = true.
-- All timestamps are UTC, stored as `timestamp` (no time zone) so month/day
-- boundaries do not depend on the client's TimeZone setting.
-- Observation window: [2019-10-01 00:00, 2020-03-01 00:00) UTC.

-- name: stg_events
DROP TABLE IF EXISTS stg.events CASCADE;
CREATE TABLE stg.events AS
WITH typed AS (
    SELECT
        r.raw_id AS event_id,
        r.source_file,
        CASE WHEN r.event_time ~ '^\d{4}-\d{2}-\d{2} \d{2}:\d{2}:\d{2} UTC$'
              AND pg_input_is_valid(replace(r.event_time, ' UTC', ''), 'timestamp')
             THEN replace(r.event_time, ' UTC', '')::timestamp END                 AS event_ts,
        r.event_type,
        CASE WHEN pg_input_is_valid(r.product_id, 'bigint') THEN r.product_id::bigint END   AS product_id,
        CASE WHEN pg_input_is_valid(r.category_id, 'bigint') THEN r.category_id::bigint END AS category_id,
        NULLIF(btrim(r.category_code), '')                                              AS category_code,
        NULLIF(btrim(r.brand), '')                                                      AS brand,
        CASE WHEN pg_input_is_valid(r.price, 'numeric') THEN r.price::numeric(12, 2) END    AS price,
        CASE WHEN pg_input_is_valid(r.user_id, 'bigint') THEN r.user_id::bigint END         AS user_id,
        NULLIF(btrim(r.user_session), '')                                               AS session_id,
        -- identical in all 9 source columns to an earlier row (same second, product, price, session)
        row_number() OVER (
            PARTITION BY r.event_time, r.event_type, r.product_id, r.category_id, r.category_code,
                         r.brand, r.price, r.user_id, r.user_session
            ORDER BY r.raw_id) > 1                                                      AS dq_exact_duplicate
    FROM raw.events r
),
flagged AS (
    SELECT
        t.*,
        t.event_ts IS NULL
            OR t.event_ts < '2019-10-01' OR t.event_ts >= '2020-03-01'                  AS dq_invalid_ts,
        t.event_type IS NULL
            OR t.event_type NOT IN ('view', 'cart', 'remove_from_cart', 'purchase')     AS dq_invalid_event_type,
        t.user_id IS NULL OR t.user_id <= 0                                             AS dq_invalid_user,
        t.product_id IS NULL OR t.product_id <= 0                                       AS dq_invalid_product,
        t.price IS NULL OR t.price < 0                                                  AS dq_invalid_price,
        -- informational only: kept as valid (possible free samples / missing session cookie)
        coalesce(t.price = 0, false)                                                    AS dq_zero_price,
        t.session_id IS NULL                                                            AS dq_missing_session
    FROM typed t
)
SELECT
    f.*,
    NOT (f.dq_exact_duplicate OR f.dq_invalid_ts OR f.dq_invalid_event_type
         OR f.dq_invalid_user OR f.dq_invalid_product OR f.dq_invalid_price)            AS is_valid
FROM flagged f;

-- name: fact_events
DROP TABLE IF EXISTS mart.fact_events CASCADE;
CREATE TABLE mart.fact_events AS
SELECT event_id, event_ts, event_ts::date AS event_date, event_type,
       product_id, category_id, brand, price, user_id, session_id
FROM stg.events
WHERE is_valid;
ALTER TABLE mart.fact_events ADD PRIMARY KEY (event_id);
CREATE INDEX ON mart.fact_events (user_id, event_ts);

-- name: fact_order_items
-- The source has no order ID. Its documentation says a session's purchase events form one
-- order, but some session IDs persist for days, so a session is split into a new order
-- whenever consecutive purchase events are more than 30 minutes apart.
-- One purchase event = one order line; quantity is not recorded (assumed 1).
DROP TABLE IF EXISTS mart.fact_order_items CASCADE;
CREATE TABLE mart.fact_order_items AS
WITH lines AS (
    SELECT event_id, user_id, session_id, product_id, category_id, brand, price, event_ts,
           lag(event_ts) OVER (PARTITION BY user_id, session_id ORDER BY event_ts, event_id) AS prev_ts
    FROM mart.fact_events
    WHERE event_type = 'purchase'
),
split AS (
    SELECT *,
           sum(CASE WHEN prev_ts IS NULL OR event_ts - prev_ts > interval '30 minutes' THEN 1 ELSE 0 END)
               OVER (PARTITION BY user_id, session_id ORDER BY event_ts, event_id) AS order_in_session
    FROM lines
),
keyed AS (
    SELECT *, min(event_ts) OVER (PARTITION BY user_id, session_id, order_in_session) AS order_ts
    FROM split
)
SELECT dense_rank() OVER (ORDER BY order_ts, user_id, session_id, order_in_session) AS order_id,
       event_id AS order_item_id,
       user_id, session_id, order_ts, event_ts AS item_ts,
       product_id, category_id, brand,
       price AS item_value
FROM keyed;
ALTER TABLE mart.fact_order_items ADD PRIMARY KEY (order_item_id);
CREATE INDEX ON mart.fact_order_items (order_id);

-- name: fact_orders
DROP TABLE IF EXISTS mart.fact_orders CASCADE;
CREATE TABLE mart.fact_orders AS
WITH o AS (
    SELECT order_id, user_id, session_id,
           min(order_ts)              AS order_ts,
           count(*)                   AS n_items,
           count(DISTINCT product_id) AS n_products,
           sum(item_value)            AS order_value
    FROM mart.fact_order_items
    GROUP BY order_id, user_id, session_id
)
SELECT o.order_id, o.user_id, o.session_id, o.order_ts,
       o.order_ts::date                          AS order_date,
       date_trunc('month', o.order_ts)::date     AS order_month,
       o.n_items, o.n_products, o.order_value,
       row_number() OVER w                       AS customer_order_seq,
       lag(o.order_ts) OVER w                    AS prev_order_ts
FROM o
WINDOW w AS (PARTITION BY o.user_id ORDER BY o.order_ts, o.order_id);
ALTER TABLE mart.fact_orders ADD PRIMARY KEY (order_id);
CREATE INDEX ON mart.fact_orders (user_id, order_ts);

-- name: dim_customer
-- One row per observed user_id. is_customer = placed at least one valid order.
-- "First seen" / "first order" are first *observed* in the window (left-censored at 2019-10-01).
DROP TABLE IF EXISTS mart.dim_customer CASCADE;
CREATE TABLE mart.dim_customer AS
WITH seen AS (
    SELECT user_id,
           min(event_ts)                                    AS first_seen_ts,
           max(event_ts)                                    AS last_seen_ts,
           count(DISTINCT session_id)                       AS n_sessions,
           count(*) FILTER (WHERE event_type = 'view')      AS n_view_events,
           count(*) FILTER (WHERE event_type = 'cart')      AS n_cart_events
    FROM mart.fact_events
    GROUP BY user_id
),
ord AS (
    SELECT user_id,
           count(*)                                                   AS n_orders,
           sum(order_value)                                           AS total_revenue,
           min(order_ts)                                              AS first_order_ts,
           max(order_ts)                                              AS last_order_ts,
           max(order_value) FILTER (WHERE customer_order_seq = 1)     AS first_order_value,
           max(n_items) FILTER (WHERE customer_order_seq = 1)         AS first_order_items,
           max(order_ts) FILTER (WHERE customer_order_seq = 2)        AS second_order_ts
    FROM mart.fact_orders
    GROUP BY user_id
)
SELECT s.user_id,
       s.first_seen_ts,
       date_trunc('month', s.first_seen_ts)::date                     AS first_seen_month,
       s.last_seen_ts, s.n_sessions, s.n_view_events, s.n_cart_events,
       o.user_id IS NOT NULL                                          AS is_customer,
       o.first_order_ts,
       date_trunc('month', o.first_order_ts)::date                    AS cohort_month,
       o.second_order_ts,
       o.last_order_ts,
       coalesce(o.n_orders, 0)                                        AS n_orders,
       coalesce(o.total_revenue, 0)                                   AS total_revenue,
       o.first_order_value,
       o.first_order_items,
       extract(epoch FROM timestamp '2020-03-01' - o.last_order_ts) / 86400.0 AS recency_days
FROM seen s
LEFT JOIN ord o USING (user_id);
ALTER TABLE mart.dim_customer ADD PRIMARY KEY (user_id);

-- name: dim_product
-- Latest observed attributes per product (category/brand/price change over time; the
-- fact tables keep the value at event time).
DROP TABLE IF EXISTS mart.dim_product CASCADE;
CREATE TABLE mart.dim_product AS
WITH latest AS (
    SELECT DISTINCT ON (product_id) product_id, category_id, brand, price AS latest_price
    FROM mart.fact_events
    ORDER BY product_id, event_ts DESC, event_id DESC
),
codes AS (
    SELECT DISTINCT ON (product_id) product_id, category_code
    FROM stg.events
    WHERE is_valid AND category_code IS NOT NULL
    ORDER BY product_id, event_ts DESC, event_id DESC
),
activity AS (
    SELECT product_id,
           min(event_ts)                                         AS first_seen_ts,
           count(*) FILTER (WHERE event_type = 'view')           AS n_views,
           count(*) FILTER (WHERE event_type = 'cart')           AS n_carts,
           count(*) FILTER (WHERE event_type = 'purchase')       AS n_purchases,
           min(price)                                            AS min_price,
           max(price)                                            AS max_price
    FROM mart.fact_events
    GROUP BY product_id
)
SELECT l.product_id, l.category_id, c.category_code, l.brand, l.latest_price,
       a.min_price, a.max_price, a.first_seen_ts, a.n_views, a.n_carts, a.n_purchases
FROM latest l
JOIN activity a USING (product_id)
LEFT JOIN codes c USING (product_id);
ALTER TABLE mart.dim_product ADD PRIMARY KEY (product_id);

-- name: dim_date
DROP TABLE IF EXISTS mart.dim_date CASCADE;
CREATE TABLE mart.dim_date AS
SELECT d::date                                AS date,
       date_trunc('month', d)::date           AS month_start,
       to_char(d, 'YYYY-MM')                  AS year_month,
       extract(isoyear FROM d)::int           AS iso_year,
       extract(week FROM d)::int              AS iso_week,
       extract(isodow FROM d)::int            AS iso_dow,      -- 1 = Monday
       to_char(d, 'Dy')                       AS dow_name,
       extract(isodow FROM d) IN (6, 7)       AS is_weekend
FROM generate_series(date '2019-10-01', date '2020-02-29', interval '1 day') AS d;
ALTER TABLE mart.dim_date ADD PRIMARY KEY (date);

-- name: agg_daily_funnel
-- Daily pre-aggregate for the dashboard (fact_events is too large to export).
DROP TABLE IF EXISTS mart.agg_daily_funnel CASCADE;
CREATE TABLE mart.agg_daily_funnel AS
WITH s AS (
    SELECT event_date, user_id, session_id,
           bool_or(event_type = 'view')     AS has_view,
           bool_or(event_type = 'cart')     AS has_cart,
           bool_or(event_type = 'purchase') AS has_purchase
    FROM mart.fact_events
    WHERE session_id IS NOT NULL
    GROUP BY event_date, user_id, session_id
),
sess AS (
    SELECT event_date,
           count(*)                                               AS sessions,
           count(*) FILTER (WHERE has_view)                       AS sessions_view,
           count(*) FILTER (WHERE has_view AND has_cart)          AS sessions_view_cart,
           count(*) FILTER (WHERE has_view AND has_cart AND has_purchase) AS sessions_view_cart_purchase,
           count(*) FILTER (WHERE has_purchase)                   AS sessions_purchase
    FROM s GROUP BY event_date
),
ord AS (
    SELECT order_date, count(*) AS orders, sum(order_value) AS revenue, count(DISTINCT user_id) AS purchasers
    FROM mart.fact_orders GROUP BY order_date
)
SELECT sess.*, coalesce(ord.orders, 0) AS orders, coalesce(ord.revenue, 0) AS revenue,
       coalesce(ord.purchasers, 0) AS purchasers
FROM sess
LEFT JOIN ord ON ord.order_date = sess.event_date
ORDER BY sess.event_date;

-- name: analyze_marts
ANALYZE mart.fact_events;
ANALYZE mart.fact_order_items;
ANALYZE mart.fact_orders;
ANALYZE mart.dim_customer;
ANALYZE mart.dim_product;
