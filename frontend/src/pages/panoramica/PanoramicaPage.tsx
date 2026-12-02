import { type ReactNode, useId } from "react";
import { useTranslation } from "react-i18next";
import { useSearchParams } from "react-router";

import { formatMoney, formatPercent, todayRome } from "@/lib/format";
import { cn } from "@/lib/utils";

import { AccountBalances } from "./AccountBalances";
import { MonthPicker } from "./MonthPicker";
import { NetWorthChart } from "./NetWorthChart";
import { SavingsRateChart } from "./SavingsRateChart";
import { SpendingByCategory } from "./SpendingByCategory";
import { TripTotals } from "./TripTotals";
import { type MonthSummary, useMonthSummary } from "./useMonthSummary";
import type { Period } from "./useOverview";

const MONTH = /^\d{4}-(0[1-9]|1[0-2])$/;

function Card({ title, children }: { title: string; children: ReactNode }) {
  const id = useId();
  return (
    <div
      role="group"
      aria-labelledby={id}
      className="flex flex-col gap-1 rounded border border-gray-200 p-4"
    >
      <span id={id} className="text-xs text-gray-500">
        {title}
      </span>
      {children}
    </div>
  );
}

function Amount({ value, className }: { value: string; className?: string }) {
  return <span className={cn("text-xl font-semibold tabular-nums", className)}>{formatMoney(value)}</span>;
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
    <Card title={t("panoramica.discretionary")}>
      <div className="flex items-baseline gap-2">
        <Amount value={summary.discretionary} className={over ? "text-red-700" : undefined} />
        {summary.cap !== null && (
          <span className="text-sm text-gray-500">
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
            className="h-2 w-full overflow-hidden rounded bg-gray-100"
          >
            <div
              className={cn("h-full", over ? "bg-red-600" : "bg-blue-600")}
              style={{ width: `${String(Math.min(100, cap ? (spent / cap) * 100 : 100))}%` }}
            />
          </div>
          <span className={cn("text-sm", over ? "text-red-700" : "text-gray-600")}>
            {over
              ? t("panoramica.overCap", { amount: formatMoney(String(spent - cap)) })
              : t("panoramica.left", { amount: formatMoney(String(cap - spent)) })}
          </span>
        </>
      )}
    </Card>
  );
}

type Chart = "worth" | "savings";

/** Which of the two charts sharing the space is shown; kept in the URL (?chart=savings). */
function ChartChooser({ chart, onChange }: { chart: Chart; onChange: (c: Chart) => void }) {
  const { t } = useTranslation();
  return (
    <div
      role="group"
      aria-label={t("panoramica.chart")}
      className="flex self-end overflow-hidden rounded border border-gray-300 text-sm"
    >
      {(["worth", "savings"] as const).map((c) => (
        <button
          key={c}
          type="button"
          aria-pressed={chart === c}
          onClick={() => onChange(c)}
          className={cn(
            "px-3 py-1",
            chart === c ? "bg-gray-900 text-white" : "text-gray-700 hover:bg-gray-100",
          )}
        >
          {t(`panoramica.charts.${c}`)}
        </button>
      ))}
    </div>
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
      <div className="mb-4 flex items-center justify-between">
        <h1 className="text-2xl font-semibold">{t("nav.panoramica")}</h1>
        <MonthPicker
          month={month}
          lastYear={Number(todayRome().slice(0, 4)) + 1}
          onChange={pick}
        />
      </div>

      {summary.isError && <p className="text-red-700">{t("panoramica.error")}</p>}
      {summary.isPending && <p className="text-gray-500">{t("panoramica.loading")}</p>}
      {summary.data && (
        <div className="grid grid-cols-1 gap-3 md:grid-cols-2 lg:grid-cols-4">
          <div className="md:col-span-2 lg:col-span-4">
            <Discretionary summary={summary.data} />
          </div>
          <Card title={t("panoramica.income")}>
            <Amount value={summary.data.income} className="text-green-700" />
          </Card>
          <Card title={t("panoramica.expenses")}>
            <Amount value={summary.data.expenses} className="text-red-700" />
          </Card>
          <Card title={t("panoramica.saved")}>
            <Amount value={summary.data.saved} />
          </Card>
          <Card title={t("panoramica.savingsRate")}>
            <span className="text-xl font-semibold tabular-nums">
              {rate(summary.data.savings_rate)}
            </span>
            <span className="text-sm text-gray-600">
              {t("panoramica.last12Months")}{" "}
              <span className="tabular-nums">{rate(summary.data.savings_rate_12m)}</span>
            </span>
          </Card>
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
