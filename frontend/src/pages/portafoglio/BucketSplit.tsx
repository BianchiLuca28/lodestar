import { useId } from "react";
import { useTranslation } from "react-i18next";
import { Cell, Pie, PieChart, ResponsiveContainer, Tooltip } from "recharts";

import { formatMoney, formatPercent } from "@/lib/format";

import { useBuckets } from "./useInstruments";

/** One colour per slice, in pillar order (P1 → P4). */
const COLORS = ["#2563eb", "#0891b2", "#059669", "#d97706", "#7c3aed", "#db2777"];

/**
 * How the money is split across the pillars (design §8 Portafoglio, issue #120). The shares
 * come from the backend; a pillar worth zero or less has none and gets no slice. With P4's
 * value hidden the chart is replaced by a note, since P4's share would reveal it.
 */
export function BucketSplit({ showP4 }: { showP4: boolean }) {
  const { t } = useTranslation();
  const titleId = useId();
  const buckets = useBuckets();
  const slices = (buckets.data?.buckets ?? [])
    .map((b, index) => ({ ...b, label: `${b.id} · ${b.name}`, color: COLORS[index % COLORS.length] }))
    .filter((b) => b.share !== null && b.share !== undefined);

  return (
    <section aria-labelledby={titleId} className="mb-8 rounded border border-gray-200 p-4">
      <h2 id={titleId} className="mb-3 text-lg font-semibold">
        {t("portafoglio.split.title")}
      </h2>
      {buckets.isError && <p className="text-red-700">{t("portafoglio.buckets.error")}</p>}
      {buckets.isPending && <p className="text-gray-500">{t("portafoglio.loading")}</p>}
      {buckets.data && !showP4 && (
        <p className="text-sm text-gray-500">{t("portafoglio.split.hidden")}</p>
      )}
      {buckets.data && showP4 && slices.length === 0 && (
        <p className="text-sm text-gray-500">{t("portafoglio.split.empty")}</p>
      )}
      {buckets.data && showP4 && slices.length > 0 && (
        <div className="flex flex-col items-center gap-4 sm:flex-row">
          <div aria-hidden="true" className="h-48 w-48 shrink-0">
            <ResponsiveContainer width="100%" height="100%">
              <PieChart>
                <Pie
                  data={slices.map((s) => ({ name: s.label, value: Number(s.value) }))}
                  dataKey="value"
                  nameKey="name"
                  innerRadius="45%"
                  outerRadius="95%"
                  isAnimationActive={false}
                >
                  {slices.map((s) => (
                    <Cell key={s.id} fill={s.color} />
                  ))}
                </Pie>
                <Tooltip formatter={(value) => formatMoney(String(value))} />
              </PieChart>
            </ResponsiveContainer>
          </div>
          <ul className="space-y-1 text-sm">
            {slices.map((s) => (
              <li key={s.id} className="flex items-center gap-2">
                <span
                  aria-hidden="true"
                  className="inline-block h-3 w-3 rounded-sm"
                  style={{ background: s.color }}
                />
                <span>{s.label}</span>{" "}
                <span className="font-semibold tabular-nums">{formatPercent(s.share ?? "0")}</span>
              </li>
            ))}
          </ul>
          <table className="sr-only">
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
      )}
    </section>
  );
}
