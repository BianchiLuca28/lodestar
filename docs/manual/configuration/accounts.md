# accounts.yaml

Every place your money sits: bank accounts, cards, cash, the broker, a postal savings book. Each ledger line moves money out of one account, into one, or from one to another.

## Fields

| Field | Type, default | What it changes |
| --- | --- | --- |
| `accounts` | list, at least one, required | |
| `accounts[].name` | text, required | The name shown everywhere and used in ledger lines, rules and settings. Renaming an account after you have a ledger leaves the old lines under the old name, so pick names you'll keep. |
| `accounts[].type` | `cash`, `bank`, `broker` or `postal`, required | `cash` is the account the parser uses when a message says "contanti". The others are informational. |
| `accounts[].bucket` | a bucket id, required | The bucket its balance counts in on Portafoglio and in the rules: P1 for day-to-day accounts, P2 for an emergency savings book. For a broker, positions count in their own bucket by instrument; the bucket here is only for the cash on it. |
| `accounts[].is_default` | `true`/`false`, default `false` | The account a Telegram message uses when it names none. Exactly one account must be the default. |

## Example

```yaml
accounts:
  - name: Banca Aurora
    type: bank
    bucket: P1
    is_default: true
  - name: Contanti
    type: cash
    bucket: P1
  - name: Broker Orsa
    type: broker
    bucket: P3 # also holds P2 (XEON) and P4 (VWCE) positions, tracked per instrument
  - name: Libretto Postale
    type: postal
    bucket: P2
```

## Errors

- `accounts.yaml → accounts: exactly one default account needed, found ['Banca Aurora', 'Contanti']` (or `found []`).
- `accounts.yaml → accounts[4].bucket: unknown bucket 'P5'`: the bucket isn't in `buckets.yaml`.
- `accounts.yaml → accounts[4].type: Input should be 'cash', 'bank', 'broker' or 'postal'`.

## Where accounts are referred to

`settings.yaml` (`portfolio.trade_account`, `initial_import.adjustment.account`) and `rules.yaml` (`account`, `transfer.from`, `transfer.to`). Every reference is checked at startup.

## Exceptions

- An account with no ledger lines has a balance of 0.
- Removing an account that ledger lines still use isn't checked at startup: those lines keep its name, but its balance is no longer shown. Keep old accounts in the file.
