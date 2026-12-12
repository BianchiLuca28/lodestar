import { type ReactNode, useId } from "react";
import { useTranslation } from "react-i18next";
import { useSearchParams } from "react-router";

import { formatMoney, formatPercent, todayRome } from "@/lib/format";
import { cn } from "@/lib/utils";
import { Alert } from "@/components/ui/alert";
import { Card } from "@/components/ui/card";
import { Segmented } from "@/components/ui/segmented";
import { Skeleton } from "@/components/ui/skeleton";

import { AccountBalances } from "./AccountBalances";
import { MonthPicker } from "./MonthPicker";
import { NetWorthChart } from "./NetWorthChart";
import { SavingsRateChart } from "./SavingsRateChart";
import { SpendingByCategory } from "./SpendingByCategory";
import { TripTotals } from "./TripTotals";
import { type MonthSummary, useMonthSummary } from "./useMonthSummary";
import type { Period } from "./useOverview";

const MONTH = /^\d{4}-(0[1-9]|1[0-2])$/;

/** One of the month's figures: a small label and the number, big. */
function Figure({ title, children }: { title: string; children: ReactNode }) {
  const id = useId();
  return (
    <Card role="group" aria-labelledby={id} className="flex flex-col gap-1.5 p-5">
      <span id={id} className="text-xs font-medium text-muted-foreground">
        {title}
      </span>
      {children}
    </Card>
  );
}

function Amount({ value, className }: { value: string; className?: string }) {
  return (
    <span className={cn("text-2xl font-bold tracking-tight tabular-nums", className)}>{formatMoney(value)}</span>
  );
}

function rate(value: string | null): string {
  return value === null ? "—" : formatPercent(value);
}

/** Discretionary spending against the cap from rules.yaml (design §6.2), with what is left. */
function Discretionary({ summary }: { summary: MonthSummary }) {
  const { t } = useTranslation();
  const spent = Number(summary.discretionary);
  const cap = summary.cap === null ? null : Number(summary.cap);
  const over = cap !== null && spent > cap;
  return (
    <Figure title={t("panoramica.discretionary")}>
      <div className="flex items-baseline gap-2">
        <Amount value={summary.discretionary} className={over ? "text-danger" : undefined} />
        {summary.cap !== null && (
          <span className="text-sm text-muted-foreground">
            {t("panoramica.ofCap", { cap: formatMoney(summary.cap) })}
          </span>
        )}
      </div>
      {cap !== null && (
        <>
          <div
            role="progressbar"
            aria-label={t("panoramica.discretionary")}
            aria-valuemin={0}
            aria-valuemax={cap}
            aria-valuenow={spent}
            data-over={over}
            className="mt-1 h-2 w-full overflow-hidden rounded-full bg-muted"
          >
            <div
              className={cn("h-full rounded-full", over ? "bg-danger" : "bg-primary")}
              style={{ width: `${String(Math.min(100, cap ? (spent / cap) * 100 : 100))}%` }}
            />
          </div>
          <span className={cn("text-sm", over ? "font-medium text-danger" : "text-muted-foreground")}>
            {over
              ? t("panoramica.overCap", { amount: formatMoney(String(spent - cap)) })
              : t("panoramica.left", { amount: formatMoney(String(cap - spent)) })}
          </span>
        </>
      )}
    </Figure>
  );
}

type Chart = "worth" | "savings";

/** Which of the two charts sharing the space is shown; kept in the URL (?chart=savings). */
function ChartChooser({ chart, onChange }: { chart: Chart; onChange: (c: Chart) => void }) {
  const { t } = useTranslation();
  return (
    <Segmented
      label={t("panoramica.chart")}
      value={chart}
      onChange={onChange}
      className="self-end"
      options={(["worth", "savings"] as const).map((c) => ({ value: c, label: t(`panoramica.charts.${c}`) }))}
    />
  );
}

/** How the chosen month went (design §8, F10). The numbers are computed by the backend. */
export function PanoramicaPage() {
  const { t } = useTranslation();
  const [search, setSearch] = useSearchParams();
  const chosen = search.get("month") ?? "";
  const month = MONTH.test(chosen) ? chosen : todayRome().slice(0, 7);
  const period: Period = search.get("period") === "year" ? "year" : "month";
  const chart: Chart = search.get("chart") === "savings" ? "savings" : "worth";
  const summary = useMonthSummary(month);

  const pick = (value: string) =>
    setSearch((prev) => {
      const next = new URLSearchParams(prev);
      if (MONTH.test(value)) next.set("month", value);
      else next.delete("month");
      return next;
    });

  const chooseChart = (value: Chart) =>
    setSearch((prev) => {
      const next = new URLSearchParams(prev);
      if (value === "savings") next.set("chart", "savings");
      else next.delete("chart");
      return next;
    });

  const choosePeriod = (value: Period) =>
    setSearch((prev) => {
      const next = new URLSearchParams(prev);
      if (value === "year") next.set("period", "year");
      else next.delete("period");
      return next;
    });

  return (
    <section>
      <div className="mb-5 flex flex-wrap items-center justify-between gap-3">
        <h1 className="text-2xl font-bold">{t("nav.panoramica")}</h1>
        <MonthPicker
          month={month}
          lastYear={Number(todayRome().slice(0, 4)) + 1}
          onChange={pick}
        />
      </div>

      {summary.isError && <Alert tone="danger" className="mb-3">{t("panoramica.error")}</Alert>}
      {summary.isPending && (
        <div className="grid grid-cols-1 gap-3 md:grid-cols-2 lg:grid-cols-4">
          <Skeleton className="h-28 md:col-span-2 lg:col-span-4" />
          {[0, 1, 2, 3].map((i) => (
            <Skeleton key={i} className="h-24" />
          ))}
        </div>
      )}
      {summary.data && (
        <div className="grid grid-cols-1 gap-3 md:grid-cols-2 lg:grid-cols-4">
          <div className="md:col-span-2 lg:col-span-4">
            <Discretionary summary={summary.data} />
          </div>
          <Figure title={t("panoramica.income")}>
            <Amount value={summary.data.income} className="text-success" />
          </Figure>
          <Figure title={t("panoramica.expenses")}>
            <Amount value={summary.data.expenses} />
          </Figure>
          <Figure title={t("panoramica.saved")}>
            <Amount value={summary.data.saved} />
          </Figure>
          <Figure title={t("panoramica.savingsRate")}>
            <span className="text-2xl font-bold tracking-tight tabular-nums">
              {rate(summary.data.savings_rate)}
            </span>
            <span className="text-sm text-muted-foreground">
              {t("panoramica.last12Months")}{" "}
              <span className="tabular-nums">{rate(summary.data.savings_rate_12m)}</span>
            </span>
          </Figure>
        </div>
      )}

      <div className="mt-6 grid grid-cols-1 gap-3 lg:grid-cols-[minmax(0,1fr)_minmax(0,2fr)]">
        <AccountBalances month={month} />
        <div className="flex flex-col gap-2">
          <ChartChooser chart={chart} onChange={chooseChart} />
          {chart === "savings" ? (
            <SavingsRateChart month={month} />
          ) : (
            <NetWorthChart month={month} />
          )}
        </div>
      </div>

      <div className="mt-3 grid grid-cols-1 gap-3 lg:grid-cols-2">
        <SpendingByCategory month={month} period={period} onPeriod={choosePeriod} />
        <TripTotals />
      </div>
    </section>
  );
}
