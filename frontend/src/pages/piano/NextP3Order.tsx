import { useId } from "react";
import { useTranslation } from "react-i18next";

import { StatusPill, type Tone } from "@/components/ui/badge";

import { Alert } from "@/components/ui/alert";

import { Skeleton } from "@/components/ui/skeleton";

import { formatDate, formatMoney, formatNumber } from "@/lib/format";

import { type P3OrderOut, useP3Order } from "./usePlan";

const TONE: Record<P3OrderOut["status"], Tone> = {
  ok: "ok",
  warning: "warning",
  breach: "breach",
  not_evaluated: "neutral",
};

/** Piano's "Prossimo ordine P3": the plan's pick, computed in code (ADR 0016, #166). */
export function NextP3Order() {
  const { t } = useTranslation();
  const titleId = useId();
  const order = useP3Order();
  const o = order.data;

  return (
    <section className="mb-8" aria-labelledby={titleId}>
      <h2 id={titleId} className="mb-3 text-base font-semibold tracking-tight">
        {t("piano.order.title")}
      </h2>
      {order.isError && <Alert tone="danger" className="mb-3">{t("piano.order.error")}</Alert>}
      {order.isPending && <Skeleton className="h-24" />}
      {o && (
        <article
          aria-label={t("piano.order.title")}
          className="rounded-card border border-border bg-card p-5 text-sm shadow-card"
        >
          <div className="mb-2 flex items-start justify-between gap-2">
            <p className="font-semibold">
              {o.due ? t("piano.order.due", { date: formatDate(o.due) }) : ""}
            </p>
            <StatusPill tone={TONE[o.status]}>{t(`piano.rules.status.${o.status}`)}</StatusPill>
          </div>
          <ul className="space-y-0.5 text-muted-foreground tabular-nums">
            <li>{t("piano.order.cash", { amount: formatMoney(o.cash) })}</li>
            <li>
              {t(`piano.order.reason.${o.reason}`, {
                country: o.bond
                  ? t(`piano.order.country.${o.bond.country}`, o.bond.country)
                  : "",
                instrument: o.switch_to ?? "",
              })}
            </li>
            {o.bond && (
              <>
                <li className="font-medium">
                  {t("piano.order.bond", {
                    name: o.bond.name,
                    isin: o.bond.isin,
                    maturity: formatDate(o.bond.maturity),
                  })}
                </li>
                <li>
                  {t("piano.order.amount", {
                    nominal: formatMoney(o.nominal),
                    cost: formatMoney(o.cost),
                  })}{" "}
                  {o.price_known
                    ? t("piano.order.price", { price: formatNumber(o.price) })
                    : t("piano.order.atPar")}
                </li>
                {o.bond.lot && (
                  <li>
                    {t("piano.order.lot", { lot: formatMoney(o.bond.lot) })}
                  </li>
                )}
              </>
            )}
            <li>
              {t("piano.order.remainder", { amount: formatMoney(o.remainder) })}
            </li>
          </ul>
          {o.reason !== "none" && (
            <p className="mt-2 border-t border-border pt-1 text-xs text-muted-foreground">
              {o.bond
                ? t("piano.order.reminder")
                : t("piano.order.reminderSwitch")}
            </p>
          )}
        </article>
      )}
    </section>
  );
}
