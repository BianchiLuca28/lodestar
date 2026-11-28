# The Telegram chat follows what the user does in the Inbox

Refines design §7. Replaces the v0.2 rule from #50 that "deciding in the Inbox does not edit the Telegram message".

**Context.** In #50 the user chose the simplest option: the Telegram ✅/❌ buttons and the web Inbox both decide a draft through the same approval path, but a decision taken in the Inbox left the Telegram message untouched. In real use this leaves stale buttons in the chat. A press on one gets "Bozza già approvata", but the chat no longer shows what is still open. The user asked for the chat to follow the Inbox.

**Decision.** The local Telegram job keeps the chat in step with the Inbox on its next cycle (30 s):

- **Decisions:** a Telegram draft approved or rejected in the Inbox has its latest message edited to "✅ Approvata (dall'app)" or "❌ Rifiutata (dall'app)", followed by the draft, and its buttons go away.
  - `drafts.telegram_closed_at` records that the chat shows the outcome, so each draft is edited once.
  - A failed edit is retried on the next cycle.
  - Button presses and `/annulla` set it themselves.
  - Drafts decided before this change are marked as shown by the migration, so old messages are never edited.
- **Edits:** a Telegram draft edited in the Inbox is sent back as its new version with ✅/❌. The previous message is marked "✏️ Sostituita", exactly like a reply correction.
  - Drafts from other sources (bank imports, receipts) are never sent.

The web API still makes no network call: all Telegram traffic stays in the background job.

**Considered:**
- **Editing the message from the API request:** rejected. The request would depend on Telegram being reachable, and network calls would be spread across two places.
- **Keeping the #50 rule:** rejected by the user after using it.
