import { useId } from "react";
import { useTranslation } from "react-i18next";
import {
  Area,
  CartesianGrid,
  ComposedChart,
  Line,
  ResponsiveContainer,
  Tooltip,
  XAxis,
  YAxis,
} from "recharts";

import { formatDate, formatMoney } from "@/lib/format";

import { type TrajectoryPoint, useTrajectory } from "./usePlan";

const compact = new Intl.NumberFormat("it-IT", {
  style: "currency",
  currency: "EUR",
  notation: "compact",
  maximumFractionDigits: 1,
});

// Validated with the dataviz palette check: distinct for colour-blind readers; the projection
// is also dashed, so it never depends on colour alone.
const VALUE_COLOR = "#2563eb";
const PLAN_COLOR = "#059669";

/** "2026-03-31" → "mar 26", for the axis. */
function shortDate(iso: string): string {
  const month = new Intl.DateTimeFormat("it-IT", {
    month: "short",
    timeZone: "UTC",
  });
  const [year = "", m = "1"] = iso.split("-");
  return `${month.format(new Date(Date.UTC(Number(year), Number(m) - 1, 1)))} ${year.slice(2)}`;
}

const num = (amount: string | null) =>
  amount === null ? null : Number(amount);
const money = (amount: string | null) =>
  amount === null ? "—" : formatMoney(amount);

/**
 * Is P3 on the plan's trajectory? (#168, design §6.2): its value at each month end, as
 * Portafoglio values it, against the projection and the warning band under it. Everything is
 * computed by the backend; this only draws it.
 */
export function TrajectoryChart() {
  const { t } = useTranslation();
  const titleId = useId();
  const trajectory = useTrajectory();
  const data = trajectory.data;
  const points: TrajectoryPoint[] = data?.points ?? [];
  const series = points.map((p) => ({
    date: p.date,
    value: num(p.value),
    projected: num(p.projected),
    band:
      p.floor !== null && p.projected !== null
        ? [Number(p.floor), Number(p.projected)]
        : null,
  }));
  const atCost = points.some((p) => p.at_cost);
  const names: Record<string, string> = {
    value: t("piano.trajectory.value", { bucket: data?.bucket ?? "" }),
    projected: t("piano.trajectory.projected"),
    band: t("piano.trajectory.band", {
      amount: money(data?.warning_below ?? null),
    }),
  };

  return (
    <section
      aria-labelledby={titleId}
      className="mb-8 rounded border border-gray-200 p-4"
    >
      <h2 id={titleId} className="mb-3 text-lg font-semibold">
        {t("piano.trajectory.title", { bucket: data?.bucket ?? "P3" })}
      </h2>
      {trajectory.isError && (
        <p className="text-red-700">{t("piano.trajectory.error")}</p>
      )}
      {trajectory.isPending && (
        <p className="text-gray-500">{t("piano.loading")}</p>
      )}
      {data && data.bucket === null && (
        <p className="text-gray-500">{t("piano.trajectory.noRule")}</p>
      )}
      {points.length > 0 && (
        <>
          <div aria-hidden="true" className="h-64 w-full">
            <ResponsiveContainer width="100%" height="100%">
              <ComposedChart
                data={series}
                margin={{ top: 4, right: 8, bottom: 0, left: 8 }}
              >
                <CartesianGrid stroke="#e5e7eb" vertical={false} />
                <XAxis
                  dataKey="date"
                  tickFormatter={shortDate}
                  tick={{ fontSize: 12, fill: "#6b7280" }}
                  minTickGap={24}
                />
                <YAxis
                  tickFormatter={(v: number) => compact.format(v)}
                  tick={{ fontSize: 12, fill: "#6b7280" }}
                  width={64}
                />
                <Tooltip
                  labelFormatter={(label) => formatDate(String(label))}
                  formatter={(value, name) => [
                    Array.isArray(value)
                      ? value.map((v) => formatMoney(String(v))).join(" – ")
                      : formatMoney(String(value)),
                    names[String(name)] ?? String(name),
                  ]}
                />
                <Area
                  dataKey="band"
                  stroke="none"
                  fill={PLAN_COLOR}
                  fillOpacity={0.12}
                  isAnimationActive={false}
                  connectNulls={false}
                />
                <Line
                  dataKey="projected"
                  stroke={PLAN_COLOR}
                  strokeWidth={2}
                  strokeDasharray="6 4"
                  dot={false}
                  isAnimationActive={false}
                  connectNulls={false}
                />
                <Line
                  dataKey="value"
                  stroke={VALUE_COLOR}
                  strokeWidth={2}
                  dot={false}
                  isAnimationActive={false}
                  connectNulls={false}
                />
              </ComposedChart>
            </ResponsiveContainer>
          </div>
          <ul className="mt-2 flex flex-wrap gap-4 text-xs text-gray-600">
            <li className="flex items-center gap-1">
              <span
                aria-hidden="true"
                className="inline-block h-0.5 w-4"
                style={{ background: VALUE_COLOR }}
              />
              {names.value}
            </li>
            <li className="flex items-center gap-1">
              <span
                aria-hidden="true"
                className="inline-block w-4 border-t-2 border-dashed"
                style={{ borderColor: PLAN_COLOR }}
              />
              {names.projected}
            </li>
            <li className="flex items-center gap-1">
              <span
                aria-hidden="true"
                className="inline-block h-2 w-4"
                style={{ background: PLAN_COLOR, opacity: 0.2 }}
              />
              {names.band}
            </li>
          </ul>
          {atCost && (
            <p className="mt-2 text-xs text-gray-500">
              {t("piano.trajectory.atCost")}
            </p>
          )}
          <table className="sr-only">
            <caption>
              {t("piano.trajectory.title", { bucket: data?.bucket ?? "P3" })}
            </caption>
            <thead>
              <tr>
                <th>{t("piano.trajectory.date")}</th>
                <th>{names.value}</th>
                <th>{names.projected}</th>
                <th>{t("piano.trajectory.floor")}</th>
              </tr>
            </thead>
            <tbody>
              {points.map((p) => (
                <tr key={p.date}>
                  <td>{formatDate(p.date)}</td>
                  <td>{money(p.value)}</td>
                  <td>{money(p.projected)}</td>
                  <td>{money(p.floor)}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </>
      )}
    </section>
  );
}
