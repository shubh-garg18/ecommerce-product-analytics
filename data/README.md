# Dataset: eCommerce Events History in Cosmetics Shop

| | |
|---|---|
| **Name** | eCommerce Events History in Cosmetics Shop |
| **Publisher** | REES46 Marketing Platform / Open CDP project; Kaggle uploader `mkechinov` |
| **Source URL** | https://www.kaggle.com/datasets/mkechinov/ecommerce-events-history-in-cosmetics-shop |
| **Licence (as listed on Kaggle)** | "Data files © Original Authors". The raw files are **not** committed to this repo; `src/download_data.py` fetches them. |
| **Downloaded** | 2026-10-21 via the Kaggle API (dataset last updated 2020-03-16) |
| **Archive SHA-256** | `9e6412743b279180e025d0d4491033dc693867ae92a7851264ea2dbbf5568922` |

## What the source is

From the dataset description: *"behavior data for 5 months (Oct 2019 – Feb 2020) from a
medium cosmetics online store. Each row in the file represents an event. All events are
related to products and users."* Four event types are logged: `view`, `cart`,
`remove_from_cart`, `purchase`. The description also states: *"A session can have multiple
purchase events. It's ok, because it's a single order."*

This is a real behavioural clickstream with permanent user IDs, so it supports a true
product funnel, cohorts and repeat-purchase analysis. It is **not** an order-management
extract: there is no order ID, order status, quantity, payment, geography, device or channel.

## Files

| File | Rows (excl. header) | First event (UTC) | Last event (UTC) | SHA-256 |
|---|---:|---|---|---|
| `raw/2019-Oct.csv` | 4,102,283 | 2019-10-01 00:00:00 | 2019-10-31 23:59:54 | `d87b1124a003151592e722996c6295aba2d286626c5db624c49d749877478c23` |
| `raw/2019-Nov.csv` | 4,635,837 | 2019-11-01 00:00:02 | 2019-11-30 23:59:58 | `25b03eea9020a64f97659a4cbce9d801ca81872910ce72348bfa607817539755` |
| `raw/2019-Dec.csv` | 3,533,286 | 2019-12-01 00:00:00 | 2019-12-31 23:59:57 | `ebf98f504e238109efa406d26a26a90e0d467faa938bf96b68e3fea663d2008e` |
| `raw/2020-Jan.csv` | 4,264,752 | 2020-01-01 00:00:00 | 2020-01-31 23:59:58 | `c6d8d6bdcf0b6bccb61a14447afdca08e95683f34f279befb1ac580ddc214853` |
| `raw/2020-Feb.csv` | 4,156,682 | 2020-02-01 00:00:01 | 2020-02-29 23:59:59 | `605c76fd75b01b9b60d1ae5f412d2a774158fdd18e0a95377b3c547a556f1c1b` |
| **Total** | **20,692,840** | 2019-10-01 | 2020-02-29 | |

Hashes are also printed by `python src/download_data.py` after download.

**Date range:** 2019-10-01 00:00:00 to 2020-02-29 23:59:59 UTC (152 days). The analysis
window is `[2019-10-01, 2020-03-01)` UTC.

## Columns

| Column | Type (as loaded) | Description (source) | Observed |
|---|---|---|---|
| `event_time` | timestamp, UTC | "Time when event happened at (in UTC)" | format `YYYY-MM-DD HH:MM:SS UTC`; 0 invalid, 0 outside the window |
| `event_type` | text | `view` / `cart` / `remove_from_cart` / `purchase` | view 9,657,821 · cart 5,768,333 · remove_from_cart 3,979,679 · purchase 1,287,007 |
| `product_id` | bigint | "ID of a product" | 54,571 distinct, 0 missing |
| `category_id` | bigint | "Product's category ID" | 525 distinct, 0 missing; 1,619 products change category over time |
| `category_code` | text | "category taxonomy (code name) if it was possible to make it" | **98.29% missing**; only 12 codes, all non-cosmetic accessories (e.g. `appliances.environment.vacuum`, `stationery.cartrige`) |
| `brand` | text | "Downcased string of brand name. Can be missed." | 273 distinct; 42.32% missing |
| `price` | `numeric(12,2)` | "Float price of a product" | currency **not stated**; 131 negative, 104,157 zero; max 327.78; 76% of products change price over time |
| `user_id` | bigint | "Permanent user ID" | 1,639,358 distinct, 0 missing |
| `user_session` | text (UUID) | "Temporary user's session ID… changed every time user come back… from a long pause" | 4,598 missing; 272 session IDs are shared by more than one user |

## Cleaning decisions

Nothing is deleted. All 20,692,840 rows stay in `stg.events` with `dq_*` flags, and the
analytical marts use only rows with `is_valid = true` (19,583,618 rows, 94.64%). The full
profile is in `outputs/data_quality.json`, produced by `sql/01_data_quality.sql`.

| Issue | Rows | Decision | Why |
|---|---:|---|---|
| Exact duplicate rows (all 9 columns identical) | 1,109,098 | **Excluded** (first copy kept) | Same second, product, price and session: logging duplicates. 991,820 of them are `remove_from_cart`. Distinct-user/session funnel counts are unaffected; the 898 duplicate purchases are 0.056% of GMV (`duplicate_purchase_sensitivity`). |
| Negative price | 131 (126 purchases) | **Excluded** | Not a valid price. The 126 purchase rows total −3,825.42 across 5 products and 112 sessions. |
| Zero price | 104,157 | Kept, flagged | Plausibly free samples or gifts. Only 1 is a purchase. |
| Missing `user_session` | 4,598 (0 purchases) | Kept, flagged | Valid user behaviour; excluded only from session-level funnel counts. |
| Invalid/out-of-window timestamps, invalid IDs, unknown event types | 0 | n/a | Checked with `pg_input_is_valid`, not assumed. |
| Session ID shared by several users | 272 IDs | Sessions keyed by `(user_id, session_id)` | Prevents merging different users' sessions. |
| Large orders (outliers) | 9,225 orders above the IQR fence (99.0); max 1,729.59 / 429 items | Kept | Real purchases. AOV moves only from 40.23 to 39.64 without the top 0.1% (`aov_outlier_sensitivity`); medians reported alongside means. |
| Cancellations / returns | n/a | **Not handled: not in the data** | No order status or return event exists. `remove_from_cart` is a cart action, not a return. Revenue is therefore gross of cancellations and returns. |

### Derived entities (assumptions)

- **Order.** The source has no order ID. Following the source's note, an order is a user's
  purchase events within one session. Because some session IDs persist for days, a session
  is **split into a new order when consecutive purchase events are more than 30 minutes
  apart**. Sensitivity (`order_definition_sensitivity`): one order per session gives
  155,617 orders; one order per distinct purchase timestamp gives 159,382; the 30-minute
  rule used here gives **157,793**. The repeat rate moves from 21.09% to 21.81%.
- **Quantity / revenue.** One purchase event = one order line; quantity is not recorded,
  so revenue (GMV proxy) = sum of purchase-event prices. Currency is unknown.
- **Customer** = a `user_id` with ≥ 1 valid order. **User/visitor** = any `user_id` with a valid event.
- **Cohort** = calendar month (UTC) of a customer's first *observed* order.

## Analytical model (PostgreSQL, schema `mart`)

| Table | Grain | Rows |
|---|---|---:|
| `fact_events` | one valid event | 19,583,618 |
| `fact_order_items` | one purchase event (order line) | 1,285,983 |
| `fact_orders` | one derived order | 157,793 |
| `dim_customer` | one user_id (visitors and customers; `is_customer` flag) | 1,639,358 |
| `dim_product` | one product (latest observed category/brand/price) | 54,566 ⁽²⁾ |
| `dim_date` | one day, 2019-10-01 → 2020-02-29 | 152 |
| `agg_daily_funnel` | one day: session funnel, orders, revenue | 152 |
| `customer_rfm`, `session_funnel`, `user_product_funnel` | analysis tables built by `sql/03` and `sql/06` | n/a |

⁽²⁾ 5 of the 54,571 raw product IDs occur only in excluded rows.

Every timestamp is UTC, stored as `timestamp` without time zone, so month and day
boundaries do not depend on the client's `TimeZone` setting.

## Known limitations

1. **Left-censoring.** The data starts on 2019-10-01, so October "new" customers include
   people who bought before the window. October has 399,664 first-seen users against
   297,859–328,938 in the other months (`first_seen_by_month`). The 2019-10 cohort is
   flagged in every cohort comparison.
2. **Right-censoring.** Later cohorts have less time to repeat. Segment comparisons use
   D30 repeat rate on eligible customers only, meaning first order at least 30 days before window end.
3. **Short window.** Five months, which includes the Nov–Dec holiday season. There is no
   year-over-year comparison and seasonality can't be separated from trend.
4. **No checkout event.** The funnel is view → cart → purchase.
5. **No categories by name.** Most categories are anonymous numeric IDs, so category
   insights are about IDs, not "lipstick vs shampoo".
6. **No geography, device, channel, payment, discount or order status.** Segmentation
   uses behaviour (value, frequency, recency, basket, timing, visitor type) instead.
7. **No quantity and no currency.** Revenue is a GMV proxy in source units.
8. **Hour-of-day** is UTC, and the store's local time zone is not stated, so no time-of-day claims are made.

## Which business questions this data can answer

| # | Question | Supported? | How |
|---|---|---|---|
| 1 | Size of the customer/order base | **Yes** | users, customers, derived orders, GMV proxy |
| 2 | Purchase funnel | **Yes, 3 stages** | real `view`/`cart`/`purchase` events (no checkout stage) |
| 3 | Largest drop-off | **Yes** | session- and user-level nested funnels |
| 4 | Cohort retention | **Yes, with caveats** | 5 monthly cohorts, M0–M4; D7/D30 from second-level timestamps; Oct left-censored |
| 5 | Repeat-purchase rate | **Yes** | within the window, plus D30 on eligible customers |
| 6 | Segments with better retention | **Partly** | behavioural segments only; no geography, channel or device |
| 7 | Category/segment revenue contribution | **Partly** | by category **ID** and brand; names mostly unavailable |
| 8 | Recommendations | **Yes** | only from findings above |
| n/a | Conversion by device/channel/geography, payment mix, cancellations/returns, margin, CAC/LTV | **No** | fields do not exist |
