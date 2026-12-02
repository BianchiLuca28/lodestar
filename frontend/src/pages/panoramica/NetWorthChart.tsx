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

import { formatMoney, formatMonth } from "@/lib/format";
import { HIDDEN_BUCKET, useShowP4 } from "@/lib/useShowP4";

import { type NetWorthPoint, useNetWorth } from "./useOverview";

const compact = new Intl.NumberFormat("it-IT", {
  style: "currency",
  currency: "EUR",
  notation: "compact",
  maximumFractionDigits: 1,
});

const CASH_COLOR = "#2563eb";
const POSITIONS_COLOR = "#059669";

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
    <section aria-labelledby={titleId} className="rounded border border-gray-200 p-4">
      <div className="mb-3 flex flex-wrap items-center justify-between gap-2">
        <h2 id={titleId} className="text-lg font-semibold">
          {t("panoramica.netWorthTitle")}
        </h2>
        <label className="flex items-center gap-2 text-sm text-gray-600">
          <input
            type="checkbox"
            checked={showP4}
            onChange={(e) => setShowP4(e.target.checked)}
          />
          {t("panoramica.showP4")}
        </label>
      </div>
      {netWorth.isError && <p className="text-red-700">{t("panoramica.error")}</p>}
      {netWorth.isPending && <p className="text-gray-500">{t("panoramica.loading")}</p>}
      {netWorth.data && rows.length === 0 && (
        <p className="text-gray-500">{t("panoramica.noLedger")}</p>
      )}
      {rows.length > 0 && (
        <>
          <div aria-hidden="true" className="h-56 w-full">
            <ResponsiveContainer width="100%" height="100%">
              <AreaChart data={series} margin={{ top: 4, right: 8, bottom: 0, left: 8 }}>
                <CartesianGrid stroke="#e5e7eb" vertical={false} />
                <XAxis
                  dataKey="month"
                  tickFormatter={shortMonth}
                  tick={{ fontSize: 12, fill: "#6b7280" }}
                  minTickGap={16}
                />
                <YAxis
                  tickFormatter={(v: number) => compact.format(v)}
                  tick={{ fontSize: 12, fill: "#6b7280" }}
                  width={64}
                />
                <Tooltip
                  labelFormatter={(label) => {
                    const row = rows.find((r) => r.month === String(label));
                    const total = row ? ` · ${t("panoramica.total")} ${formatMoney(row.total)}` : "";
                    return `${formatMonth(String(label))}${total}`;
                  }}
                  formatter={(value, name) => [
                    formatMoney(String(value)),
                    names[String(name)] ?? String(name),
                  ]}
                />
                <Area
                  type="monotone"
                  dataKey="cash"
                  stackId="worth"
                  stroke={CASH_COLOR}
                  fill={CASH_COLOR}
                  fillOpacity={0.25}
                  isAnimationActive={false}
                />
                <Area
                  type="monotone"
                  dataKey="positions"
                  stackId="worth"
                  stroke={POSITIONS_COLOR}
                  fill={POSITIONS_COLOR}
                  fillOpacity={0.25}
                  isAnimationActive={false}
                />
              </AreaChart>
            </ResponsiveContainer>
          </div>
          <ul className="mt-2 flex gap-4 text-xs text-gray-600">
            <li className="flex items-center gap-1">
              <span aria-hidden="true" className="inline-block h-2 w-3" style={{ background: CASH_COLOR }} />
              {names.cash}
            </li>
            <li className="flex items-center gap-1">
              <span
                aria-hidden="true"
                className="inline-block h-2 w-3"
                style={{ background: POSITIONS_COLOR }}
              />
              {names.positions}
            </li>
          </ul>
          {atCost.length > 0 && (
            <p className="mt-2 text-xs text-gray-500">
              {t("panoramica.atCost", { months: atCost.join(", ") })}
            </p>
          )}
          <table className="sr-only">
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
        </>
      )}
    </section>
  );
}
