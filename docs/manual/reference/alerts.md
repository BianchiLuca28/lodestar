# Alerts

Telegram messages Lodestar sends when something in your plan needs you, beginning with 🔔. They're written by code from your data, without any model, and none of them reacts to prices or news: the list below is complete.

## How alerts work

- **When:** at startup and every hour, only while Telegram is set up ([telegram.md](../operations/telegram.md)).
- **Once per event:** each event is sent once and remembered, so a restart never repeats it. A failed send is retried the next hour.
- **Switching off:** each kind has a switch in `settings.yaml → alerts` (all on by default): `alerts: { coupon: false }`.
- **Missed days:** if the PC was off, the next start sends what's still true that day.

The monthly digest, sent on the 1st, is not an alert: it always comes, with Telegram set up.

## `safety_valve`

- **When:** the liquidity account's lowest balance this month went under the `safety_valve` rule's floor.
- **Says:** "🔔 Valvola di sicurezza scattata: …", with the lowest balance, the floor and next month's reduced transfer for each bucket.
- **How often:** once per month it fires.

## `contributions`

- **When:** the `contributions` rule's day has passed and this month's transfer, or this month's savings-plan purchase, isn't in the ledger.
- **Says:** which one is missing, with the amount and the day it was due, in the words of Piano's rule card.
- **How often:** once per month for each of the two. A transfer that arrives late doesn't send another alert; Piano shows it as late.

## `p3_order`

- **When:** in an order month of the `quarterly_order` rule, while the order is still due.
- **Says:** "🔔 Ordine trimestrale P3 da fare entro il 31/10/2026: Bund-15FB31 (DE0000000BB2), nominale 2.000,00 €, costo stimato 1.978,40 €. Ordine limite, cerca per ISIN." When no bond is picked (near the house date, or no eligible bond), it points to "Prossimo ordine P3" on Piano instead.
- **How often:** once per order.

## `coupon`

- **When:** a coupon line arrived in the last 30 days (in `portfolio.trade_coupons`'s category).
- **Says:** "🔔 Cedola ricevuta il 15/11/2026: 21,88 € (…). Va nel prossimo ordine P3."
- **How often:** once per coupon line.

## `maturity`

- **When:** a bond you hold matures within 30 days.
- **Says:** "🔔 BTP-15NV26 scade il 15/11/2026 (tra 12 giorni): da reinvestire nello stesso paese, vedi Prossimo ordine P3 su Piano."
- **How often:** once per bond and maturity date.

## `p4_review`

- **When:** P4's value went above the `p4_review_threshold` rule's threshold.
- **Says:** "🔔 P4 ha superato la soglia di revisione di 8.000,00 €: è il momento di decidere (vedi il piano). Nulla cambia da solo." It never says P4's value.
- **How often:** once per threshold: raise the threshold in `rules.yaml` after the review and you'll be told again when it's crossed.

## `planned_expense`

- **When:** a planned expense (Piano, "Spese pianificate") has a date within the next 60 days, or its date has passed and it's still planned.
- **Says:** "🔔 Spesa prevista «Auto nuova» di 9.500,00 € il 30/09/2028.", or "…era prevista il … ed è ancora da fare." once the date has passed.
- **How often:** once per expense and date: moving the date sends it again when the new date comes close. Expenses without a date never alert.

## `rule_breach`

- **When:** any other rule is in breach ("Fuori regola"): the discretionary cap exceeded, the liquidity account below its range, the emergency fund too small, a P3 bond maturing after the house date, a missed quarterly order or reinvestment.
- **Says:** "🔔 <rule> ❌ fuori regola: …" with the numbers behind it, in the words of Piano's rule card.
- **How often:** once per rule per month while it stays in breach. Rules with an alert of their own (safety valve, contributions, P4 review) don't send this one too.
