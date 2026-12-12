import { type ReactNode, useId } from "react";
import { useTranslation } from "react-i18next";

import { formatDate, formatMoney, formatNumber, formatPercent } from "@/lib/format";
import { Alert } from "@/components/ui/alert";
import { Card } from "@/components/ui/card";
import { StatusPill, type Tone } from "@/components/ui/badge";
import { Skeleton } from "@/components/ui/skeleton";

import { type Bucket, useBuckets } from "./useInstruments";
import { HIDDEN_BUCKET } from "@/lib/useShowP4";

const TONE: Record<NonNullable<Bucket["status"]>, Tone> = {
  ok: "ok",
  below: "breach",
  above: "warning",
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

/** Portafoglio's buckets against their target (design §8, issue #101). The P4 toggle sits in
 * the header (`action`), since it decides what these cards show. */
export function BucketCards({ showP4, action }: { showP4: boolean; action?: ReactNode }) {
  const { t } = useTranslation();
  const titleId = useId();
  const buckets = useBuckets();

  return (
    <section className="mb-6" aria-labelledby={titleId}>
      <div className="mb-3 flex flex-wrap items-center justify-between gap-2">
        <h2 id={titleId} className="text-base font-semibold tracking-tight">
          {t("portafoglio.buckets.title")}
        </h2>
        {action}
      </div>
      {buckets.isError && <Alert tone="danger" className="mb-3">{t("portafoglio.buckets.error")}</Alert>}
      {buckets.isPending && (
        <div className="grid gap-3 sm:grid-cols-2 xl:grid-cols-4">
          {[0, 1, 2, 3].map((i) => (
            <Skeleton key={i} className="h-44" />
          ))}
        </div>
      )}
      {buckets.data && (
        <div className="grid gap-3 sm:grid-cols-2 xl:grid-cols-4">
          {buckets.data.buckets.map((b) => {
            const label = `${b.id} · ${b.name}`;
            const hidden = !showP4 && b.id === HIDDEN_BUCKET;
            return (
              <Card as="article" key={b.id} aria-label={label} className="flex flex-col p-5 text-sm">
                <div className="mb-2 flex items-start justify-between gap-2">
                  <h3 className="font-semibold">{label}</h3>
                  {b.status && (
                    <StatusPill tone={TONE[b.status]}>{t(`portafoglio.buckets.status.${b.status}`)}</StatusPill>
                  )}
                </div>
                {hidden ? (
                  <p className="text-2xl font-bold text-muted-foreground">
                    <span aria-hidden="true">•••</span>
                    <span className="sr-only">{t("portafoglio.positions.hidden")}</span>
                  </p>
                ) : (
                  <>
                    <p className="text-2xl font-bold tracking-tight tabular-nums">{formatMoney(b.value)}</p>
                    <p className="text-xs text-muted-foreground tabular-nums">
                      {t("portafoglio.buckets.split", {
                        cash: formatMoney(b.cash),
                        investments: formatMoney(b.investments),
                      })}
                    </p>
                    <ul className="mt-3 space-y-1 border-t border-border pt-3 text-muted-foreground">
                      {details(b, t).map((line) => (
                        <li key={line}>{line}</li>
                      ))}
                    </ul>
                  </>
                )}
                {Number(b.monthly_contribution) > 0 && (
                  <p className="mt-auto pt-3 text-xs font-medium text-foreground tabular-nums">
                    {t("portafoglio.buckets.contribution", {
                      amount: formatMoney(b.monthly_contribution),
                    })}
                  </p>
                )}
              </Card>
            );
          })}
        </div>
      )}
      {buckets.data && (
        <p className="mt-2 text-xs text-muted-foreground">
          {t("portafoglio.buckets.asOf", { date: formatDate(buckets.data.date) })}
        </p>
      )}
    </section>
  );
}
