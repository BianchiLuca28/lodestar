import { useId } from "react";
import { useTranslation } from "react-i18next";
import { Cell, Pie, PieChart, ResponsiveContainer, Tooltip } from "recharts";

import { ChartTooltip } from "@/components/chart/ChartTooltip";
import { Alert } from "@/components/ui/alert";
import { Card } from "@/components/ui/card";
import { EmptyState } from "@/components/ui/empty-state";
import { Skeleton } from "@/components/ui/skeleton";
import { colorsFor } from "@/lib/chartTheme";
import { formatMoney, formatPercent } from "@/lib/format";

import { useBuckets } from "./useInstruments";


/**
 * How the money is split across the pillars (design §8 Portafoglio, issue #120). The shares
 * come from the backend; a pillar worth zero or less has none and gets no slice. With P4's
 * value hidden the chart is replaced by a note, since P4's share would reveal it.
 */
export function BucketSplit({ showP4 }: { showP4: boolean }) {
  const { t } = useTranslation();
  const titleId = useId();
  const buckets = useBuckets();
  // A pillar's colour follows its place in the full list, so a pillar without a slice
  // never repaints the others (#219).
  const all = buckets.data?.buckets ?? [];
  const colors = colorsFor(all.map((b) => b.id));
  const slices = all
    .map((b) => ({ ...b, label: `${b.id} · ${b.name}`, color: colors[b.id] ?? "" }))
    .filter((b) => b.share !== null && b.share !== undefined);

  return (
    <Card as="section" aria-labelledby={titleId} className="p-5">
      <h2 id={titleId} className="mb-4 text-base font-semibold tracking-tight">
        {t("portafoglio.split.title")}
      </h2>
      {buckets.isError && <Alert tone="danger" className="mb-3">{t("portafoglio.buckets.error")}</Alert>}
      {buckets.isPending && <Skeleton className="h-48" />}
      {buckets.data && !showP4 && <EmptyState title={t("portafoglio.split.hidden")} />}
      {buckets.data && showP4 && slices.length === 0 && <EmptyState title={t("portafoglio.split.empty")} />}
      {buckets.data && showP4 && slices.length > 0 && (
        <div className="flex flex-col items-center gap-6 sm:flex-row">
          <div aria-hidden="true" className="h-48 w-48 shrink-0">
            <ResponsiveContainer width="100%" height="100%">
              <PieChart>
                <Pie
                  data={slices.map((s) => ({ name: s.label, value: Number(s.value) }))}
                  dataKey="value"
                  nameKey="name"
                  innerRadius="58%"
                  outerRadius="95%"
                  paddingAngle={1}
                  stroke="var(--card)"
                  strokeWidth={2}
                  isAnimationActive={false}
                >
                  {slices.map((s) => (
                    <Cell key={s.id} fill={s.color} />
                  ))}
                </Pie>
                <Tooltip content={<ChartTooltip />} />
              </PieChart>
            </ResponsiveContainer>
          </div>
          <ul className="w-full space-y-2 text-sm">
            {slices.map((s) => (
              <li key={s.id} className="flex items-center gap-2">
                <span
                  aria-hidden="true"
                  className="inline-block size-2.5 shrink-0 rounded-full"
                  style={{ background: s.color }}
                />
                <span className="flex-1 text-muted-foreground">{s.label}</span>{" "}
                <span className="font-semibold tabular-nums">{formatPercent(s.share ?? "0")}</span>
              </li>
            ))}
          </ul>
          <div className="sr-only">
            <table>
              <thead>
                <tr>
                  <th>{t("portafoglio.split.bucket")}</th>
                  <th>{t("portafoglio.split.value")}</th>
                  <th>{t("portafoglio.split.share")}</th>
                </tr>
              </thead>
              <tbody>
                {slices.map((s) => (
                  <tr key={s.id}>
                    <td>{s.label}</td>
                    <td>{formatMoney(s.value)}</td>
                    <td>{formatPercent(s.share ?? "0")}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </div>
      )}
    </Card>
  );
}
