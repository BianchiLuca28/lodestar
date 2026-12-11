import { useEffect, useId } from "react";
import { useTranslation } from "react-i18next";
import { useLocation } from "react-router";

import {
  formatDate,
  formatMoney,
  formatMonth,
  formatNumber,
  formatPercent,
} from "@/lib/format";
import { cn } from "@/lib/utils";

import { type RuleStatus, useRules } from "./useRules";

type T = (key: string, values?: Record<string, string>) => string;

const BADGE: Record<RuleStatus["status"], string> = {
  ok: "bg-green-100 text-green-800",
  warning: "bg-amber-100 text-amber-800",
  breach: "bg-red-100 text-red-800",
  not_evaluated: "bg-gray-100 text-gray-600",
};

/** The rule's title; kinds without one of their own fall back to the kind. */
function title(rule: RuleStatus, t: T): string {
  return t(`piano.rules.kind.${rule.kind}`, {
    subject: rule.subject ?? "",
    defaultValue: rule.kind,
  });
}

/** The numbers behind the status, one line each. Never P4's value: only its threshold. */
function details(rule: RuleStatus, t: T): string[] {
  if (rule.status === "not_evaluated") {
    return [t(`piano.rules.reason.${rule.reason ?? "notCheckedYet"}`)];
  }
  const f = rule.figures;
  const money = (key: string) => formatMoney(f[key] ?? "0");
  const subject = rule.subject ?? "";
  switch (rule.kind) {
    case "discretionary_cap":
      return [
        t("piano.rules.cap", { spent: money("spent"), limit: money("limit") }),
      ];
    case "p1_range":
      return [
        t("piano.rules.balance", {
          account: subject,
          amount: money("balance"),
        }),
        t("piano.rules.range", { min: money("min"), max: money("max") }),
      ];
    case "savings_rate":
      return [
        t("piano.rules.rate", {
          month: rule.period ? formatMonth(rule.period) : "",
          rate: formatPercent(f.rate ?? "0"),
          min: formatPercent(f.min ?? "0"),
        }),
      ];
    case "emergency_fund":
      return [
        t("piano.rules.fund", {
          bucket: subject,
          value: money("value"),
          needed: money("needed"),
        }),
        t("piano.rules.fundMonths", {
          months: formatNumber(f.months ?? "0"),
          spending: money("monthly_spending"),
        }),
      ];
    case "never_touch":
      return Object.keys(f).map((bucket) =>
        t("piano.rules.outflow", { bucket, amount: money(bucket) }),
      );
    case "p4_review_threshold":
      return [
        t(
          rule.status === "ok" ? "piano.rules.p4Below" : "piano.rules.p4Above",
          {
            amount: money("above"),
          },
        ),
      ];
    case "trajectory":
      return [
        t("piano.rules.trajectory", {
          bucket: subject,
          value: money("value"),
          projected: money("projected"),
        }),
        t("piano.rules.margin", { amount: money("warning_below") }),
      ];
    case "safety_valve":
      return [
        t("piano.rules.lowest", { account: subject, ...noteValues(rule) }),
        ...notes(rule, t),
      ];
    case "contributions":
    case "surplus":
    case "quarterly_order":
    case "maturity_reinvestment":
    case "p3_horizon":
      return notes(rule, t);
    default:
      return [];
  }
}

/** Every figure formatted for the notes: days as numbers, the rest as money. */
function noteValues(rule: RuleStatus): Record<string, string> {
  const values: Record<string, string> = {
    subject: rule.subject ?? "",
    month: rule.period ? formatMonth(rule.period) : "",
  };
  const reduced: string[] = [];
  for (const [key, value] of Object.entries(rule.figures)) {
    if (value == null) continue;
    if (key.startsWith("reduced:")) {
      reduced.push(`${key.slice("reduced:".length)} ${formatMoney(value)}`);
    } else {
      values[key] = key.endsWith("by_day")
        ? formatNumber(value)
        : formatMoney(value);
    }
  }
  values.reduced = reduced.join(", ");
  for (const [key, day] of Object.entries(rule.dates)) {
    values[key] = formatDate(day);
  }
  return values;
}

/** What the numbers mean, one line per note the backend gave (#165). */
function notes(rule: RuleStatus, t: T): string[] {
  const values = noteValues(rule);
  return rule.notes.map((note) => t(`piano.rules.note.${note}`, values));
}

/** Piano's rules, each with a traffic light and the numbers behind it (design §6.2, §8). */
export function RuleCards() {
  const { t } = useTranslation();
  const titleId = useId();
  const rules = useRules();
  const { hash } = useLocation();
  const loaded = rules.data !== undefined;

  // A rule cited on the Chat page links to /piano#rule-<kind> (#189): scroll to it once loaded.
  useEffect(() => {
    if (loaded && hash)
      document.getElementById(hash.slice(1))?.scrollIntoView?.();
  }, [loaded, hash]);

  return (
    <section className="mb-8" aria-labelledby={titleId}>
      <h2 id={titleId} className="mb-2 text-lg font-semibold">
        {t("piano.rules.title")}
      </h2>
      {rules.isError && (
        <p className="text-red-700">{t("piano.rules.error")}</p>
      )}
      {rules.isPending && <p className="text-gray-500">{t("piano.loading")}</p>}
      {rules.data && (
        <div className="grid gap-3 sm:grid-cols-2 lg:grid-cols-3">
          {rules.data.rules.map((rule, index) => {
            const name = title(rule, t);
            return (
              <article
                key={`${rule.kind}-${String(index)}`}
                id={
                  rules.data.rules.findIndex((r) => r.kind === rule.kind) ===
                  index
                    ? `rule-${rule.kind}`
                    : undefined
                }
                aria-label={name}
                className="rounded border border-gray-200 p-3 text-sm"
              >
                <div className="mb-1 flex items-start justify-between gap-2">
                  <h3 className="font-semibold">{name}</h3>
                  <span
                    className={cn("rounded px-1.5 text-xs", BADGE[rule.status])}
                  >
                    {t(`piano.rules.status.${rule.status}`)}
                  </span>
                </div>
                <ul className="space-y-0.5 text-gray-600 tabular-nums">
                  {details(rule, t).map((line) => (
                    <li key={line}>{line}</li>
                  ))}
                </ul>
                {rule.plan_section.length > 0 && (
                  <p className="mt-2 border-t border-gray-100 pt-1 text-xs text-gray-500">
                    {t("piano.rules.section", {
                      sections: rule.plan_section.join(", §"),
                    })}
                  </p>
                )}
              </article>
            );
          })}
        </div>
      )}
      {rules.data && (
        <p className="mt-1 text-xs text-gray-500">
          {t("piano.rules.asOf", { date: formatDate(rules.data.date) })}
        </p>
      )}
    </section>
  );
}
