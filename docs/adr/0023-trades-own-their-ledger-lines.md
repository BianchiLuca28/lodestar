# Trades own their ledger lines

Refines ADR 0002 (the flat ledger is the record) for money that comes from investments, and design §5 `trades`.

**Context.** Until #122 a trade could hold its money in two ways:

- it could write its own lines;
- or it could link to a ledger line that already existed. This was how the Sheet import worked (one line often held several trades), and the trade form also offered it ("Il movimento è già nel registro").

Movimenti could still edit those lines. The same purchase lived in two places that could disagree, and the app grew special cases ("collegata" trades, unlinking, linkable lines) to keep them together. The user asked for one source of truth.

**Decision.** A trade is the only record of its money. It generates its ledger lines, and they change only through it:

- **The lines:** saving a trade writes its cash line (value + accrued interest, excluded from stats), plus a fees line and a withheld-taxes line when there are fees or taxes (both count as spending).
- **Editing:** editing the trade rewrites those lines, and deleting it deletes them, in one database transaction.
- **Movimenti:** shows these lines like any other, because they are real money on the account. Balances, balance checks, statistics and net worth keep summing the ledger unchanged. Movimenti refuses to edit or delete them (`error.tradeLine`) and links to Portafoglio.
- **No linking:** a trade can't point at a line it didn't write.
- **The Sheet import:** each trade gets its own lines in place of the Sheet line that held its money. What that line held beyond them (fees folded in, rounding) becomes a visible line in the adjustment category, excluded from stats, so no balance moves.
- **Existing databases:** they were converted once with `make own-trades` (#122). #123 then removed the conversion and the `owns_lines` flag; migration 0017 refuses a database that still has an unconverted trade.

This is how brokers and portfolio tools work: Fineco's execution produces both the securities record and the cash debit, and Portfolio Performance books a buy's cash movement automatically, editable only through the buy. In double-entry terms, a trade is one event with several postings.

**Considered:**
- **Linking to an existing line:** rejected. It kept two owners for one movement.
- **Computing trade cash at read time, never storing lines:** rejected. Every reader of the ledger (balances, checks, net worth, stats, export) would have to add trades, and it gives nothing extra.
- **Budget-app style (a purchase is a transfer to an "investments" account):** rejected. It can't value positions or compute P/L.

**Consequences.** Coupons are not trades and have no second record: a coupon received is one ledger line (income to the broker account, excluded from stats), entered like any other income, and the bond calendar (#103) only forecasts them. So there is nothing to own and nothing to convert; were Lodestar ever to record coupons itself, that record would have to own its line. A bond's redemption at maturity is a trade, a sale at 100 that Portafoglio fills in for the user to confirm (#103). Inputs that describe a purchase (Telegram, the bank import in v0.4) must propose a trade, not a ledger line. A broker statement's debit is reconciled against the sum of a trade's lines.
