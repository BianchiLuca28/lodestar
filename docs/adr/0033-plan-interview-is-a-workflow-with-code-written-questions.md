# The plan interview is a fixed workflow whose questions code writes; the model only reads answers

Status: refines ADR-0021 (workflow or agent) and ADR-0032 (plan proposals).

A user without a plan builds one on Piano through an interview (#196) that ends in a plan proposal. The interview is a LangGraph workflow over the proposal's fields, not an agent: the first question that applies and has no answer yet is asked, and its text, its suggestion and the reason for the suggestion are fixed Italian templates that code fills (the ledger's averages, P3's value, bonds registered under Portafoglio, earlier answers). The model (`models.chat`) only classifies each answer (accepted, answered, skipped, unclear) and copies the user's words for each value; code reads them with the Italian parsers and refuses any value the words do not contain, so the model can neither invent a number nor show the user a sentence of its own. "Usa il suggerimento" and "Salta" need no model call. The state lives in the app's LangGraph checkpointer, so the interview resumes after a restart. Accounts the user names that `accounts.yaml` lacks are added by the proposal on "Applica". A first start without `config/` copies `config.example/` and marks it, so Piano opens the interview at once; applying a proposal removes the mark.

## Considered Options

- **The model writes each question** (a more natural conversation): every question would need the grounding and market-language checks of the agents, and the wording would change between runs. Rejected for a one-off form whose questions are known.
- **A ReAct agent that decides what to ask**: the order of the questions is fixed by the template, so an agent adds latency and new ways to fail for nothing (ADR 0021).
- **Choosing accounts only from `accounts.yaml`**: a new user would be left with the example's accounts and would have to edit YAML.
