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

import { ChartTooltip } from "@/components/chart/ChartTooltip";
import { cursorProps, gridProps, xAxisProps, yAxisProps } from "@/components/chart/presets";
import { Alert } from "@/components/ui/alert";
import { EmptyState } from "@/components/ui/empty-state";
import { Skeleton } from "@/components/ui/skeleton";
import { SERIES } from "@/lib/chartTheme";
import { formatDate, formatMoney } from "@/lib/format";

import { type TrajectoryPoint, useTrajectory } from "./usePlan";

const compact = new Intl.NumberFormat("it-IT", {
  style: "currency",
  currency: "EUR",
  notation: "compact",
  maximumFractionDigits: 1,
});

// The chart palette (#219): the bucket keeps its Portafoglio colour (P3 is the third pillar);
// the projection is the second series and also dashed, so it never depends on colour alone.
const VALUE_COLOR = SERIES[2];
const PLAN_COLOR = SERIES[1];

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
      className="rounded-card border border-border bg-card p-5 shadow-card"
    >
      <h2 id={titleId} className="mb-4 text-base font-semibold tracking-tight">
        {t("piano.trajectory.title", { bucket: data?.bucket ?? "P3" })}
      </h2>
      {trajectory.isError && <Alert tone="danger" className="mb-3">{t("piano.trajectory.error")}</Alert>}
      {trajectory.isPending && <Skeleton className="h-64" />}
      {data && data.bucket === null && <EmptyState title={t("piano.trajectory.noRule")} />}
      {points.length > 0 && (
        <>
          <div aria-hidden="true" className="h-64 w-full">
            <ResponsiveContainer width="100%" height="100%">
              <ComposedChart
                data={series}
                margin={{ top: 4, right: 8, bottom: 0, left: 8 }}
              >
                <CartesianGrid {...gridProps} />
                <XAxis {...xAxisProps} dataKey="date" tickFormatter={shortDate} minTickGap={24} />
                <YAxis {...yAxisProps} tickFormatter={(v: number) => compact.format(v)} />
                <Tooltip
                  cursor={cursorProps}
                  content={
                    <ChartTooltip
                      names={names}
                      formatLabel={(label) => formatDate(String(label))}
                      formatValue={(value) =>
                        Array.isArray(value)
                          ? (value as number[]).map((v) => formatMoney(String(v))).join(" – ")
                          : formatMoney(String(value))
                      }
                    />
                  }
                />
                <Area
                  dataKey="band"
                  stroke="none"
                  fill={PLAN_COLOR}
                  fillOpacity={0.14}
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
          <ul className="mt-2 flex flex-wrap gap-4 text-xs text-muted-foreground">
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
            <p className="mt-2 text-xs text-muted-foreground">
              {t("piano.trajectory.atCost")}
            </p>
          )}
          <div className="sr-only">
            <table>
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
          </div>
        </>
      )}
    </section>
  );
}
