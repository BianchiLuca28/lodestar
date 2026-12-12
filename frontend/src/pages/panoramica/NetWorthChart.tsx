import { useId } from "react";
import { useTranslation } from "react-i18next";
import {
  Area,
  AreaChart,
  CartesianGrid,
  ResponsiveContainer,
  Tooltip,
  XAxis,
  YAxis,
} from "recharts";

import { ChartLegend } from "@/components/chart/ChartLegend";
import { ChartTooltip } from "@/components/chart/ChartTooltip";
import { areaProps, cursorProps, gridProps, xAxisProps, yAxisProps } from "@/components/chart/presets";
import { Alert } from "@/components/ui/alert";
import { Card } from "@/components/ui/card";
import { EmptyState } from "@/components/ui/empty-state";
import { Checkbox } from "@/components/ui/form";
import { Skeleton } from "@/components/ui/skeleton";
import { colorsFor } from "@/lib/chartTheme";
import { formatMoney, formatMonth } from "@/lib/format";
import { HIDDEN_BUCKET, useShowP4 } from "@/lib/useShowP4";

import { type NetWorthPoint, useNetWorth } from "./useOverview";

const compact = new Intl.NumberFormat("it-IT", {
  style: "currency",
  currency: "EUR",
  notation: "compact",
  maximumFractionDigits: 1,
});

const SERIES = ["cash", "positions"] as const;
const COLORS = colorsFor(SERIES);

/** "2026-03" → "mar 26", for the axis. */
function shortMonth(month: string): string {
  const [name = "", year = ""] = formatMonth(month).split(" ");
  return `${name.slice(0, 3)} ${year.slice(2)}`;
}

/** Euros as cents, so sums of API amounts stay exact. */
const cents = (amount: string) => Math.round(Number(amount) * 100);
const euros = (c: number) => (c / 100).toFixed(2);

type Row = { month: string; cash: string; positions: string; total: string; atCost: boolean };

/** One month's figures, leaving P4's positions out when they are hidden. */
function rowOf(point: NetWorthPoint, showP4: boolean): Row {
  const shown = point.positions.filter((b) => showP4 || b.bucket !== HIDDEN_BUCKET);
  const positions = shown.reduce((sum, b) => sum + cents(b.value), 0);
  return {
    month: point.month,
    cash: point.cash,
    positions: euros(positions),
    total: euros(cents(point.cash) + positions),
    atCost: shown.some((b) => b.at_cost),
  };
}

/**
 * How net worth moved, month by month (issues #96, #104): the cash of every account and the
 * investments held at each month end, stacked. The backend values everything; this only adds
 * up the buckets shown, P4 being hideable as on Portafoglio.
 */
export function NetWorthChart({ month }: { month: string }) {
  const { t } = useTranslation();
  const titleId = useId();
  const netWorth = useNetWorth(month);
  const [showP4, setShowP4] = useShowP4();
  const rows = (netWorth.data ?? []).map((p) => rowOf(p, showP4));
  const series = rows.map((r) => ({
    month: r.month,
    cash: Number(r.cash),
    positions: Number(r.positions),
  }));
  const atCost = rows.filter((r) => r.atCost).map((r) => shortMonth(r.month));
  const names: Record<string, string> = {
    cash: t("panoramica.cash"),
    positions: t("panoramica.investments"),
  };

  return (
    <Card as="section" aria-labelledby={titleId} className="p-5">
      <div className="mb-4 flex flex-wrap items-center justify-between gap-2">
        <h2 id={titleId} className="text-base font-semibold tracking-tight">
          {t("panoramica.netWorthTitle")}
        </h2>
        <label className="flex items-center gap-2 text-sm text-muted-foreground">
          <Checkbox
            checked={showP4}
            onChange={(e) => setShowP4(e.target.checked)}
          />
          {t("panoramica.showP4")}
        </label>
      </div>
      {netWorth.isError && <Alert tone="danger" className="mb-3">{t("panoramica.error")}</Alert>}
      {netWorth.isPending && <Skeleton className="h-56" />}
      {netWorth.data && rows.length === 0 && <EmptyState title={t("panoramica.noLedger")} />}
      {rows.length > 0 && (
        <>
          <div aria-hidden="true" className="h-56 w-full">
            <ResponsiveContainer width="100%" height="100%">
              <AreaChart data={series} margin={{ top: 4, right: 8, bottom: 0, left: 8 }}>
                <CartesianGrid {...gridProps} />
                <XAxis dataKey="month" tickFormatter={shortMonth} {...xAxisProps} />
                <YAxis tickFormatter={(v: number) => compact.format(v)} {...yAxisProps} />
                <Tooltip
                  cursor={cursorProps}
                  content={
                    <ChartTooltip
                      names={names}
                      formatLabel={(label) => {
                        const row = rows.find((r) => r.month === String(label));
                        const total = row ? ` · ${t("panoramica.total")} ${formatMoney(row.total)}` : "";
                        return `${formatMonth(String(label))}${total}`;
                      }}
                    />
                  }
                />
                {SERIES.map((key) => (
                  <Area
                    key={key}
                    type="monotone"
                    dataKey={key}
                    stackId="worth"
                    stroke={COLORS[key]}
                    fill={COLORS[key]}
                    {...areaProps}
                  />
                ))}
              </AreaChart>
            </ResponsiveContainer>
          </div>
          <ChartLegend
            items={SERIES.map((key) => ({ key, label: names[key] ?? key, color: COLORS[key] ?? "" }))}
          />
          {atCost.length > 0 && (
            <p className="mt-2 text-xs text-muted-foreground">
              {t("panoramica.atCost", { months: atCost.join(", ") })}
            </p>
          )}
          <div className="sr-only">
            <table>
              <thead>
                <tr>
                  <th>{t("panoramica.month")}</th>
                  <th>{names.cash}</th>
                  <th>{names.positions}</th>
                  <th>{t("panoramica.total")}</th>
                </tr>
              </thead>
              <tbody>
                {rows.map((r) => (
                  <tr key={r.month}>
                    <td>{formatMonth(r.month)}</td>
                    <td>{formatMoney(r.cash)}</td>
                    <td>{formatMoney(r.positions)}</td>
                    <td>{formatMoney(r.total)}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </>
      )}
    </Card>
  );
}
