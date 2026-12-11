# Plan proposals build the plan and configuration files; the user applies them

Status: amends ADR-0030 (the app may now write the plan files, not only `rules.yaml`).

A plan can be built or rebuilt from a typed **plan proposal** (#195): the user's answers (profile, flows, the four pillars, spending, planned expenses, house bonds, instruments, disclaimer), produced by an interview with the local model (#196) or sent to the API. Code, not the model, derives every number from it (the P1 range and surplus, the safety-valve split, the P3 trajectory and its warning, the emergency-fund amount from the ledger's average spending) and generates `plan.md`, `buckets.yaml`, `rules.yaml`, `instrument_policy.yaml`, the `discretionary` flags of `categories.yaml` and `plan_agent.disclaimer` in `settings.yaml`. The proposal is a draft (invariant 1): Piano shows it as a diff against the current files, and only "Applica" writes them, after checking them with the startup models and cross-checks, keeping a `.bak` of each and merging YAML in place so comments survive. The template is fixed: four pillars, the thirteen rule kinds, the plan's section numbers that rules cite, and instruments chosen from the template's lists; nothing in a proposal may depend on prices or news (invariant 3).

## Considered Options

- The model writes the files directly: unverifiable numbers (invariant 2) and no review before the plan changes.
- A free-form plan (any pillars or rule kinds): the rules engine, Piano and the digest are built for the template; a free form would need a rules language.
- Store the plan in the database instead of the files: two sources of truth, and the user could no longer read and edit their plan by hand.
