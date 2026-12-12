import { useId } from "react";
import { useTranslation } from "react-i18next";

import { formatDate, formatMoney } from "@/lib/format";
import { Alert } from "@/components/ui/alert";
import { Card } from "@/components/ui/card";
import { Skeleton } from "@/components/ui/skeleton";
import { cn } from "@/lib/utils";

import { useBalances } from "./useOverview";

/** Every account's balance at the chosen month's end (issue #96). */
export function AccountBalances({ month }: { month: string }) {
  const { t } = useTranslation();
  const titleId = useId();
  const balances = useBalances(month);
  const data = balances.data;

  return (
    <Card as="section" aria-labelledby={titleId} className="p-5">
      <h2 id={titleId} className="mb-4 text-base font-semibold tracking-tight">
        {data ? t("panoramica.balancesAt", { date: formatDate(data.date) }) : t("panoramica.balances")}
      </h2>
      {balances.isError && <Alert tone="danger" className="mb-3">{t("panoramica.error")}</Alert>}
      {balances.isPending && <Skeleton className="h-36" />}
      {data && (
        <dl className="flex flex-col gap-1.5 text-sm">
          {data.accounts.map((a) => (
            <div key={a.account} className="flex justify-between gap-3">
              <dt className="text-muted-foreground">{a.account}</dt>
              <dd className={cn("tabular-nums", Number(a.balance) < 0 && "font-medium text-danger")}>
                {formatMoney(a.balance)}
              </dd>
            </div>
          ))}
          <div className="mt-2 flex justify-between gap-3 border-t border-border pt-2 font-semibold">
            <dt>{t("panoramica.total")}</dt>
            <dd className="tabular-nums">{formatMoney(data.total)}</dd>
          </div>
        </dl>
      )}
    </Card>
  );
}
