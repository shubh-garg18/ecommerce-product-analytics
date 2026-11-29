-- Behavioural funnel: view -> cart -> purchase. The source has no checkout event, so the
-- funnel has three stages; none are invented.
-- Stage membership is nested: a unit reaches "cart" only if it also viewed, and
-- "purchase" only if it also viewed and carted, within the same unit of analysis.

-- name: build_session_flags
DROP TABLE IF EXISTS mart.session_funnel CASCADE;
CREATE TABLE mart.session_funnel AS
SELECT user_id, session_id,
       min(event_ts)                       AS session_start,
       bool_or(event_type = 'view')        AS has_view,
       bool_or(event_type = 'cart')        AS has_cart,
       bool_or(event_type = 'purchase')    AS has_purchase
FROM mart.fact_events
WHERE session_id IS NOT NULL
GROUP BY user_id, session_id;

-- name: funnel_session_stages
WITH agg AS (
    SELECT count(*) FILTER (WHERE has_view)                                AS s1,
           count(*) FILTER (WHERE has_view AND has_cart)                   AS s2,
           count(*) FILTER (WHERE has_view AND has_cart AND has_purchase)  AS s3
    FROM mart.session_funnel
),
stages AS (
    SELECT 1 AS step, 'Viewed a product' AS stage, s1 AS units FROM agg
    UNION ALL SELECT 2, 'Added to cart', s2 FROM agg
    UNION ALL SELECT 3, 'Purchased', s3 FROM agg
)
SELECT step, stage, units AS sessions,
       round(100.0 * units / first_value(units) OVER (ORDER BY step), 2)    AS pct_of_viewing_sessions,
       round(100.0 * units / lag(units) OVER (ORDER BY step), 2)            AS step_conversion_pct,
       lag(units) OVER (ORDER BY step) - units                              AS dropped,
       round(100.0 - 100.0 * units / lag(units) OVER (ORDER BY step), 2)    AS step_drop_off_pct
FROM stages
ORDER BY step;

-- name: funnel_session_summary
SELECT count(*)                                                               AS sessions,
       count(*) FILTER (WHERE has_purchase)                                   AS sessions_with_purchase,
       round(100.0 * count(*) FILTER (WHERE has_purchase) / count(*), 3)      AS session_conversion_rate_pct,
       count(*) FILTER (WHERE has_purchase AND NOT (has_view AND has_cart))   AS purchase_sessions_outside_nested_funnel,
       -- purchases whose view/cart happened in an earlier session (e.g. a saved cart)
       round(100.0 * count(*) FILTER (WHERE has_purchase AND NOT (has_view AND has_cart))
             / count(*) FILTER (WHERE has_purchase), 2)                       AS purchase_sessions_outside_nested_funnel_pct,
       count(*) FILTER (WHERE NOT has_view)                                   AS sessions_without_view
FROM mart.session_funnel;

-- name: funnel_user_stages
-- Whole window (Oct 2019 - Feb 2020), one row per user.
WITH u AS (
    SELECT user_id,
           bool_or(has_view) AS has_view, bool_or(has_cart) AS has_cart, bool_or(has_purchase) AS has_purchase
    FROM (SELECT user_id,
                 event_type = 'view' AS has_view, event_type = 'cart' AS has_cart,
                 event_type = 'purchase' AS has_purchase
          FROM mart.fact_events) e
    GROUP BY user_id
),
agg AS (
    SELECT count(*) FILTER (WHERE has_view)                               AS s1,
           count(*) FILTER (WHERE has_view AND has_cart)                  AS s2,
           count(*) FILTER (WHERE has_view AND has_cart AND has_purchase) AS s3
    FROM u
),
stages AS (
    SELECT 1 AS step, 'Viewed a product' AS stage, s1 AS units FROM agg
    UNION ALL SELECT 2, 'Added to cart', s2 FROM agg
    UNION ALL SELECT 3, 'Purchased', s3 FROM agg
)
SELECT step, stage, units AS users,
       round(100.0 * units / first_value(units) OVER (ORDER BY step), 2)    AS pct_of_viewers,
       round(100.0 * units / lag(units) OVER (ORDER BY step), 2)            AS step_conversion_pct,
       lag(units) OVER (ORDER BY step) - units                              AS dropped,
       round(100.0 - 100.0 * units / lag(units) OVER (ORDER BY step), 2)    AS step_drop_off_pct
FROM stages
ORDER BY step;

-- name: funnel_user_monthly_by_visitor_type
-- Calendar-month user funnel. new = first observed in that month, returning = seen in an
-- earlier month (so October is all "new": no history before the window).
WITH um AS (
    SELECT date_trunc('month', event_ts)::date AS month, user_id,
           bool_or(event_type = 'view')        AS has_view,
           bool_or(event_type = 'cart')        AS has_cart,
           bool_or(event_type = 'purchase')    AS has_purchase
    FROM mart.fact_events
    GROUP BY 1, 2
),
typed AS (
    SELECT um.*,
           CASE WHEN c.first_seen_month = um.month THEN 'new' ELSE 'returning' END AS visitor_type
    FROM um
    JOIN mart.dim_customer c USING (user_id)
),
agg AS (
    SELECT month, visitor_type,
           count(*)                                                               AS active_users,
           count(*) FILTER (WHERE has_view)                                       AS viewers,
           count(*) FILTER (WHERE has_view AND has_cart)                          AS view_cart,
           count(*) FILTER (WHERE has_view AND has_cart AND has_purchase)         AS view_cart_purchase,
           count(*) FILTER (WHERE has_purchase)                                   AS purchasers
    FROM typed
    GROUP BY GROUPING SETS ((month, visitor_type), (month))
)
SELECT month, coalesce(visitor_type, 'all') AS visitor_type,
       active_users, viewers, view_cart, view_cart_purchase, purchasers,
       round(100.0 * view_cart / viewers, 2)                   AS view_to_cart_pct,
       round(100.0 * view_cart_purchase / view_cart, 2)        AS cart_to_purchase_pct,
       round(100.0 * view_cart_purchase / viewers, 2)          AS view_to_purchase_pct,
       round(100.0 * purchasers / active_users, 2)             AS active_user_purchase_rate_pct
FROM agg
ORDER BY month, visitor_type;

-- name: funnel_visitor_type_nov_feb
-- Pooled Nov-Feb (months where "returning" is observable), for the new vs returning comparison.
WITH um AS (
    SELECT date_trunc('month', event_ts)::date AS month, user_id,
           bool_or(event_type = 'view')        AS has_view,
           bool_or(event_type = 'cart')        AS has_cart,
           bool_or(event_type = 'purchase')    AS has_purchase
    FROM mart.fact_events
    WHERE event_ts >= '2019-11-01'
    GROUP BY 1, 2
)
SELECT CASE WHEN c.first_seen_month = um.month THEN 'new' ELSE 'returning' END AS visitor_type,
       count(*) FILTER (WHERE has_view)                                       AS viewer_months,
       count(*) FILTER (WHERE has_view AND has_cart)                          AS view_cart,
       count(*) FILTER (WHERE has_view AND has_cart AND has_purchase)         AS view_cart_purchase,
       round(100.0 * count(*) FILTER (WHERE has_view AND has_cart) / count(*) FILTER (WHERE has_view), 2) AS view_to_cart_pct,
       round(100.0 * count(*) FILTER (WHERE has_view AND has_cart AND has_purchase)
             / count(*) FILTER (WHERE has_view AND has_cart), 2)              AS cart_to_purchase_pct,
       round(100.0 * count(*) FILTER (WHERE has_view AND has_cart AND has_purchase)
             / count(*) FILTER (WHERE has_view), 2)                           AS view_to_purchase_pct
FROM um
JOIN mart.dim_customer c USING (user_id)
GROUP BY 1
ORDER BY 1;

-- name: build_user_product_funnel
-- One row per (user, product) pair: did the user view / cart / remove / purchase it in the window?
DROP TABLE IF EXISTS mart.user_product_funnel CASCADE;
CREATE TABLE mart.user_product_funnel AS
SELECT e.user_id, e.product_id,
       bool_or(e.event_type = 'view')                     AS has_view,
       bool_or(e.event_type = 'cart')                     AS has_cart,
       bool_or(e.event_type = 'remove_from_cart')         AS has_remove,
       bool_or(e.event_type = 'purchase')                 AS has_purchase,
       max(e.price) FILTER (WHERE e.event_type = 'cart')  AS cart_price
FROM mart.fact_events e
GROUP BY e.user_id, e.product_id;

-- name: funnel_by_price_band
-- Analyst-defined bands on the product's latest observed price (dim_product.latest_price).
WITH f AS (
    SELECT CASE WHEN p.latest_price < 2  THEN '1: <2'
                WHEN p.latest_price < 5  THEN '2: 2-5'
                WHEN p.latest_price < 10 THEN '3: 5-10'
                WHEN p.latest_price < 25 THEN '4: 10-25'
                ELSE '5: 25+' END AS price_band,
           u.*
    FROM mart.user_product_funnel u
    JOIN mart.dim_product p USING (product_id)
)
SELECT price_band,
       count(*) FILTER (WHERE has_view)                                      AS viewed_pairs,
       count(*) FILTER (WHERE has_view AND has_cart)                         AS carted_pairs,
       count(*) FILTER (WHERE has_view AND has_cart AND has_purchase)        AS purchased_pairs,
       round(100.0 * count(*) FILTER (WHERE has_view AND has_cart) / count(*) FILTER (WHERE has_view), 2) AS view_to_cart_pct,
       round(100.0 * count(*) FILTER (WHERE has_view AND has_cart AND has_purchase)
             / count(*) FILTER (WHERE has_view AND has_cart), 2)             AS cart_to_purchase_pct,
       round(100.0 * count(*) FILTER (WHERE has_view AND has_cart AND has_purchase)
             / count(*) FILTER (WHERE has_view), 2)                          AS view_to_purchase_pct
FROM f
GROUP BY price_band
ORDER BY price_band;

-- name: funnel_by_category
-- Top 10 categories by number of viewed (user, product) pairs.
WITH f AS (
    SELECT p.category_id, u.*
    FROM mart.user_product_funnel u
    JOIN mart.dim_product p USING (product_id)
),
agg AS (
    SELECT category_id,
           count(*) FILTER (WHERE has_view)                                AS viewed_pairs,
           count(*) FILTER (WHERE has_view AND has_cart)                   AS carted_pairs,
           count(*) FILTER (WHERE has_view AND has_cart AND has_purchase)  AS purchased_pairs
    FROM f
    GROUP BY category_id
)
SELECT category_id, viewed_pairs, carted_pairs, purchased_pairs,
       round(100.0 * carted_pairs / nullif(viewed_pairs, 0), 2)       AS view_to_cart_pct,
       round(100.0 * purchased_pairs / nullif(carted_pairs, 0), 2)    AS cart_to_purchase_pct,
       round(100.0 * purchased_pairs / nullif(viewed_pairs, 0), 2)    AS view_to_purchase_pct
FROM agg
ORDER BY viewed_pairs DESC
LIMIT 10;

-- name: cart_abandonment
-- A carted (user, product) pair is "abandoned" if that user never purchased that product in
-- the window. Abandoned value uses the highest cart-time price seen for the pair.
SELECT count(*) FILTER (WHERE has_cart)                                         AS carted_pairs,
       count(*) FILTER (WHERE has_cart AND has_purchase)                        AS carted_and_purchased,
       count(*) FILTER (WHERE has_cart AND NOT has_purchase)                    AS carted_not_purchased,
       round(100.0 * count(*) FILTER (WHERE has_cart AND NOT has_purchase)
             / count(*) FILTER (WHERE has_cart), 2)                             AS cart_abandonment_pct,
       count(*) FILTER (WHERE has_cart AND has_remove AND NOT has_purchase)     AS abandoned_with_explicit_remove,
       round(100.0 * count(*) FILTER (WHERE has_cart AND has_remove AND NOT has_purchase)
             / count(*) FILTER (WHERE has_cart AND NOT has_purchase), 2)        AS abandoned_with_remove_pct,
       sum(cart_price) FILTER (WHERE has_cart AND NOT has_purchase)             AS abandoned_cart_value,
       (SELECT sum(order_value) FROM mart.fact_orders)                          AS gmv,
       round(sum(cart_price) FILTER (WHERE has_cart AND NOT has_purchase)
             / (SELECT sum(order_value) FROM mart.fact_orders), 2)              AS abandoned_value_to_gmv_ratio
FROM mart.user_product_funnel;
