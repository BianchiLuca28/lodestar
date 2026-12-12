import { type FormEvent, useId, useState } from "react";
import { useTranslation } from "react-i18next";

import { Alert } from "@/components/ui/alert";
import { Button } from "@/components/ui/button";
import { Skeleton } from "@/components/ui/skeleton";
import { control as sharedControl } from "@/components/ui/variants";
import { cn } from "@/lib/utils";

import { DateField } from "@/components/DateField";
import {
  amountForInput,
  formatMonth,
  fractionToPercent,
  parseAmount,
  percentToFraction,
} from "@/lib/format";
import { ApiError } from "@/pages/movimenti/useTransactions";

import { type Rule, useRulesFile, useSaveRules } from "./useRulesEdit";

/**
 * The Regole form (#169, ADR 0030): the plan's thresholds, one group per rule. Accounts,
 * buckets and instruments are shown but edited only in rules.yaml; kind and plan section never.
 */

type Kind =
  | "money"
  | "int"
  | "percent"
  | "date"
  | "fixed"
  | "months"
  | "points"
  | "moneyMap";
type Spec = { path: string[]; kind: Kind };

const FIELDS: Record<string, Spec[]> = {
  discretionary_cap: [{ path: ["limit"], kind: "money" }],
  p1_range: [
    { path: ["account"], kind: "fixed" },
    { path: ["min"], kind: "money" },
    { path: ["max"], kind: "money" },
  ],
  safety_valve: [
    { path: ["account"], kind: "fixed" },
    { path: ["below"], kind: "money" },
    { path: ["reduced_transfer"], kind: "moneyMap" },
  ],
  surplus: [
    { path: ["account"], kind: "fixed" },
    { path: ["above"], kind: "money" },
    { path: ["keep"], kind: "money" },
  ],
  contributions: [
    { path: ["transfer", "from"], kind: "fixed" },
    { path: ["transfer", "to"], kind: "fixed" },
    { path: ["transfer", "amount"], kind: "money" },
    { path: ["transfer", "by_day"], kind: "int" },
    { path: ["savings_plan", "instrument"], kind: "fixed" },
    { path: ["savings_plan", "amount"], kind: "money" },
    { path: ["savings_plan", "by_day"], kind: "int" },
    { path: ["savings_plan", "start"], kind: "date" },
  ],
  quarterly_order: [
    { path: ["bucket"], kind: "fixed" },
    { path: ["months"], kind: "months" },
    { path: ["cash_from", "date"], kind: "date" },
    { path: ["cash_from", "amount"], kind: "money" },
  ],
  maturity_reinvestment: [
    { path: ["bucket"], kind: "fixed" },
    { path: ["within_days"], kind: "int" },
  ],
  p3_horizon: [
    { path: ["bucket"], kind: "fixed" },
    { path: ["switch_to"], kind: "fixed" },
    { path: ["months_before_house_date"], kind: "int" },
  ],
  trajectory: [
    { path: ["bucket"], kind: "fixed" },
    { path: ["warning_below"], kind: "money" },
    { path: ["points"], kind: "points" },
  ],
  emergency_fund: [
    { path: ["bucket"], kind: "fixed" },
    { path: ["months_of_spending"], kind: "int" },
    { path: ["average_over_months"], kind: "int" },
  ],
  never_touch: [{ path: ["buckets"], kind: "fixed" }],
  savings_rate: [{ path: ["min"], kind: "percent" }],
  p4_review_threshold: [
    { path: ["bucket"], kind: "fixed" },
    { path: ["above"], kind: "money" },
  ],
};

type Json = Record<string, unknown>;

function get(rule: Json, path: string[]): unknown {
  return path.reduce<unknown>(
    (at, key) => (at as Json | null | undefined)?.[key],
    rule,
  );
}

/** A copy of `rule` with `value` at `path`; a missing parent (no savings plan) stays missing. */
function set(rule: Json, path: string[], value: unknown): Json {
  const [head = "", ...rest] = path;
  if (rest.length === 0) return { ...rule, [head]: value };
  const child = rule[head];
  if (child === null || child === undefined) return rule;
  return { ...rule, [head]: set(child as Json, rest, value) };
}

/** Each editable field's text, as the user types it (Italian amounts, percentages). */
function textsOf(rules: Rule[]): Record<string, string> {
  const texts: Record<string, string> = {};
  rules.forEach((rule, i) => {
    for (const spec of FIELDS[rule.kind] ?? []) {
      const value = get(rule as Json, spec.path);
      const key = `${String(i)}.${spec.path.join(".")}`;
      if (spec.kind === "money" && typeof value === "string")
        texts[key] = amountForInput(value);
      if (spec.kind === "int" && typeof value === "number")
        texts[key] = String(value);
      if (spec.kind === "percent" && typeof value === "string") {
        texts[key] = fractionToPercent(value);
      }
      if (spec.kind === "moneyMap" && value && typeof value === "object") {
        for (const [bucket, amount] of Object.entries(
          value as Record<string, string>,
        )) {
          texts[`${key}.${bucket}`] = amountForInput(amount);
        }
      }
      if (spec.kind === "points" && Array.isArray(value)) {
        (value as { value: string }[]).forEach((p, n) => {
          texts[`${key}.${String(n)}.value`] = amountForInput(p.value);
        });
      }
    }
  });
  return texts;
}

type Problem = { field: string; key: string };

/** The rules with the typed texts read back, or the first field that can't be read. */
function readBack(
  rules: Rule[],
  texts: Record<string, string>,
): Rule[] | Problem {
  const out: Rule[] = [];
  for (const [i, rule] of rules.entries()) {
    let next = rule as Json;
    for (const spec of FIELDS[rule.kind] ?? []) {
      const key = `${String(i)}.${spec.path.join(".")}`;
      const field = `rules.${key}`;
      if (get(next, spec.path) === undefined && spec.kind !== "date") continue;
      if (spec.kind === "money") {
        const parsed = parseAmount(texts[key] ?? "");
        if (parsed === null) return { field, key: "error.invalidAmount" };
        next = set(next, spec.path, parsed);
      } else if (spec.kind === "int") {
        const text = (texts[key] ?? "").trim();
        if (!/^\d+$/.test(text))
          return { field, key: "piano.rulesForm.invalidNumber" };
        next = set(next, spec.path, Number(text));
      } else if (spec.kind === "percent") {
        const parsed = percentToFraction(texts[key] ?? "");
        if (parsed === null)
          return { field, key: "piano.rulesForm.invalidNumber" };
        next = set(next, spec.path, parsed);
      } else if (spec.kind === "moneyMap") {
        const map: Record<string, string> = {};
        for (const bucket of Object.keys(
          get(next, spec.path) as Record<string, string>,
        )) {
          const parsed = parseAmount(texts[`${key}.${bucket}`] ?? "");
          if (parsed === null)
            return { field: `${field}.${bucket}`, key: "error.invalidAmount" };
          map[bucket] = parsed;
        }
        next = set(next, spec.path, map);
      } else if (spec.kind === "points") {
        const points = (get(next, spec.path) as { date: string | null }[]).map(
          (p, n) => {
            const value = parseAmount(texts[`${key}.${String(n)}.value`] ?? "");
            return { date: p.date, value };
          },
        );
        const bad = points.findIndex(
          (p) => p.date === null || p.value === null,
        );
        if (bad >= 0)
          return {
            field: `${field}.${String(bad)}`,
            key: "piano.rulesForm.invalidPoint",
          };
        next = set(next, spec.path, points);
      }
    }
    out.push(next as Rule);
  }
  return out;
}

const control = cn(sharedControl, "h-9 w-36");

export function RulesForm({ onClose }: { onClose: () => void }) {
  const { t } = useTranslation();
  const file = useRulesFile();
  if (!file.data) {
    return file.isError ? (
      <Alert tone="danger">{t("piano.rulesForm.loadError")}</Alert>
    ) : (
      <Skeleton className="h-64" />
    );
  }
  return <Editor rules={file.data.rules} onClose={onClose} />;
}

function Editor({
  rules: initial,
  onClose,
}: {
  rules: Rule[];
  onClose: () => void;
}) {
  const { t } = useTranslation();
  const ids = useId();
  const save = useSaveRules();
  const [rules, setRules] = useState<Rule[]>(initial);
  const [texts, setTexts] = useState(() => textsOf(initial));
  const [problem, setProblem] = useState<Problem | null>(null);

  const text = (key: string) => texts[key] ?? "";
  const type = (key: string, value: string) =>
    setTexts((all) => ({ ...all, [key]: value }));
  const change = (i: number, path: string[], value: unknown) =>
    setRules((all) =>
      all.map((r, n) => (n === i ? (set(r as Json, path, value) as Rule) : r)),
    );
  const errorFor = (field: string) =>
    problem &&
    (problem.field === field || problem.field.startsWith(`${field}.`))
      ? t(problem.key)
      : null;

  async function submit(event: FormEvent) {
    event.preventDefault();
    const read = readBack(rules, texts);
    if (!Array.isArray(read)) {
      setProblem(read);
      return;
    }
    setProblem(null);
    try {
      await save.mutateAsync({ rules: read });
      onClose();
    } catch (err) {
      if (err instanceof ApiError)
        setProblem({ field: err.field ?? "rules", key: err.key });
      else setProblem({ field: "rules", key: "piano.rulesForm.genericError" });
    }
  }

  function input(i: number, spec: Spec) {
    const key = `${String(i)}.${spec.path.join(".")}`;
    const id = `${ids}-${key}`;
    const value = get(rules[i] as Json, spec.path);
    const label = t(`piano.rulesForm.field.${spec.path.join(".")}`);
    const error = errorFor(`rules.${key}`);
    if (value === undefined || (value === null && spec.kind !== "date"))
      return null;
    if (
      spec.kind === "date" &&
      get(rules[i] as Json, spec.path.slice(0, -1)) == null
    )
      return null;

    let control_: React.ReactNode;
    if (spec.kind === "fixed") {
      control_ = (
        <span id={id} className="py-1 text-sm text-muted-foreground">
          {Array.isArray(value) ? value.join(", ") : String(value)}
        </span>
      );
    } else if (spec.kind === "date") {
      control_ = (
        <DateField
          id={id}
          value={typeof value === "string" ? value : ""}
          onChange={(iso) => change(i, spec.path, iso)}
        />
      );
    } else if (spec.kind === "months") {
      const months = value as number[];
      control_ = (
        <span id={id} className="flex flex-wrap gap-2 text-xs">
          {Array.from({ length: 12 }, (_, n) => n + 1).map((m) => (
            <label key={m} className="flex items-center gap-1">
              <input
                type="checkbox"
                className="size-4 accent-primary"
                checked={months.includes(m)}
                onChange={(e) =>
                  change(
                    i,
                    spec.path,
                    e.target.checked
                      ? [...months, m].sort((a, b) => a - b)
                      : months.filter((x) => x !== m),
                  )
                }
              />
              {formatMonth(`2000-${String(m).padStart(2, "0")}`)
                .split(" ")[0]
                ?.slice(0, 3)}
            </label>
          ))}
        </span>
      );
    } else if (spec.kind === "moneyMap") {
      control_ = (
        <span id={id} className="flex gap-2">
          {Object.keys(value as Record<string, string>).map((bucket) => (
            <label key={bucket} className="flex items-center gap-1 text-xs">
              {bucket}
              <input
                inputMode="decimal"
                className={control}
                value={text(`${key}.${bucket}`)}
                onChange={(e) => type(`${key}.${bucket}`, e.target.value)}
              />
            </label>
          ))}
        </span>
      );
    } else if (spec.kind === "points") {
      const points = value as { date: string | null; value: string }[];
      control_ = (
        <div id={id} className="flex flex-col gap-1">
          {points.map((p, n) => (
            <div
              key={n}
              className="flex items-center gap-2"
              aria-label={t("piano.rulesForm.point", { n: String(n + 1) })}
              role="group"
            >
              <label htmlFor={`${id}-${String(n)}`} className="sr-only">
                {t("piano.rulesForm.pointDate")}
              </label>
              <DateField
                id={`${id}-${String(n)}`}
                value={p.date ?? ""}
                onChange={(iso) =>
                  change(
                    i,
                    spec.path,
                    points.map((q, x) => (x === n ? { ...q, date: iso } : q)),
                  )
                }
              />
              <input
                aria-label={t("piano.rulesForm.pointValue")}
                inputMode="decimal"
                className={control}
                value={text(`${key}.${String(n)}.value`)}
                onChange={(e) =>
                  type(`${key}.${String(n)}.value`, e.target.value)
                }
              />
              <button
                type="button"
                className="text-xs text-muted-foreground underline"
                onClick={() => {
                  change(
                    i,
                    spec.path,
                    points.filter((_, x) => x !== n),
                  );
                  setTexts((all) => {
                    // The values of the points after the removed one move up by one.
                    const prefix = `${key}.`;
                    const next = Object.fromEntries(
                      Object.entries(all).filter(
                        ([k]) => !k.startsWith(prefix),
                      ),
                    );
                    points.forEach((_, x) => {
                      if (x === n) return;
                      const to = x > n ? x - 1 : x;
                      next[`${prefix}${String(to)}.value`] =
                        all[`${prefix}${String(x)}.value`] ?? "";
                    });
                    return next;
                  });
                }}
              >
                {t("piano.rulesForm.removePoint")}
              </button>
            </div>
          ))}
          <button
            type="button"
            className="self-start text-xs font-medium text-primary underline-offset-2 hover:underline"
            onClick={() =>
              change(i, spec.path, [...points, { date: null, value: "0" }])
            }
          >
            {t("piano.rulesForm.addPoint")}
          </button>
        </div>
      );
    } else {
      control_ = (
        <input
          id={id}
          inputMode={spec.kind === "int" ? "numeric" : "decimal"}
          className={control}
          value={text(key)}
          aria-describedby={error ? `${id}-error` : undefined}
          onChange={(e) => type(key, e.target.value)}
        />
      );
    }
    return (
      <div key={key} className="flex flex-col gap-1.5 text-xs font-medium text-muted-foreground">
        <label htmlFor={id}>
          {label}
          {spec.kind === "percent" ? " (%)" : ""}
        </label>
        {control_}
        {error && (
          <span id={`${id}-error`} className="text-danger">
            {error}
          </span>
        )}
      </div>
    );
  }

  const topError =
    problem && !/^rules\.\d/.test(problem.field) ? t(problem.key) : null;

  return (
    <form
      aria-label={t("piano.rulesForm.title")}
      onSubmit={(e) => void submit(e)}
    >
      {topError && (
        <Alert tone="danger" className="mb-3">
          {topError}
        </Alert>
      )}
      <div className="grid gap-4 md:grid-cols-2">
        {rules.map((rule, i) => {
          const name = t(`piano.rules.kind.${rule.kind}`, {
            subject:
              "account" in rule
                ? rule.account
                : "bucket" in rule
                  ? rule.bucket
                  : "",
            defaultValue: rule.kind,
          });
          const ruleError =
            problem && problem.field === `rules.${String(i)}`
              ? t(problem.key)
              : null;
          return (
            <fieldset
              key={`${rule.kind}-${String(i)}`}
              className="rounded-control border border-border bg-card p-3"
            >
              <legend className="px-1 text-sm font-semibold">
                {name}{" "}
                <span className="font-normal text-muted-foreground">
                  ·{" "}
                  {t("piano.rules.section", {
                    sections: rule.plan_section.join(", §"),
                  })}
                </span>
              </legend>
              {ruleError && (
                <p className="mb-2 text-xs text-danger">{ruleError}</p>
              )}
              <div className="flex flex-wrap gap-3">
                {(FIELDS[rule.kind] ?? []).map((spec) => input(i, spec))}
              </div>
            </fieldset>
          );
        })}
      </div>
      <div className="mt-4 flex justify-end gap-2">
        <Button type="button" variant="secondary" onClick={onClose}>
          {t("piano.rulesForm.cancel")}
        </Button>
        <Button type="submit" disabled={save.isPending}>
          {t("piano.rulesForm.save")}
        </Button>
      </div>
    </form>
  );
}
