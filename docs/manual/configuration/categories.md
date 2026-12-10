# categories.yaml

The categories and subcategories every ledger line is filed under. The local model picks only from this list when it reads a message or suggests a category for a bank line, so it never invents one.

## Fields

| Field | Type, default | What it changes |
| --- | --- | --- |
| `categories` | list, at least one, required | The order here is the order in category menus. |
| `categories[].name` | text, required, unique | The name on every line, chart and rule. An emoji in front is fine and helps the charts: `🍝 Ristoranti`. |
| `categories[].discretionary` | `true`/`false`, required | `true`: its spending counts toward the `discretionary_cap` rule (net of its refunds). |
| `categories[].stats` | `true`/`false`, default `true` | `false`: its lines never count as income or expenses on Panoramica, in the savings rate, in the rules or in the chat's totals. They still move balances. Use it for buying investments: buying an ETF is not spending. |
| `categories[].subcategories` | list of text, default none | The subcategories offered for it. The parser also learns subcategories you type that aren't listed. |

## Example

```yaml
categories:
  - name: 🍝 Ristoranti
    discretionary: true
    subcategories: [Trattoria, Pizzeria, Aperitivo, Caffè]
  - name: 🏡 Affitto
    discretionary: false
    subcategories: [Canone, Condominio]
  - name: 📊 Investimenti
    discretionary: false
    stats: false
    subcategories: [Bond, ETF, Commissioni, Cedole]
```

## Errors

- `categories.yaml → categories: duplicate category '🍝 Ristoranti'`.
- `categories.yaml → categories[2].discretionary: Field required`.
- Categories are also checked where other files name them: `settings.yaml → ledger.adjustment_category`, the `portfolio` categories and subcategories, `initial_import.adjustment.category`.

## Limits and exceptions

- **One line, one category.** A receipt with groceries and a gift becomes two lines.
- **Excluding one line**, rather than a whole category, is done per line with "Escludi dalle statistiche" on Movimenti or in a draft: an inheritance, a loan from a friend.
- **Renaming a category** leaves existing lines under the old name. Lines with a category no longer in the file still count in totals, under their old name.
- **Trade fees and taxes** must use a category with `stats: true` (they are real spending); the app refuses to start otherwise.
