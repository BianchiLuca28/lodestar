import { useId } from "react";
import { useTranslation } from "react-i18next";

import { formatDate, formatMoney, formatNumber } from "@/lib/format";
import { cn } from "@/lib/utils";

import { type P3OrderOut, useP3Order } from "./usePlan";

const BADGE: Record<P3OrderOut["status"], string> = {
  ok: "bg-green-100 text-green-800",
  warning: "bg-amber-100 text-amber-800",
  breach: "bg-red-100 text-red-800",
  not_evaluated: "bg-gray-100 text-gray-600",
};

/** Piano's "Prossimo ordine P3": the plan's pick, computed in code (ADR 0016, #166). */
export function NextP3Order() {
  const { t } = useTranslation();
  const titleId = useId();
  const order = useP3Order();
  const o = order.data;

  return (
    <section className="mb-8" aria-labelledby={titleId}>
      <h2 id={titleId} className="mb-2 text-lg font-semibold">
        {t("piano.order.title")}
      </h2>
      {order.isError && (
        <p className="text-red-700">{t("piano.order.error")}</p>
      )}
      {order.isPending && <p className="text-gray-500">{t("piano.loading")}</p>}
      {o && (
        <article
          aria-label={t("piano.order.title")}
          className="max-w-xl rounded border border-gray-200 p-3 text-sm"
        >
          <div className="mb-1 flex items-start justify-between gap-2">
            <p className="font-semibold">
              {o.due ? t("piano.order.due", { date: formatDate(o.due) }) : ""}
            </p>
            <span className={cn("rounded px-1.5 text-xs", BADGE[o.status])}>
              {t(`piano.rules.status.${o.status}`)}
            </span>
          </div>
          <ul className="space-y-0.5 text-gray-700 tabular-nums">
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
            <p className="mt-2 border-t border-gray-100 pt-1 text-xs text-gray-600">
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
