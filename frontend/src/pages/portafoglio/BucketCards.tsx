import { useId } from "react";
import { useTranslation } from "react-i18next";

import { formatDate, formatMoney, formatNumber, formatPercent } from "@/lib/format";
import { cn } from "@/lib/utils";

import { type Bucket, useBuckets } from "./useInstruments";
import { HIDDEN_BUCKET } from "@/lib/useShowP4";

const BADGE: Record<NonNullable<Bucket["status"]>, string> = {
  ok: "bg-green-100 text-green-800",
  below: "bg-red-100 text-red-800",
  above: "bg-amber-100 text-amber-800",
};

/** The numbers behind the status, one line each. */
function details(b: Bucket, t: (key: string, values?: Record<string, string>) => string) {
  const target = b.target;
  if (target === null) return [t("portafoglio.buckets.noTarget")];
  if (target.kind === "range" && target.min != null && target.max != null) {
    const range = t("portafoglio.buckets.range", {
      min: formatMoney(target.min),
      max: formatMoney(target.max),
    });
    return target.aim != null
      ? [range, t("portafoglio.buckets.aim", { amount: formatMoney(target.aim) })]
      : [range];
  }
  if (target.kind === "months_of_spending") {
    if (b.monthly_spending === null || b.months_covered === null || b.needed === null) {
      return [t("portafoglio.buckets.noSpending")];
    }
    return [
      t("portafoglio.buckets.monthsCovered", {
        covered: formatNumber(b.months_covered),
        months: String(target.months),
      }),
      t("portafoglio.buckets.averageSpending", { amount: formatMoney(b.monthly_spending) }),
      t("portafoglio.buckets.needed", { amount: formatMoney(b.needed) }),
    ];
  }
  if (target.kind === "goal" && target.amount != null) {
    const lines = [
      t("portafoglio.buckets.goal", {
        amount: formatMoney(target.amount),
        progress: b.progress === null ? "—" : formatPercent(b.progress),
      }),
    ];
    if (b.projected !== null) {
      lines.push(
        t("portafoglio.buckets.projected", {
          amount: formatMoney(b.projected),
          margin: formatMoney(b.warning_below ?? "0"),
        }),
      );
    }
    if (b.next_point !== null) {
      lines.push(
        t("portafoglio.buckets.nextPoint", {
          amount: formatMoney(b.next_point.value),
          date: formatDate(b.next_point.date),
        }),
      );
    }
    return lines;
  }
  return [];
}

/** Portafoglio's buckets against their target (design §8, issue #101). */
export function BucketCards({ showP4 }: { showP4: boolean }) {
  const { t } = useTranslation();
  const titleId = useId();
  const buckets = useBuckets();

  return (
    <section className="mb-8" aria-labelledby={titleId}>
      <h2 id={titleId} className="mb-2 text-lg font-semibold">
        {t("portafoglio.buckets.title")}
      </h2>
      {buckets.isError && <p className="text-red-700">{t("portafoglio.buckets.error")}</p>}
      {buckets.isPending && <p className="text-gray-500">{t("portafoglio.loading")}</p>}
      {buckets.data && (
        <div className="grid gap-3 sm:grid-cols-2 lg:grid-cols-4">
          {buckets.data.buckets.map((b) => {
            const label = `${b.id} · ${b.name}`;
            const hidden = !showP4 && b.id === HIDDEN_BUCKET;
            return (
              <article
                key={b.id}
                aria-label={label}
                className="rounded border border-gray-200 p-3 text-sm"
              >
                <div className="mb-1 flex items-start justify-between gap-2">
                  <h3 className="font-semibold">{label}</h3>
                  {b.status && (
                    <span className={cn("rounded px-1.5 text-xs", BADGE[b.status])}>
                      {t(`portafoglio.buckets.status.${b.status}`)}
                    </span>
                  )}
                </div>
                {hidden ? (
                  <p className="text-gray-400">
                    <span aria-hidden="true">•••</span>
                    <span className="sr-only">{t("portafoglio.positions.hidden")}</span>
                  </p>
                ) : (
                  <>
                    <p className="text-xl font-semibold tabular-nums">{formatMoney(b.value)}</p>
                    <p className="text-xs text-gray-500 tabular-nums">
                      {t("portafoglio.buckets.split", {
                        cash: formatMoney(b.cash),
                        investments: formatMoney(b.investments),
                      })}
                    </p>
                    <ul className="mt-2 space-y-0.5 text-gray-600">
                      {details(b, t).map((line) => (
                        <li key={line}>{line}</li>
                      ))}
                    </ul>
                  </>
                )}
                {Number(b.monthly_contribution) > 0 && (
                  <p className="mt-2 border-t border-gray-100 pt-1 text-xs text-gray-600 tabular-nums">
                    {t("portafoglio.buckets.contribution", {
                      amount: formatMoney(b.monthly_contribution),
                    })}
                  </p>
                )}
              </article>
            );
          })}
        </div>
      )}
      {buckets.data && (
        <p className="mt-1 text-xs text-gray-500">
          {t("portafoglio.buckets.asOf", { date: formatDate(buckets.data.date) })}
        </p>
      )}
    </section>
  );
}
