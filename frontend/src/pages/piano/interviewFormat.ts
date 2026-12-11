import type { TFunction } from "i18next";

import { formatDate, formatMoney, formatPercent } from "@/lib/format";

import type { InterviewQuestion, InterviewValue } from "./usePlanInterview";

type Item = { name: string; amount: string; when?: string | null };

/** A value as the page shows it: euros, dates and rates the Italian way, options by name. */
export function formatValue(v: InterviewValue, t: TFunction): string {
  const one = (x: unknown): string => {
    switch (v.kind) {
      case "amount":
        return formatMoney(String(x));
      case "percent":
        return formatPercent(String(x));
      case "future_date":
      case "date":
        return formatDate(String(x));
      case "option":
        return t(`piano.interview.option.${String(x)}`);
      default:
        return String(x);
    }
  };
  if (v.kind === "items")
    return (v.value as Item[])
      .map((i) =>
        [i.name, formatMoney(i.amount), i.when].filter(Boolean).join(" · "),
      )
      .join("; ");
  return Array.isArray(v.value) ? v.value.map(one).join(", ") : one(v.value);
}

export function valueParams(
  values: InterviewValue[],
  t: TFunction,
): Record<string, string> {
  return Object.fromEntries(
    values.map((v) => [
      v.name,
      v.name === "slot"
        ? t(`piano.interview.slot.${String(v.value)}`)
        : formatValue(v, t),
    ]),
  );
}

/** The suggestion: a single value, or each slot with its label (a bond's name, ISIN, maturity). */
export function suggestionText(q: InterviewQuestion, t: TFunction): string {
  const values = q.suggestion ?? [];
  const [only] = values;
  if (values.length === 1 && only) return formatValue(only, t);
  return values
    .map((v) => `${t(`piano.interview.slot.${v.name}`)}: ${formatValue(v, t)}`)
    .join(" · ");
}
