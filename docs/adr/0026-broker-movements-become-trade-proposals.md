# A broker's investment movements are matched to trades, proposed as trades, or drafted with their category

Builds on ADR 0023 (a trade owns its ledger lines) and ADR 0024 (bank formats are column maps, read by code).

**Context.** Fineco's "Movimenti" export (#138) lists investment movements next to ordinary ones: purchases and sales (dated on the settlement day, as one total: value, accrued interest and fees together), coupons and their withholding (two rows), redemptions, dividends and the securities account's stamp duty. The export never gives the price, the accrued interest or the fees on their own, so a trade can't be rebuilt from it. A plain draft for a purchase would put a line in the ledger that no trade owns, which ADR 0023 forbids, and the position would never move. There is no export of executed orders (#139, the user's answer of 05/12/2026).

**Decision.** `domain/securities.py` decides what each movement becomes, in code:
- **Purchase, sale or redemption already recorded:** skipped as `inTrades` when a trade on the same account moved exactly that money (buy: −(value + accrued + fees + taxes); sale: value + accrued − fees − taxes), dated from 2 days before the trade to 7 days after it. Each trade absorbs one movement.
- **Not recorded:** a **trade proposal**, a draft whose `drafts.proposal` (migration 0021) holds the side, the instrument when the text names it (ISIN, or the instrument's name), the quantity from "Qta/Val.nom." and, for a redemption, the price 100 and the bond (named, or the only one maturing within 10 days). The draft is never approved as it is (`error.useTradeForm`): the Inbox opens the trade form, prefilled, with the bank's amount as a check, and `POST /api/trades?draft_id=` records the trade and approves the draft in one transaction. Bulk approval leaves it (`tradeProposal`).
- **Coupon or dividend:** one income line at the net amount (the gross row plus the withholding of the same day and holding), in `portfolio.trade_coupons`, excluded from stats. A coupon is checked against the bond calendar for what the account held then: when a coupon of that gross amount (to the cent) fell due in the week before, the note names the bond; otherwise a review note says so and bulk approval leaves the draft (`reviewNote`). Without `trade_coupons` the model suggests the category (ADR 0025).
- **A withholding on its own:** an expense in `portfolio.trade_taxes`. **The securities account's stamp duty:** an expense in `portfolio.trade_fees` (the user's choice, 05/12/2026).
- Every line still goes through the import's de-duplication (ADR 0010), so a coupon already typed in by hand is not drafted again.

**Considered:**
- Creating the trades directly from the export: price, accrued interest and fees are unknown, and a guess would move positions and P/L silently.
- Drafting purchases as plain lines: a ledger line no trade owns (ADR 0023), positions unchanged.
- Leaving the investment movements out, as in #138: the account's balance never matches the bank's.

**Consequences.** After an import, every Fineco row is either already recorded, a draft or a trade proposal, so the "Verifica saldo" the report offers can reach zero difference. Recording a proposal takes the user a minute with the broker's order note at hand. The coupon category is new optional configuration (`trade_coupons`).
