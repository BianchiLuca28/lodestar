import { useId } from "react";
import { useTranslation } from "react-i18next";
import {
  CartesianGrid,
  Line,
  LineChart,
  ResponsiveContainer,
  Tooltip,
  XAxis,
  YAxis,
} from "recharts";

import { formatMoney, formatMonth } from "@/lib/format";

import { useNetWorth } from "./useOverview";

const compact = new Intl.NumberFormat("it-IT", {
  style: "currency",
  currency: "EUR",
  notation: "compact",
  maximumFractionDigits: 1,
});

/** "2026-03" → "mar 26", for the axis. */
function shortMonth(month: string): string {
  const [name = "", year = ""] = formatMonth(month).split(" ");
  return `${name.slice(0, 3)} ${year.slice(2)}`;
}

/** How cash net worth moved, month by month (issue #96). */
export function NetWorthChart({ month }: { month: string }) {
  const { t } = useTranslation();
  const titleId = useId();
  const netWorth = useNetWorth(month);
  const points = (netWorth.data ?? []).map((p) => ({ month: p.month, value: Number(p.value) }));

  return (
    <section aria-labelledby={titleId} className="rounded border border-gray-200 p-4">
      <h2 id={titleId} className="mb-3 text-lg font-semibold">
        {t("panoramica.netWorthTitle")}
      </h2>
      {netWorth.isError && <p className="text-red-700">{t("panoramica.error")}</p>}
      {netWorth.isPending && <p className="text-gray-500">{t("panoramica.loading")}</p>}
      {netWorth.data && points.length === 0 && (
        <p className="text-gray-500">{t("panoramica.noLedger")}</p>
      )}
      {points.length > 0 && (
        <>
          <div aria-hidden="true" className="h-56 w-full">
            <ResponsiveContainer width="100%" height="100%">
              <LineChart data={points} margin={{ top: 4, right: 8, bottom: 0, left: 8 }}>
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
                  labelFormatter={(label) => formatMonth(String(label))}
                  formatter={(value) => [formatMoney(String(value)), t("panoramica.netWorth")]}
                />
                <Line
                  type="monotone"
                  dataKey="value"
                  stroke="#2563eb"
                  strokeWidth={2}
                  dot={points.length <= 24}
                  isAnimationActive={false}
                />
              </LineChart>
            </ResponsiveContainer>
          </div>
          <table className="sr-only">
            <thead>
              <tr>
                <th>{t("panoramica.month")}</th>
                <th>{t("panoramica.netWorth")}</th>
              </tr>
            </thead>
            <tbody>
              {(netWorth.data ?? []).map((p) => (
                <tr key={p.month}>
                  <td>{formatMonth(p.month)}</td>
                  <td>{formatMoney(p.value)}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </>
      )}
    </section>
  );
}
