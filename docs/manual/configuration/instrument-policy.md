# instrument_policy.yaml

What each bucket may buy, written by you once, so that nothing Lodestar says ever depends on prices, trends or news. Piano shows it read-only ("Politica degli strumenti", with "Mai comprare" for the never-buy list); the agents read it before answering anything about what to buy; the quarterly P3 order picks its bond from it.

## Fields

| Field | Type, default | What it changes |
| --- | --- | --- |
| `buckets` | map of bucket id → policy, required | One entry per bucket that buys instruments. |
| `buckets.<key>.allowed` | list, default none | What the bucket may hold. Each item is either a ticker (`XEON`) or a description of a kind of instrument (below). Shown on Piano and read by the agents; Lodestar doesn't block a trade that breaks it. |
| `buckets.<key>.alternation_pair` | list, optional | The bonds the quarterly order alternates between, one per country. |
| `buckets.<key>.alternation_pair[].country` | country code | `IT`, `DE`. |
| `buckets.<key>.alternation_pair[].name` | text | The bond's name: `BTP-01GN31`. |
| `buckets.<key>.alternation_pair[].isin` | ISIN | The bond's ISIN: what you type on the broker. |
| `buckets.<key>.alternation_pair[].maturity` | date | Its maturity. Only bonds maturing on or before the house date are picked. |
| `buckets.<key>.alternation_pair[].lot` | amount, optional | The minimum nominal you can buy (1,000 for many BTPs). The order buys whole lots; the rest waits for the next order. Without it, any amount. |
| `buckets.<key>.fallback` | a ticker, optional | What the bucket buys when bonds no longer fit (near the house date). Shown on Piano; the switch itself is set by the `p3_horizon` rule's `switch_to`. |
| `buckets.<key>.under_review` | list of tickers, default none | Instruments you may add only after a review the plan describes (such as the P4 review). Shown on Piano as "in valutazione". |
| `never_buy` | list of text, default none | What you never buy, in your words: "BTP Valore", "crypto", "single stocks". The agents refuse these and cite this list. |

### A kind of instrument in `allowed`

Instead of a ticker, an item can describe a kind of instrument. Piano shows these keys; the agents read them:

| Key | Example | Meaning |
| --- | --- | --- |
| `kind` | `govt_bond` | The kind of instrument. |
| `countries` | `[IT, DE]` | Issuing countries allowed. |
| `coupon` | `fixed` | The coupon type. |
| `repayment` | `single` | Repaid in one go at maturity. |
| `max_price` | `100` | Buy at or under par only. |
| `mature_by` | `expected_house_date` | Must mature by the house date. |

## How the quarterly order picks its bond

1. From the switch date of `p3_horizon`, it buys the `switch_to` instrument instead of a bond.
2. Otherwise only bonds of `alternation_pair` maturing on or before the house date are eligible.
3. If a P3 bond matured and wasn't reinvested yet, the order buys a bond of that country. Otherwise it takes the country after the last order's (IT, then DE, then IT…).
4. Within that country it takes the bond maturing furthest away.
5. The last known price only turns cash into a nominal amount (whole `lot`s). A price never changes which bond is picked. Without a price, par (100) is assumed and the card says so.

## Example

```yaml
buckets:
  P2:
    allowed: [XEON]
  P3:
    allowed:
      - kind: govt_bond
        countries: [IT, DE]
        coupon: fixed
        repayment: single
        max_price: 100
        mature_by: expected_house_date
    alternation_pair:
      - { country: IT, name: BTP-01GN31, isin: IT0000000AA1, maturity: 2031-06-01, lot: 1000 }
      - { country: DE, name: Bund-15FB31, isin: DE0000000BB2, maturity: 2031-02-15 }
    fallback: XEON # under 12 months to the house date
  P4:
    allowed: [VWCE]
    under_review: [EIMI] # only after the P4 review (plan.md §5.5)

never_buy:
  - BTP Valore / Italia / Più
  - crypto
  - single stocks
```

## Errors

- `instrument_policy.yaml → buckets.P5: unknown bucket 'P5'`.
- `instrument_policy.yaml: invalid YAML: day is out of range for month`: a date that doesn't exist, such as `2031-02-31`.
- `instrument_policy.yaml → buckets.P3.alternation_pair[1].isin: Field required`.

## Updating the pair

When a bond of the pair matures, or a better-fitting one is issued, replace it in `alternation_pair` yourself and restart. Lodestar never proposes a new bond on its own, and never because of its price or yield.
