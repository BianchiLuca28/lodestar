# rules.yaml

The rules of your plan that code checks every day. Piano shows each one as a card ("Regole del piano") with its status and the numbers behind it; the monthly digest lists every rule that isn't in order; Telegram alerts fire on some of them; the agents read them to answer. No model ever decides a status: it is computed from your ledger, positions and these thresholds.

## Statuses

| Status | On Piano | Meaning |
| --- | --- | --- |
| ok | "In regola" | Nothing to do. |
| warning | "Attenzione" | Something to look at or do this month. |
| breach | "Fuori regola" | The plan isn't being followed. |
| not evaluated | "Non verificata" | The data the rule needs isn't there yet; the card says why (no income last month, no balance yet…). |

## Fields every rule has

| Field | Type | What it changes |
| --- | --- | --- |
| `kind` | one of the kinds below, required | Which check this is. Each kind has its own fields. |
| `plan_section` | list of section numbers, at least one, required | The headings of `plan.md` the rule comes from, such as `["5.6"]`. The card and the agents cite them. Each must exist as a numbered heading in `plan.md` (see [plan.md](plan.md)). |

Each kind normally appears once. The order of the file is the order of the cards.

## Editing rules

You can edit the file, then restart; or edit thresholds on Piano with the **Regole** form, which checks them as at startup and saves at once (keeping the previous file in `config/.backups/`). The form can't add or remove a rule, change its kind or its `plan_section`.

## Errors

- `rules.yaml → rules[0].discretionary_cap.limit: Field required`: a field of that kind is missing.
- `rules.yaml → rules[1].p1_range.cap: Extra inputs are not permitted`: a field that kind doesn't have.
- `rules.yaml → rules[0]: Input tag 'speed_limit' found using 'kind' does not match any of the expected tags: …`: an unknown kind.
- `rules.yaml → rules[0].discretionary_cap.limit: Decimal input should have no more than 2 decimal places`.
- `rules.yaml → rules[0].plan_section: plan.md has no section '5.9'`.
- `rules.yaml → rules[3]: unknown bucket 'P5'`, `rules.yaml → rules[1].account: unknown account '…'`, `rules.yaml → rules[4].transfer: unknown account '…'`.

`rules[0]` is the first rule in the file.

## `discretionary_cap`

"Tetto spese discrezionali". Your spending in discretionary categories (`discretionary: true` in `categories.yaml`) this month, net of refunds in those categories, against a monthly limit.

| Field | Type, default | Meaning |
| --- | --- | --- |
| `limit` | amount, required | The monthly cap. |
| `period` | `month` only, default `month` | The cap is monthly. |
| `net_of_refunds` | `true`/`false`, default `true` | *Reserved:* refunds in discretionary categories are always netted. |

Status: ok up to 90% of the limit, warning from 90% to the limit, breach above it.

```yaml
- kind: discretionary_cap
  limit: 550
  period: month
  net_of_refunds: true
  plan_section: ["5.6"]
```

## `p1_range`

"Liquidità su …". The liquidity account's balance today against a range.

| Field | Type | Meaning |
| --- | --- | --- |
| `account` | an account name, required | The account checked. |
| `min` | amount, required | Below it: breach (and the safety valve fires). |
| `max` | amount, required | Above it: warning, a surplus to move at the quarter's end. |

```yaml
- kind: p1_range
  account: Banca Aurora
  min: 1200
  max: 2800
  plan_section: ["5.2"]
```

## `safety_valve`

"Valvola di sicurezza". If the account's lowest end-of-day balance this month goes under a floor, next month's transfer to the broker is reduced, bucket by bucket.

| Field | Type | Meaning |
| --- | --- | --- |
| `account` | an account name, required | The account watched. |
| `below` | amount, required | The floor. |
| `reduced_transfer` | map of bucket id → amount, required | What each bucket gets next month instead of its `monthly_contribution`. |

Status: warning in the month it fires ("next month the transfer is reduced"); the following month the card says the reduced transfer applies now; then back to normal. The `contributions` rule expects the reduced amount in the reduced month. Alert: `safety_valve`.

```yaml
- kind: safety_valve
  account: Banca Aurora
  below: 1200
  reduced_transfer: { P3: 175, P4: 150 }
  plan_section: ["5.2"]
```

## `surplus`

"Eccedenza di fine trimestre". At the end of each quarter, money above a ceiling in the account is moved to a bucket.

| Field | Type, default | Meaning |
| --- | --- | --- |
| `account` | an account name, required | The account checked. |
| `above` | amount, required | If the balance on the quarter's last day is above this… |
| `keep` | amount, required | …move everything above `keep` (balance − keep). |
| `when` | `quarter_end` only, default `quarter_end` | Checked on 31/3, 30/6, 30/9 and 31/12. |
| `destination` | list, at least one, required | Where the surplus goes, by date. |
| `destination[].bucket` | a bucket id | The receiving bucket. |
| `destination[].from` | date, optional | From this day (inclusive). |
| `destination[].until` | date, optional | Until this day (inclusive). |

Status: warning in the month after a quarter end with a surplus to move; ok otherwise. While a quarter is open the card shows what the surplus would be today. A surplus sent to P3 counts as P3's cash for the next quarterly order.

```yaml
- kind: surplus
  account: Banca Aurora
  above: 2800
  keep: 2400
  when: quarter_end
  destination: [{ bucket: P3, until: 2029-12-31 }, { bucket: P4, from: 2030-01-01 }]
  plan_section: ["5.2"]
```

## `contributions`

"Versamenti del mese". The monthly transfer to the broker and the savings-plan purchase, each by a day of the month.

| Field | Type | Meaning |
| --- | --- | --- |
| `transfer` | section, required | The monthly transfer. |
| `transfer.from` | an account name | Paid from. |
| `transfer.to` | an account name | Paid to (the broker). |
| `transfer.amount` | amount | Expected each month (the safety valve may reduce it). |
| `transfer.by_day` | day 1–28 | Due by this day. |
| `savings_plan` | section, optional | The automatic monthly purchase on the broker (PAC). |
| `savings_plan.instrument` | a ticker | The instrument bought. Example: `VWCE`. |
| `savings_plan.amount` | amount | Bought each month. |
| `savings_plan.by_day` | day 1–28 | Due by this day. |
| `savings_plan.start` | date, optional | The first month it's expected. |

A transfer is a ledger line from `transfer.from` to `transfer.to`; a purchase is a buy trade of the instrument. Status, for each of the two: due (warning) until its day, missing (breach) after it, late (warning) when done after its day; ok otherwise. The transfer is also short (warning) when the month's transfers add up to less than expected. The card shows the worse of the two. Alert: `contributions`.

```yaml
- kind: contributions
  transfer: { from: Banca Aurora, to: Broker Orsa, amount: 650, by_day: 3 }
  savings_plan: { instrument: VWCE, amount: 300, by_day: 6 }
  plan_section: ["3"]
```

## `quarterly_order`

"Ordine trimestrale". In the order months, P3's cash waiting on the broker is invested in a bond. Piano's order card says which bond, how much nominal and the estimated cost (see [instrument-policy.md](instrument-policy.md) for how the bond is picked).

| Field | Type, default | Meaning |
| --- | --- | --- |
| `bucket` | a bucket id, required | The bucket whose cash is invested (P3). |
| `months` | list of month numbers, at least one, required | The order months: `[1, 4, 7, 10]`. |
| `cash_from` | section, optional | A starting point for P3's cash: what you read on the broker at the end of a day. Without it, cash is counted from the ledger's first line. |
| `cash_from.date` | date | The day you read it. |
| `cash_from.amount` | amount | P3's cash on the broker that evening. |

P3's cash = its share of each month's transfer (by the buckets' `monthly_contribution`) + surpluses sent to P3 + coupons + sales and redemptions − its orders, counted from `cash_from`. Status: ok once an order is placed in an order month; warning while it's still due; breach when an order month ended without one, until an order is placed or the next order month starts. Alert: `p3_order`.

```yaml
- kind: quarterly_order
  bucket: P3
  months: [1, 4, 7, 10]
  cash_from: { date: 2026-09-30, amount: 2000 }
  plan_section: ["5.4"]
```

Set `cash_from` once, when you start using Lodestar, from what the broker shows; update it only if the figure drifts from the broker's.

## `maturity_reinvestment`

"Reinvestimento scadenze". When a P3 bond matures, its money is reinvested in a bond of the same country within a number of days.

| Field | Type | Meaning |
| --- | --- | --- |
| `bucket` | a bucket id, required | P3. |
| `within_days` | whole number above 0, required | Days after the maturity to reinvest. |

Status, on the latest maturity of the last year: ok when reinvested in time (or with no maturity); warning while still in the window or reinvested late; breach when the window passed without a reinvestment. A reinvestment on time doesn't count as a turn in the IT/DE alternation. Alert: `maturity` (30 days before).

```yaml
- kind: maturity_reinvestment
  bucket: P3
  within_days: 30
  plan_section: ["5.4"]
```

## `p3_horizon`

"Orizzonte P3". Near the house date, new P3 money stops going into bonds.

| Field | Type | Meaning |
| --- | --- | --- |
| `bucket` | a bucket id, required | P3; its `expected_house_date` in `buckets.yaml` is the house date. |
| `switch_to` | a ticker, required | Where new money goes from the switch date: `XEON`. |
| `months_before_house_date` | whole number above 0, required | How long before the house date to switch. |

Status: breach if a P3 bond still held matures after the house date; ok otherwise, with the switch date. From the switch date the quarterly order buys `switch_to` instead of a bond.

```yaml
- kind: p3_horizon
  bucket: P3
  switch_to: XEON
  months_before_house_date: 12
  plan_section: ["5.4"]
```

## `trajectory`

"Traiettoria …". The bucket's value against the plan's projected path.

| Field | Type, default | Meaning |
| --- | --- | --- |
| `bucket` | a bucket id, required | The bucket followed. |
| `warning_below` | amount, required | Warning when the value is more than this under the projection. |
| `points` | list, default none | The plan's trajectory table: the expected value at some dates. Between two points the projection is a straight line. |
| `points[].date` | date | Distinct, oldest first. |
| `points[].value` | amount | The expected value that day. |

Status: warning when value < projection − `warning_below`; ok otherwise; not evaluated before the first point. Piano draws the value month by month against the line.

```yaml
- kind: trajectory
  bucket: P3
  warning_below: 2000
  points:
    - { date: 2026-06-30, value: 1000 }
    - { date: 2026-12-31, value: 2500 }
  plan_section: ["7"]
```

Error: `rules.yaml → rules[8].trajectory.points: Value error, trajectory points must have distinct dates, oldest first`.

## `emergency_fund`

"Fondo emergenza". The emergency bucket's value against months of your spending.

| Field | Type | Meaning |
| --- | --- | --- |
| `bucket` | a bucket id, required | P2. |
| `months_of_spending` | whole number above 0, required | How many months it must cover. |
| `average_over_months` | whole number above 0, required | Average monthly spending over this many complete months (fewer if the ledger is younger). |

Status: breach when the value is under months × average spending; ok otherwise; not evaluated before the first complete month. Spending counts as Panoramica counts it (no transfers, no `stats: false` categories, no excluded lines).

```yaml
- kind: emergency_fund
  bucket: P2
  months_of_spending: 6
  average_over_months: 12
  plan_section: ["5.3"]
```

## `never_touch`

"Mai toccare …". Money must not leave these buckets.

| Field | Type | Meaning |
| --- | --- | --- |
| `buckets` | list of bucket ids, at least one, required | The buckets watched. |

Status: warning when, this month, any line left one of their accounts or one of their instruments was sold; ok otherwise. The card shows how much left each bucket.

```yaml
- kind: never_touch
  buckets: [P2, P4]
  plan_section: ["5.1"]
```

## `savings_rate`

"Tasso di risparmio". Last month's savings rate against a minimum.

| Field | Type | Meaning |
| --- | --- | --- |
| `min` | a fraction above 0 and at most 1, up to 4 decimals, required | `0.30` means 30%. Writing `30` gives `Input should be less than or equal to 1`. |

The rate is (income − expenses) ÷ income for the last complete month, counted as on Panoramica. Status: warning below the minimum, never a breach (some months save less by design); not evaluated in a month without income. Panoramica marks the months below it.

```yaml
- kind: savings_rate
  min: 0.30
  plan_section: ["3"]
```

## `p4_review_threshold`

"Revisione P4". When P4 grows past a threshold, it's time for the review the plan describes (such as adding a second ETF).

| Field | Type | Meaning |
| --- | --- | --- |
| `bucket` | a bucket id, required | P4. |
| `above` | amount, required | The threshold. |

Status: warning once the value is above the threshold. The card shows only the threshold, never P4's value, as the plan asks not to watch it. Alert: `p4_review`.

```yaml
- kind: p4_review_threshold
  bucket: P4
  above: 8000
  plan_section: ["5.5"]
```
