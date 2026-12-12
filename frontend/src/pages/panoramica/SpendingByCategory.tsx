import { useId } from "react";
import { useTranslation } from "react-i18next";

import { formatMoney, formatMonth } from "@/lib/format";
import { Alert } from "@/components/ui/alert";
import { Card } from "@/components/ui/card";
import { EmptyState } from "@/components/ui/empty-state";
import { Segmented } from "@/components/ui/segmented";
import { Skeleton } from "@/components/ui/skeleton";

import { type Period, useCategories } from "./useOverview";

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
    <Card as="section" aria-labelledby={titleId} className="p-5">
      <div className="mb-4 flex flex-wrap items-center justify-between gap-2">
        <h2 id={titleId} className="text-base font-semibold tracking-tight">
          {title}
        </h2>
        <Segmented
          label={t("panoramica.period")}
          value={period}
          onChange={onPeriod}
          options={(["month", "year"] as const).map((p) => ({ value: p, label: t(`panoramica.periods.${p}`) }))}
        />
      </div>
      {query.isError && <Alert tone="danger" className="mb-3">{t("panoramica.error")}</Alert>}
      {query.isPending && <Skeleton className="h-40" />}
      {query.data && categories.length === 0 && <EmptyState title={t("panoramica.noSpending")} />}
      {categories.length > 0 && (
        <ol className="flex flex-col gap-2.5">
          {categories.map((c) => (
            <li
              key={c.category}
              className="grid grid-cols-[minmax(0,12rem)_1fr_auto] items-center gap-3 text-sm"
            >
              <span className="truncate">{c.category}</span>
              <span aria-hidden="true" className="h-2.5 rounded-full bg-muted">
                <span
                  className="block h-full rounded-full bg-primary"
                  style={{ width: `${String(largest ? (Number(c.spent) / largest) * 100 : 0)}%` }}
                />
              </span>
              <span className="tabular-nums">{formatMoney(c.spent)}</span>
            </li>
          ))}
        </ol>
      )}
    </Card>
  );
}
