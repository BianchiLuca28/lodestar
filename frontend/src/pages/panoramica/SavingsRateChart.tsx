import { useId } from "react";
import { useTranslation } from "react-i18next";
import {
  CartesianGrid,
  Line,
  LineChart,
  ReferenceLine,
  ResponsiveContainer,
  Tooltip,
  XAxis,
  YAxis,
} from "recharts";

import { formatMonth, formatPercent } from "@/lib/format";

import { useSavingsRate } from "./useOverview";

const LINE_COLOR = "#2563eb";
const BELOW_COLOR = "#dc2626";
const TARGET_COLOR = "#6b7280";

const axisPercent = new Intl.NumberFormat("it-IT", { style: "percent", maximumFractionDigits: 0 });

/** "2026-03" → "mar 26", for the axis. */
function shortMonth(month: string): string {
  const [name = "", year = ""] = formatMonth(month).split(" ");
  return `${name.slice(0, 3)} ${year.slice(2)}`;
}

type Point = { month: string; rate: number | null; below: boolean };

/** A month's dot: red and larger when below the target. */
function Dot({ cx, cy, payload }: { cx?: number; cy?: number; payload?: Point }) {
  if (cx === undefined || cy === undefined || !payload || payload.rate === null) return null;
  return (
    <circle
      cx={cx}
      cy={cy}
      r={payload.below ? 5 : 3}
      fill={payload.below ? BELOW_COLOR : LINE_COLOR}
      stroke="white"
      strokeWidth={1}
    />
  );
}

/**
 * Each month's savings rate against the plan's target (issue #116). The rates and which months
 * fall below the target come from the backend; a month without income has no point.
 */
export function SavingsRateChart({ month }: { month: string }) {
  const { t } = useTranslation();
  const titleId = useId();
  const query = useSavingsRate(month);
  const data = query.data;
  const points: Point[] = (data?.months ?? []).map((m) => ({
    month: m.month,
    rate: m.rate === null || m.rate === undefined ? null : Number(m.rate),
    below: m.below,
  }));

  return (
    <section aria-labelledby={titleId} className="rounded border border-gray-200 p-4">
      <h2 id={titleId} className="mb-1 text-lg font-semibold">
        {t("panoramica.savingsTitle")}
      </h2>
      {data && (
        <p className="mb-3 text-xs text-gray-500">
          {data.target !== null && data.target !== undefined
            ? t("panoramica.savingsTarget", { target: formatPercent(data.target) })
            : t("panoramica.savingsNoTarget")}
        </p>
      )}
      {query.isError && <p className="text-red-700">{t("panoramica.error")}</p>}
      {query.isPending && <p className="text-gray-500">{t("panoramica.loading")}</p>}
      {data && points.length === 0 && <p className="text-gray-500">{t("panoramica.noLedger")}</p>}
      {data && points.length > 0 && (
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
                  tickFormatter={(v: number) => axisPercent.format(v)}
                  tick={{ fontSize: 12, fill: "#6b7280" }}
                  width={48}
                />
                <Tooltip
                  labelFormatter={(label) => formatMonth(String(label))}
                  formatter={(value) => [formatPercent(String(value)), t("panoramica.savingsRate")]}
                />
                {data.target !== null && data.target !== undefined && (
                  <ReferenceLine
                    y={Number(data.target)}
                    stroke={TARGET_COLOR}
                    strokeDasharray="6 4"
                    ifOverflow="extendDomain"
                  />
                )}
                <Line
                  type="monotone"
                  dataKey="rate"
                  stroke={LINE_COLOR}
                  strokeWidth={2}
                  dot={<Dot />}
                  activeDot={false}
                  connectNulls={false}
                  isAnimationActive={false}
                />
              </LineChart>
            </ResponsiveContainer>
          </div>
          <table className="sr-only">
            <thead>
              <tr>
                <th>{t("panoramica.month")}</th>
                <th>{t("panoramica.savingsRate")}</th>
                <th>{t("panoramica.savingsVsTarget")}</th>
              </tr>
            </thead>
            <tbody>
              {data.months.map((m) => (
                <tr key={m.month}>
                  <td>{formatMonth(m.month)}</td>
                  <td>{m.rate === null || m.rate === undefined ? "—" : formatPercent(m.rate)}</td>
                  <td>{m.below ? t("panoramica.belowTarget") : ""}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </>
      )}
    </section>
  );
}
