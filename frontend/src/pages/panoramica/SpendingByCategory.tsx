import { useId } from "react";
import { useTranslation } from "react-i18next";

import { formatMoney, formatMonth } from "@/lib/format";
import { cn } from "@/lib/utils";

import { type Period, useCategories } from "./useOverview";

function Toggle({ period, onChange }: { period: Period; onChange: (p: Period) => void }) {
  const { t } = useTranslation();
  return (
    <div
      role="group"
      aria-label={t("panoramica.period")}
      className="flex overflow-hidden rounded border border-gray-300 text-sm"
    >
      {(["month", "year"] as const).map((p) => (
        <button
          key={p}
          type="button"
          aria-pressed={period === p}
          onClick={() => onChange(p)}
          className={cn(
            "px-3 py-1",
            period === p ? "bg-gray-900 text-white" : "text-gray-700 hover:bg-gray-100",
          )}
        >
          {t(`panoramica.periods.${p}`)}
        </button>
      ))}
    </div>
  );
}

/** Where the money went (issue #95): one bar per category, largest first. */
export function SpendingByCategory({
  month,
  period,
  onPeriod,
}: {
  month: string;
  period: Period;
  onPeriod: (p: Period) => void;
}) {
  const { t } = useTranslation();
  const titleId = useId();
  const query = useCategories(month, period);
  const shown = query.data?.period ?? period;
  const title =
    shown === "year"
      ? t("panoramica.whereYear", { year: month.slice(0, 4) })
      : t("panoramica.whereMonth", { month: formatMonth(month) });
  const categories = query.data?.categories ?? [];
  const largest = Math.max(0, ...categories.map((c) => Number(c.spent)));

  return (
    <section aria-labelledby={titleId} className="rounded border border-gray-200 p-4">
      <div className="mb-3 flex flex-wrap items-center justify-between gap-2">
        <h2 id={titleId} className="text-lg font-semibold">
          {title}
        </h2>
        <Toggle period={period} onChange={onPeriod} />
      </div>
      {query.isError && <p className="text-red-700">{t("panoramica.error")}</p>}
      {query.isPending && <p className="text-gray-500">{t("panoramica.loading")}</p>}
      {query.data && categories.length === 0 && (
        <p className="text-gray-500">{t("panoramica.noSpending")}</p>
      )}
      {categories.length > 0 && (
        <ol className="flex flex-col gap-2">
          {categories.map((c) => (
            <li
              key={c.category}
              className="grid grid-cols-[minmax(0,12rem)_1fr_auto] items-center gap-3 text-sm"
            >
              <span className="truncate">{c.category}</span>
              <span aria-hidden="true" className="h-3 rounded bg-gray-100">
                <span
                  className="block h-full rounded bg-blue-600"
                  style={{ width: `${String(largest ? (Number(c.spent) / largest) * 100 : 0)}%` }}
                />
              </span>
              <span className="tabular-nums">{formatMoney(c.spent)}</span>
            </li>
          ))}
        </ol>
      )}
    </section>
  );
}
