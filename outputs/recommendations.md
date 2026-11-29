# Business recommendations

Seven recommendations, each built only on a finding in `outputs/metrics.json`. The metric
key or query is given in brackets. Every finding is observational, so every action is
framed as a **test to run**, not a guaranteed lift. "Expected metric impact" names the KPI
that should move and its guardrails. It deliberately quotes no lift number, because none can
be measured from historical data.

Window: Oct 2019 – Feb 2020. Revenue is a GMV proxy in source currency units.

---

## 1. Fix add-to-cart on higher-priced products: it is the biggest leak

**Finding.** The largest drop in the user journey is from viewing to carting: **77.59%** of
1,597,754 product viewers never added anything to cart (`funnel.user_largest_dropoff_pct`).
The leak is shaped by price. View → cart is **30.88%** for products priced under 2 but
**7.92%** for products priced 25+ (`funnel.view_to_cart_pct_price_*`), while cart → purchase
stays between **25.84% and 33.29%** in every band (`sql/03_funnel_analysis.sql#funnel_by_price_band`).
The #2 revenue category (`1487580006300255120`, average item price 92.30) has the lowest
view → cart rate of the ten most-viewed categories, **6.61%** (`funnel.lowest_view_to_cart_category_pct`).

**Why it matters.** Once an expensive item is in the cart it converts almost as well as a
cheap one, so the problem is the decision on the product page, not checkout. That category
alone is 5.54% of GMV (`core.cat_rank2_revenue_share_pct`).

**Action.** Audit product pages for items priced 10+ and for that category, checking the
decision content: reviews and ratings, ingredient/spec detail, size or sample options, and
delivery and returns information. A/B test an enhanced product page for products priced ≥ 10.

**Expected metric impact.** *Primary:* view → cart rate of (user, product) pairs for products
priced ≥ 10. *Secondary:* GMV per viewer. *Guardrails:* cart → purchase rate in the same
bands, page load time, and return rate (not in this dataset; needs production data).

---

## 2. Recover carts across sessions, not only within the session

**Finding.** **74.77%** of carted (user, product) pairs were never purchased in the window
(`funnel.cart_abandonment_pct`). Of those, 57.76% were explicitly removed and the rest were
left in the cart (`funnel.abandoned_with_remove_pct`). Saved carts already work: **31.55%**
of purchase sessions bought without a view and cart in that same session
(`funnel.purchase_sessions_outside_nested_funnel_pct`). Returning visitors convert cart →
purchase at **39.95%** vs **28.5%** for new visitors (+11.45pp, 95% CI 11.11–11.80;
`stats.cart_to_purchase_returning_vs_new`).

**Why it matters.** Coming back to a saved cart is already a proven route to purchase, and
returning visitors convert much better at the cart stage, so bringing cart-holders back
targets the path that already converts.

**Action.** Trigger a cart reminder (email or push) for users who leave items in the cart,
and test send delays (e.g. 24h vs 72h). Make sure carts persist across devices and sessions.

**Expected metric impact.** *Primary:* user-level cart → purchase within 7 days of carting.
*Secondary:* share of purchase sessions from returning visitors. *Guardrails:* unsubscribe /
opt-out rate, and discount cost if an incentive is used.

---

## 3. Time a second-order nudge to the observed repurchase window

**Finding.** Only **14.29%** of customers place a second order within 30 days (`retention.d30_retention_pct`;
D7 is 5.6%), and **78.19%** bought once in the whole window (`repeat.one_time_pct`). Among
customers who did return, the median gap to the second order is **21.86 days**; 25.31% came
back within 7 days and **60.49%** within 30 days (`sql/05_repeat_purchase.sql#time_to_second_order`).
Repeat customers are 21.81% of customers but **49.89%** of GMV
(`repeat.revenue_share_repeat_customers_pct`), and repeat orders are larger: AOV 43.51 vs 38.83
(mean difference 4.68, 95% CI 4.21–5.16; `stats.order_value_repeat_vs_first`).

**Why it matters.** The second order unlocks the most value, and most natural repeats happen
in weeks 1–4, which tells you when a nudge can help.

**Action.** Run a lifecycle message for one-time buyers between day 7 and day 21 after the
first order: replenishment reminders for consumables, and recommendations built from the
first basket. Keep a randomised holdout.

**Expected metric impact.** *Primary:* D30 repeat-purchase rate (same eligible-customer
definition as `sql/04_cohort_retention.sql#cohort_dn_retention`). *Secondary:* revenue per
customer at 60 days. *Guardrails:* unsubscribes, and margin after any discount.

---

## 4. Build broader first baskets: test bundles on the first order

**Finding.** D30 repeat rises with the size of the first basket, from **8.59%** for a 1-item
first order to **19.52%** for 11+ items (`sql/05_repeat_purchase.sql#repeat_by_first_basket_size`).
It also rises with first-order value, from 10.19% (bottom quartile) to 18.75% (top quartile),
+8.56pp with 95% CI 7.92–9.20 (`stats.d30_repeat_q4_vs_q1_first_order_value`). Breadth still
matters at similar value. Below median value, many-item first orders repeat at 14.72% vs 10.57%
for few items; above median value, 18.72% vs 12.82% (`sql/05_repeat_purchase.sql#repeat_by_value_and_basket`).
The category that sells the most items (`1487580007675986893`: 80,135 items at an average of
1.28) has the highest view → cart rate of the most-viewed categories (34.93%), and the orders
containing it average 56.48, against an overall AOV of 40.23 (`core.cat_most_items_*`).

**Why it matters.** Customers who start with a broader basket come back more. Cheap,
high-converting add-on items are natural bundle components.

**Action.** A/B test "complete the routine" add-on recommendations and small bundles at cart,
for first-time buyers only, drawing on low-price, high-conversion categories. A variant
could test a free-shipping threshold.

**Expected metric impact.** *Primary:* D30 repeat rate of first-time buyers, which is causal
here because assignment is randomised. *Secondary:* items per first order, first-order AOV.
*Guardrails:* first-order conversion (bundles can add friction), margin.
**Note:** the finding is an association. Bigger baskets may just mark more committed
customers, which is exactly why this has to be a test, not a rollout.

---

## 5. Win back at-risk repeat buyers before they go dormant

**Finding.** **8,458** customers (7.65%) have ordered two or more times but not in the last
60 days. They hold **13.56%** of GMV and their AOV (42.61) is close to that of active
repeaters (43.39) (`sql/06_customer_segmentation.sql#rfm_segment_summary`). Value is
concentrated: Champions (4.62% of customers) bring 18.62% of GMV, and the top 10% of
customers bring 43.0% (`core.top_10pct_customers_revenue_pct`).

**Why it matters.** These customers have already shown repeat intent, and reactivating them
is cheaper than acquiring new ones.

**Action.** Send a targeted win-back to at-risk repeaters, such as a reminder of items they
bought before, with a randomised holdout. Protect Champions with service or loyalty perks
rather than discounts.

**Expected metric impact.** *Primary:* 30-day reactivation rate of at-risk repeaters vs
holdout. *Secondary:* GMV per targeted customer. *Guardrails:* unsubscribes, discount cost,
and Champions' order frequency.

---

## 6. Give peak-season cohorts their own onboarding

**Finding.** Customers whose first order was in Dec 2019 repeated within 30 days at **10.34%**,
against **14.68%** for the Nov 2019 cohort: −4.34pp, 95% CI 3.74–4.94
(`stats.d30_retention_nov_vs_dec_cohort`). The Dec cohort also has the lowest month-1
retention, 8.52% (`retention.worst_cohort_m1_pct_excl_oct`), and the lowest first-order AOV,
35.72 (`sql/04_cohort_retention.sql#cohort_summary`). Orders fell 21.11% from Nov to Dec
(`core.orders_mom_pct_2019-12`).

**Why it matters.** Customers acquired at peak retain worse. Without a plan for them, much of
the peak's acquisition value leaks away.

**Action.** Build a post-peak onboarding journey for customers acquired in promotion-heavy
periods. Analyse which entry products and offers that cohort bought, and compare their D30
with the next peak's cohort.

**Expected metric impact.** *Primary:* D30 repeat rate of peak-season cohorts. *Secondary:*
cohort revenue per customer at 60 days. *Guardrails:* margin.
**Caveat:** Dec customers' 30-day window falls in January, after the holidays. Five months
of data can't separate cohort quality from seasonality, so confirm year-over-year.

---

## 7. Track new-visitor conversion as its own KPI

**Finding.** From Nov to Feb, new visitors converted view → purchase at **4.71%** against
**16.28%** for returning visitors (`funnel.new_view_to_purchase_pct`, `funnel.returning_view_to_purchase_pct`).
New-visitor view → purchase fell every month: 6.03% (Nov), 4.51% (Dec), 4.29% (Jan), 3.99% (Feb)
(`tables.funnel_user_monthly_by_visitor_type`). Customers who bought within an hour of their
first visit repeated within 30 days at 8.38%, against 16.12% for those who first bought 7+
days after their first visit (`sql/05_repeat_purchase.sql#repeat_by_purchase_timing`).

**Why it matters.** A blended conversion rate hides a large and worsening gap. A shift in the
traffic mix toward new visitors would drag the headline rate down even if nothing else changed.

**Action.** Report the funnel separately for new and returning visitors (Dashboard 2, visual 2.5).
Diagnose new-visitor landing pages and the first-session experience, and test first-visit
trust content such as ratings and a delivery promise.

**Expected metric impact.** *Primary:* new-visitor view → purchase rate. *Guardrails:*
returning-visitor conversion and AOV.

---

### What would make these stronger with production data

Acquisition channel, device and campaign (to explain the new-visitor gap). Order status,
cancellations and returns (for net revenue and guardrails). Margin (to price incentives).
Real order IDs and quantities. At least a year of history (to separate seasonality from
cohort quality).
