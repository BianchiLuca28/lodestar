# plan.md

Your written financial plan, in your own words. It is the source everything else follows: the rules in `rules.yaml` and the instrument policy are the parts of it code can check, and the plan agent, the digest and the Chat page read it to explain what the numbers mean. Lodestar never changes it.

## How it must be written

It's ordinary Markdown with one requirement: **sections are numbered headings**, so rules and answers can cite them.

```markdown
## 5 Rules

### 5.2 Liquidity range

Banca Aurora stays between €1,200 and €2,800.
```

- A heading is one or more `#`, a space, then a number such as `5`, `5.2` or `5.2.1`, optionally with `§` before it (`## §5.2 Liquidity range`).
- A heading without a number can't be cited.
- Each rule's `plan_section` must name a numbered heading here, or the app won't start: `rules.yaml → rules[1].plan_section: plan.md has no section '5.9'`.

## What reads it

- **Piano:** each rule card shows the sections it comes from ("§5.2").
- **The plan agent** ("Chiedi al piano") and **the Chat page** read a section by its number when a question needs it, and cite it as "Piano §5.2". On the Chat page a citation opens the section's text under the answer.
- **The monthly digest's explanation** is checked against the same rules.

A section is read from its heading to the next heading of the same or a higher level, so `5` includes `5.1`–`5.8`.

## What to put in it

The fake persona's plan (`config.example/plan.md`) has: 1 Profile, 2 Goals, 3 Monthly flows, 4 Pillars (one subsection per bucket), 5 Rules (never touch, liquidity range, emergency fund, house bonds, long term, spending, planned expenses, never buy), 6 Calendar, 7 Trajectory. Any structure works, as long as the sections your rules cite exist.

Write what to do and when, not what markets might do: Lodestar is passive by design, and the agents refuse market timing whatever the plan says.

## Limits

- The plan is plain text to Lodestar: numbers written in it aren't checked against `rules.yaml`. When you change a threshold, change both (or edit it on Piano, which changes `rules.yaml` only, and then update the plan).
- A very long section is cut when sent to the model; keep sections focused.
