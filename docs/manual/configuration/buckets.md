# buckets.yaml

Your pillars: the pots your plan splits savings into, each with a purpose and a target. The fake persona has four: P1 Liquidità (day-to-day), P2 Fondo emergenza, P3 Casa (the house down payment), P4 Lungo termine. Portafoglio shows each bucket's value against its target.

A bucket's value is the cash of the accounts mapped to it in `accounts.yaml`, plus the value of the instruments held in it (bought on Portafoglio or imported), at their last price.

## Fields

| Field | Type, default | What it changes |
| --- | --- | --- |
| `buckets` | list, at least one, required | The order here is the order on Portafoglio and Piano. |
| `buckets[].id` | short text, required | How every other file refers to it: `P1`, `P3`. |
| `buckets[].name` | text, required | The name shown on Portafoglio: `Casa`. |
| `buckets[].purpose` | text, required | What it's for. Informational: not shown or used by the app. |
| `buckets[].risk` | text, required | The risk you accept in it. Informational. |
| `buckets[].target` | see below, optional | What Portafoglio measures the bucket against. |
| `buckets[].monthly_contribution` | amount, required | What the plan puts in each month. For P3 it also decides how much of each month's transfer to the broker is P3's cash for the quarterly order: the transfer is split by the buckets' contributions. `0` for buckets fed otherwise. |
| `buckets[].horizon` | a date or text, required | When the money is needed: `2031-06-30`, `ongoing`, `25+ years`. Informational. |
| `buckets[].expected_house_date` | date, optional | P3 only: when you expect to buy the house. The quarterly order only picks bonds maturing on or before it, and the `p3_horizon` rule switches new money to the money-market ETF some months before it. Review it every year. |

### `target`: four forms

| Form | Example | On Portafoglio |
| --- | --- | --- |
| A range | `{ min: 1200, max: 2800 }` | In range, below or above. An optional `aim` between them (`{ min: 1200, max: 2800, aim: 2000 }`) is the value you aim for. |
| Months of spending | `{ months_of_spending: 6 }` | The value against that many months of your average spending (averaged over `emergency_fund.average_over_months`, 12 if there's no such rule). |
| An amount | `22000` | Progress toward it, and, with a `trajectory` rule for the bucket, against the projected value for today. |
| None | `null` | Value only. |

## Example

```yaml
buckets:
  - id: P1
    name: Liquidità
    purpose: Day-to-day spending
    risk: none
    target: { min: 1200, max: 2800 }
    monthly_contribution: 0
    horizon: ongoing

  - id: P3
    name: Casa
    purpose: House down payment
    risk: low
    target: 22000
    monthly_contribution: 350
    horizon: 2031-06-30
    expected_house_date: 2031-06-30 # reviewed every January
```

## Errors

- `buckets.yaml → buckets[2].target: min ≤ aim ≤ max expected in {'min': 5, 'max': 1}`.
- `buckets.yaml → buckets[2].target: unknown bucket target {'months': 6}`: a form not in the table above.
- `buckets.yaml → buckets[1].monthly_contribution: Input should be greater than or equal to 0`.
- Bucket ids are checked wherever they're used: `accounts.yaml`, `rules.yaml`, `instrument_policy.yaml`, `settings.yaml → initial_import`.

## Limits

- Lodestar's own rules and the P3 order assume the bucket ids your rules name; the ids themselves are free. The fake persona's P1–P4 are an example, not a requirement.
- A bucket's value never includes money in a different bucket's account, even on the same broker: instruments count in their own bucket.
