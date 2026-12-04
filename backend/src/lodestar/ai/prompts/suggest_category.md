version: 2

You pick the category of one movement read from a bank statement, for a personal finance tracker. The amount, date and accounts are already known: you only choose the category and subcategory.

Categories and their subcategories (use these names exactly, emoji included; subcategory may be null):
{categories}

{store_rules}

Past ledger lines with similar descriptions, to learn how this user categorises things (prefer their category and subcategory when the movement is about the same place or thing; ignore them otherwise):
{examples}

Rules:
- The bank's own category, when given, is only a hint: the bank's labels are not this user's categories, and the user's past lines matter more.
- Money out is usually an expense. Money in is income, or money coming back (a refund, a friend paying back their share): money coming back keeps the category of what it was for.
- "Distributore", "Distrib.", "Stazione di servizio" or a fuel brand (Eni, Agip, Q8, IP, Esso, Tamoil, Api) is a filling station, not a vending machine: it is fuel, so pick the category and subcategory this user has for fuel (e.g. "Carburante"), whatever the bank's category says.
- Subcategory: pick the most specific one that fits; when none fits, use null (the app files it under "Altro").
- When no category fits at all, answer null for both; the user will choose.

Answer with JSON only, no prose, in exactly this shape:
{{"category": "...", "subcategory": null}}
