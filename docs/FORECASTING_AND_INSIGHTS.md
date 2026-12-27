# Forecasting and insights

Everything is calculated from the business's own records. If there is too little, the screen says
what is missing instead of showing a figure.

## Forecasts
- **What:** sales and everyday cash for 7, 28 and 84 days, for the business and each branch. Demand
  for 7 and 28 days for the 500 busiest items of each branch; other items use a 56-day average.
- **When:** every night. Demand is worked out again weekly.
- **Data needed:** 63 days plus twice the days ahead (77, 119 and 231 days), with sales on at least
  14 of them. Days when an item was sold out count as unknown, not as no demand.
- **Methods:** same day last week, four-week average and weekday average are the simple ones.
  Theta, exponential smoothing, ETS and Croston must beat the best simple one by 5% on past periods
  or they are not used.
- **Range:** from the real misses in those tests. It should hold about 4 times in 5.
- **Watching:** each forecast is kept, then compared with what happened. A subject whose results fall
  outside the range too often is marked as recently unreliable.
- **Not covered:** holidays, school terms, seasons of the year and planned promotions.

XGBoost and scikit-learn were in the plan but are not used: a single shop has hundreds of daily
figures, not the many thousands with extra details that they need to beat the methods above.

## Other figures
| Figure | Method |
|---|---|
| Trend | Up to 12 full weeks, Mann-Kendall test, change of at least 15%. For products, corrected for testing many at once |
| Busy weekdays | Kruskal-Wallis test |
| Unusual figure | More than 3.5 robust deviations from the median (6 for products); supplier price at least 15% off |
| Suggested order | Demand over delivery time and the days to cover, plus safety stock, less stock and orders |
| Customers slipping away | Quiet for more than twice their usual time |

## Privacy
- Groups under 5 customers are hidden. Restricted medicines are left out of buying patterns.
- Erased customers are left out. Names show only to people who may see customers.

## AI analyst
A question goes to the outside service with a list of read-only lookups. The service chooses lookups,
the server runs them with the asker's permissions, and the service writes an answer. The server then
checks every number against the lookups. One rewrite is allowed; after that no answer is shown.
If a safety check in the service wrongly declines a question, another of its models answers.

To turn it on: put an API key and a model name in `.env`, restart, then switch it on in the
business's settings. The service needs an account that allows the chosen model.
