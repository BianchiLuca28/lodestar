import { useEffect, useId } from "react";
import { useTranslation } from "react-i18next";
import { useLocation } from "react-router";

import { Alert } from "@/components/ui/alert";
import { StatusPill, type Tone } from "@/components/ui/badge";
import { Card } from "@/components/ui/card";
import { Skeleton } from "@/components/ui/skeleton";
import {
  formatDate,
  formatMoney,
  formatMonth,
  formatNumber,
  formatPercent,
} from "@/lib/format";

import { type RuleStatus, useRules } from "./useRules";

type T = (key: string, values?: Record<string, string>) => string;

const TONE: Record<RuleStatus["status"], Tone> = {
  ok: "ok",
  warning: "warning",
  breach: "breach",
  not_evaluated: "neutral",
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
    if (loaded && hash) document.getElementById(hash.slice(1))?.scrollIntoView?.();
  }, [loaded, hash]);

  return (
    <section className="mb-6" aria-labelledby={titleId}>
      <h2 id={titleId} className="mb-3 text-base font-semibold tracking-tight">
        {t("piano.rules.title")}
      </h2>
      {rules.isError && <Alert tone="danger" className="mb-3">{t("piano.rules.error")}</Alert>}
      {rules.isPending && (
        <div className="grid gap-3 sm:grid-cols-2 xl:grid-cols-3">
          {[0, 1, 2].map((i) => (
            <Skeleton key={i} className="h-32" />
          ))}
        </div>
      )}
      {rules.data && (
        <div className="grid gap-3 sm:grid-cols-2 xl:grid-cols-3">
          {rules.data.rules.map((rule, index) => {
            const name = title(rule, t);
            return (
              <Card
                as="article"
                key={`${rule.kind}-${String(index)}`}
                id={
                  rules.data.rules.findIndex((r) => r.kind === rule.kind) === index
                    ? `rule-${rule.kind}`
                    : undefined
                }
                aria-label={name}
                className="flex scroll-mt-6 flex-col p-5 text-sm target:ring-2 target:ring-ring"
              >
                <div className="mb-2 flex items-start justify-between gap-2">
                  <h3 className="font-semibold">{name}</h3>
                  <StatusPill tone={TONE[rule.status]}>
                    {t(`piano.rules.status.${rule.status}`)}
                  </StatusPill>
                </div>
                <ul className="space-y-1 text-muted-foreground tabular-nums">
                  {details(rule, t).map((line) => (
                    <li key={line}>{line}</li>
                  ))}
                </ul>
                {rule.plan_section.length > 0 && (
                  <p className="mt-auto border-t border-border pt-2 text-xs text-muted-foreground">
                    {t("piano.rules.section", {
                      sections: rule.plan_section.join(", §"),
                    })}
                  </p>
                )}
              </Card>
            );
          })}
        </div>
      )}
      {rules.data && (
        <p className="mt-2 text-xs text-muted-foreground">
          {t("piano.rules.asOf", { date: formatDate(rules.data.date) })}
        </p>
      )}
    </section>
  );
}
