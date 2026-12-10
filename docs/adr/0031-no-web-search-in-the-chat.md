# No web search in the chat

The chat agent (#187) answers from the user's ledger, plan, portfolio and course material through local tools only; it has no web search. A search tool would add an outbound destination outside invariant 4's list, and its queries would carry personal context (amounts, instruments, the plan's goals) off the PC; most of what it would bring back (prices, news, forecasts) is exactly what a passive plan must ignore (invariant 3). When the tools do not answer, the model may answer from general knowledge, which code labels as such ("Risposta di conoscenza generale"), with no figures in it. This closes the open point of ADR 0021 (the user's decision when planning v0.6).

## Considered Options

- An opt-in, self-hosted SearXNG with queries stripped of personal data: still a new network destination and a container to run; left for a later slice of its own if the labelled general knowledge proves not enough.
- A hosted search API: queries leave the PC and it may cost money.
