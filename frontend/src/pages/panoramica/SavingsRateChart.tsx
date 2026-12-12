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

import { ChartTooltip } from "@/components/chart/ChartTooltip";
import { cursorProps, gridProps, lineProps, xAxisProps, yAxisProps } from "@/components/chart/presets";
import { Alert } from "@/components/ui/alert";
import { Card } from "@/components/ui/card";
import { EmptyState } from "@/components/ui/empty-state";
import { Skeleton } from "@/components/ui/skeleton";
import { SERIES } from "@/lib/chartTheme";
import { formatMonth, formatPercent } from "@/lib/format";

import { useSavingsRate } from "./useOverview";

const LINE_COLOR = SERIES[0];
const BELOW_COLOR = "var(--danger)"; // a status, not a series: below the target
const TARGET_COLOR = "var(--muted-foreground)";

const axisPercent = new Intl.NumberFormat("it-IT", { style: "percent", maximumFractionDigits: 0 });

/** "2026-03" → "mar 26", for the axis. */
function shortMonth(month: string): string {
  const [name = "", year = ""] = formatMonth(month).split(" ");
  return `${name.slice(0, 3)} ${year.slice(2)}`;
}

type Point = { month: string; rate: number | null; below: boolean };

/** A month's dot: danger red and larger when below the target (also said in the hidden table). */
function Dot({ cx, cy, payload }: { cx?: number; cy?: number; payload?: Point }) {
  if (cx === undefined || cy === undefined || !payload || payload.rate === null) return null;
  return (
    <circle
      cx={cx}
      cy={cy}
      r={payload.below ? 5 : 3}
      fill={payload.below ? BELOW_COLOR : LINE_COLOR}
      stroke="var(--card)"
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
    <Card as="section" aria-labelledby={titleId} className="p-5">
      <h2 id={titleId} className="mb-1 text-base font-semibold tracking-tight">
        {t("panoramica.savingsTitle")}
      </h2>
      {data && (
        <p className="mb-4 text-xs text-muted-foreground">
          {data.target !== null && data.target !== undefined
            ? t("panoramica.savingsTarget", { target: formatPercent(data.target) })
            : t("panoramica.savingsNoTarget")}
        </p>
      )}
      {query.isError && <Alert tone="danger" className="mb-3">{t("panoramica.error")}</Alert>}
      {query.isPending && <Skeleton className="h-56" />}
      {data && points.length === 0 && <EmptyState title={t("panoramica.noLedger")} />}
      {data && points.length > 0 && (
        <>
          <div aria-hidden="true" className="h-56 w-full">
            <ResponsiveContainer width="100%" height="100%">
              <LineChart data={points} margin={{ top: 4, right: 8, bottom: 0, left: 8 }}>
                <CartesianGrid {...gridProps} />
                <XAxis dataKey="month" tickFormatter={shortMonth} {...xAxisProps} />
                <YAxis tickFormatter={(v: number) => axisPercent.format(v)} {...yAxisProps} width={48} />
                <Tooltip
                  cursor={cursorProps}
                  content={
                    <ChartTooltip
                      names={{ rate: t("panoramica.savingsRate") }}
                      formatValue={(value) => formatPercent(String(value))}
                    />
                  }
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
                  {...lineProps}
                  dot={<Dot />}
                  activeDot={false}
                  connectNulls={false}
                />
              </LineChart>
            </ResponsiveContainer>
          </div>
          <div className="sr-only">
            <table>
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
          </div>
        </>
      )}
    </Card>
  );
}
