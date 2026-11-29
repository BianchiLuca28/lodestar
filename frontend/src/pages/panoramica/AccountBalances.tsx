import { useId } from "react";
import { useTranslation } from "react-i18next";

import { formatDate, formatMoney } from "@/lib/format";
import { cn } from "@/lib/utils";

import { useBalances } from "./useOverview";

/** Every account's balance at the chosen month's end (issue #96). */
export function AccountBalances({ month }: { month: string }) {
  const { t } = useTranslation();
  const titleId = useId();
  const balances = useBalances(month);
  const data = balances.data;

  return (
    <section aria-labelledby={titleId} className="rounded border border-gray-200 p-4">
      <h2 id={titleId} className="mb-3 text-lg font-semibold">
        {data ? t("panoramica.balancesAt", { date: formatDate(data.date) }) : t("panoramica.balances")}
      </h2>
      {balances.isError && <p className="text-red-700">{t("panoramica.error")}</p>}
      {balances.isPending && <p className="text-gray-500">{t("panoramica.loading")}</p>}
      {data && (
        <dl className="flex flex-col gap-1 text-sm">
          {data.accounts.map((a) => (
            <div key={a.account} className="flex justify-between gap-3">
              <dt>{a.account}</dt>
              <dd className={cn("tabular-nums", Number(a.balance) < 0 && "text-red-700")}>
                {formatMoney(a.balance)}
              </dd>
            </div>
          ))}
          <div className="mt-1 flex justify-between gap-3 border-t border-gray-200 pt-1 font-semibold">
            <dt>{t("panoramica.total")}</dt>
            <dd className="tabular-nums">{formatMoney(data.total)}</dd>
          </div>
        </dl>
      )}
    </section>
  );
}
