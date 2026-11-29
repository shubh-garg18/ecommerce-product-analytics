# Interview preparation

Answers use only this project's numbers (keys refer to `outputs/metrics.json`). The one
calculation that rests on a design assumption, the sample size in Q18, is labelled as such.

---

### The 3-minute answer ("walk me through your project")

> "I took a real clickstream from a mid-size online cosmetics store: 20.7M events, 1.6M
> users, Oct 2019 to Feb 2020. The business question was where shoppers drop out, how
> retention differs by cohort, and who drives repeat revenue.
>
> The data had no order table, so I modelled one in PostgreSQL as a star schema. An order is
> a user's purchase events in one session, split when purchases are more than 30 minutes
> apart, and I checked how sensitive the numbers are to that choice. Cleaning was flag-based:
> about 1.1M exact duplicates, mostly remove-from-cart events, plus 131 negative prices were
> excluded and documented, not silently dropped.
>
> Results: 110.5K customers placed 157.8K orders worth 6.35M, at an AOV of 40.23. The biggest
> leak is at add-to-cart: 77.6% of viewers never cart. It's price-shaped. Add-to-cart falls
> from 31% for cheap items to 8% for 25+, while cart-to-purchase stays flat, so the problem is
> the product page, not checkout. Retention: D30 repeat is 14.3%, and the December cohort
> retains 4.3pp worse than November. Repeat buyers are 21.8% of customers but half of revenue.
> First orders with bigger baskets repeat more (8.6% for 1 item vs 19.5% for 11+), even at
> similar value.
>
> So I recommended a product-page test for high-priced items, cart reminders, a day-7-to-21
> second-order nudge, and a first-basket bundle A/B test with D30 as the primary metric.
> Every number is reproducible from SQL, and I recomputed them independently in pandas from
> the raw files; all checks matched."

---

### Dataset and definitions

**1. Why did you choose this dataset?**
It's one of the few public e-commerce datasets with *real behavioural events* (view, cart,
remove_from_cart, purchase) plus permanent user IDs and second-level UTC timestamps. That
makes a true funnel, cohorts and D7/D30 possible. Olist has richer order data (status,
payments, geography) but no funnel events, and only about 3% of its customers repeat, so a
retention analysis there is thin. The trade-off I accepted is no order ID, quantity,
geography or channel.

**2. How did you define a customer, and a user?**
A user is any `user_id` with a valid event (1,639,358). A customer is a user with at least
one valid order (110,518). That's 6.74% of users (`core.user_to_customer_pct`).

**3. There's no order ID. How did you define an order?**
The source says a session's purchase events form one order, and that holds for 98.3% of
purchase sessions, which have a single checkout timestamp. But some session IDs persist for
days, and merging those would hide real repeat purchases. So I split a session into a new
order whenever consecutive purchase events are more than 30 minutes apart. Result: 157,793
orders. The sensitivity check gives 155,617 for one order per session and 159,382 for one
per timestamp; the repeat rate moves only from 21.09% to 21.81%.

**4. How did you calculate AOV?**
GMV / orders = 6,348,267.70 / 157,793 = **40.23**. GMV is the sum of purchase-event prices,
because quantity isn't recorded. The median is 29.15, and dropping the top 0.1% of orders
gives 39.64, so outliers don't drive the mean. Currency isn't stated by the source, so I
never attach a symbol.

**5. How did you handle cancelled or returned orders?**
I didn't, because I couldn't: there is no order status or return event. `remove_from_cart`
is a cart action, not a return. So revenue is gross, and I say so in every write-up. With
production data, net revenue and return rate would be the first additions.

**6. Walk me through your data cleaning.**
I loaded every column as text, so nothing was rejected at load. Then I flagged and never
deleted: 1,109,098 exact duplicates (991,820 of them `remove_from_cart`, likely one event
per removed unit or a logging artefact), 131 negative prices, 104,157 zero prices (kept as
plausible free samples) and 4,598 missing session IDs (kept for user-level metrics). I also
found 272 session IDs shared across users, so sessions are keyed by (user, session). 94.64%
of rows are valid. Every rule and count is in `data/README.md`.

### Funnel

**7. What was the largest funnel drop-off?**
It depends on the unit, and that's the interesting part. *Per user* over the window, the
biggest leak is view → cart: 77.59% of 1,597,754 viewers never carted. *Per session*, it's
cart → purchase: 86.49% of carting sessions don't buy in that session. I treat the user
funnel as primary, because 31.55% of purchase sessions buy items carted in an earlier
session. A session-only funnel therefore overstates cart abandonment.

**8. How would you investigate the view → cart drop?**
First, segment it. By price, view → cart falls from 30.88% (under 2) to 7.92% (25+), while
cart → purchase stays at 25.84–33.29%, so it's a product-page decision problem. By category,
the #2 revenue category converts view → cart at only 6.61%. Next, with production data: by
device, traffic source and landing page, page-load time, stock-outs, and session replays of
high-price product pages. Then test a fix.

**9. What's the overall conversion rate?**
Session conversion is 3.431% (sessions with a purchase / all sessions). Among sessions that
viewed a product, 2.49% completed view → cart → purchase in-session. Per user over five
months, 6.56% of viewers went all the way to purchase.

**10. Do new and returning visitors convert differently?**
Yes, a lot. From Nov to Feb, cart → purchase is 39.95% for returning visitors vs 28.5% for
new ones (+11.45pp, 95% CI 11.11–11.80), and view → purchase is 16.28% vs 4.71%. Caveat:
returning users are self-selected as more engaged, and a user can count in several months.

### Retention and cohorts

**11. How did you define retention?**
In two ways. (a) **Monthly cohort retention:** of customers whose first order was in month
M, the share with at least one order in month M+k. The denominator is cohort size.
(b) **DN repeat-purchase retention:** the share whose second order came within N×24h of
their first. The denominator is only customers whose first order was at least N days before
the window end, so everyone in it had the full N days. D7 = 5.6% (5,954 / 106,409); D30 =
14.29% (13,148 / 91,979).

**12. Why D30? Why not D7 or D90?**
D30 matches the purchase cycle. Among repeaters the median gap to the second order is 21.86
days and 60.49% return within 30 days, so D7 catches only the fast quarter (25.31%). D90
would leave just the Oct and Nov cohorts eligible in a 152-day window. D7 I report as the
early signal.

**13. Which cohort retained best and worst, and why might that be?**
Excluding October, Nov 2019 is best (D30 14.68%, M1 9.78%) and Dec 2019 is worst (D30
10.34%, M1 8.52%). The D30 gap is 4.34pp, 95% CI 3.74–4.94. Dec also has the lowest
first-order AOV (35.72). Plausible reasons: holiday shoppers buying gifts or one-off
promotions, and Dec's 30-day window falling in the post-holiday lull. With five months of
data I can't separate the two, so I'd confirm with year-over-year cohorts.

**14. Why is the October cohort so much higher (M1 18.49%)?**
Left-censoring. The data starts on 1 Oct, so October's "first orders" include established
customers who bought before the window. October has 399,664 first-seen users against
297,859–328,938 in each later month. So I flag October and exclude it from best/worst comparisons.

**15. How did you avoid leakage in the cohort analysis?**
Cohort membership uses only the first observed order. Retention counts only later orders.
DN metrics require the full N-day window to be observable, so the Feb cohort is excluded
from D30. Segment comparisons use D30 rather than the window repeat rate, because early
cohorts mechanically had more time to repeat: the window repeat rate runs from 35.43% (Oct)
to 7.59% (Feb), which is a time effect, not quality. Segments are defined from first-order
attributes, never from later behaviour.

### Repeat purchase and segmentation

**16. What share of customers repeat, and why does it matter?**
21.81% placed 2+ orders in the window, yet they produce 49.89% of GMV. Their repeat orders
are also larger: AOV 43.51 vs 38.83 for first orders, mean difference 4.68 with 95% CI
4.21–5.16.

**17. Does a bigger first basket *cause* better retention?**
I can't claim that from observational data. D30 rises from 8.59% (1 item) to 19.52% (11+
items), and the effect survives holding value roughly fixed (14.72% vs 10.57% below median
value). But bigger baskets may simply mark more committed customers. That's why the
recommendation is an A/B test.

### Experimentation

**18. What A/B test would you run, and how big would it need to be?**
A first-basket bundle test: first-time buyers at cart are randomised into add-on/bundle
recommendations vs control. Unit = customer. *Design assumption, not a result:* with the
observed D30 baseline of 14.29%, detecting a +1pp lift at α = 0.05 and 80% power needs about
19,779 customers per arm (a +2pp MDE needs about 5,079). New cohorts here were 17,866–26,761
customers a month, so a 1pp test needs roughly two months of enrolment plus a 30-day
read-out.

**19. What would be your primary metric?**
D30 repeat-purchase rate of first-time buyers, using exactly the eligible-customer
definition above.

**20. What are your guardrail metrics?**
First-order conversion (bundles can add friction), first-order AOV and margin (discount
cost), cart → purchase, and unsubscribe rate if messaging is involved. With production data
I'd add returns and page latency. I'd also check sample-ratio mismatch before reading results.

**21. How would you validate a recommendation before rolling it out?**
Run a randomised test with a pre-registered primary metric and guardrails, check for
sample-ratio mismatch, and read the result only after the full D30 window. Report the effect
with a confidence interval, not just a p-value, and check that it holds for new vs returning
customers and across price bands.

### Methods and judgement

**22. Which statistical tests did you use, and why?**
Two-proportion z-tests for rates (D30 by cohort and by first-order value, cart → purchase by
visitor type). Chi-square across the four value quartiles. Mann-Whitney U plus Welch's t for
order values, because they are skewed. With n in the tens of thousands almost everything is
"significant", so I lead with effect sizes and CIs. For example, the Nov vs Dec M1 gap is
real (p ≈ 3e-6) but only 1.27pp, while the D30 gap is 4.34pp.

**23. Why rule-based RFM instead of k-means?**
Interpretability and actionability. 78.19% of customers have exactly one order, so frequency
quantiles are degenerate. Six readable segments (Champions, Active, At-risk, Recent,
Lapsing, Dormant) map directly to actions. For example, 8,458 at-risk repeaters hold 13.56%
of GMV, which makes them a ready win-back list.

**24. How do you know your numbers are right?**
Three layers. (1) SQL integrity checks: no orphan rows; item revenue equals order revenue;
valid events reconcile with raw minus excluded. (2) Sensitivity checks on each judgement
call: order definition, duplicates (0.056% of GMV) and outliers. (3) An independent
recomputation from the raw CSVs in pandas, without SQL, that compares every reported metric
(`outputs/validation_report.md`). All checks pass.

**25. What are the dataset's main limitations?**
Five months only, with no year-over-year view. Left-censored October. No checkout stage. No
order ID, quantity, status, returns or currency. Categories are mostly anonymous IDs (98.29%
missing category names). No geography, device or channel. Hour-of-day is UTC with an unknown
store time zone.

**26. What would you collect with production data?**
Real order IDs with quantity and status (cancellations, returns, net revenue). Checkout and
payment steps. Acquisition channel, campaign, device and geography (to explain the
new-visitor gap). Margin (to price incentives). Named categories. Experiment-assignment
logs. At least 12 months of history.

**27. Why a star schema in PostgreSQL?**
Facts at clear grains (event, order line, order) with conformed dimensions (customer,
product, date). Metrics stay consistent across queries and BI tools. Power BI maps straight
onto it, and every metric becomes one named, rerunnable query (`sql/<file>#<query>`).
