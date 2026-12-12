import { useCallback, useState } from "react";
import { useTranslation } from "react-i18next";
import { useSearchParams } from "react-router";

import { Button } from "@/components/ui/button";
import { formatDate, formatMoney } from "@/lib/format";
import { cn } from "@/lib/utils";

import { BalanceCheckDialog } from "./BalanceCheckDialog";
import { type BalanceCheck, useAccountBalances, useBalanceChecks } from "./useBalances";

/** Computed balance per account, the last check, and a way to check it against reality. */
export function Balances() {
  const { t } = useTranslation();
  const balances = useAccountBalances();
  const checks = useBalanceChecks();
  // An import's final balance (#138) opens the check filled in: ?verifica=…&data=…&saldo=…
  const [search, setSearch] = useSearchParams();
  const fromImport = search.get("verifica");
  const [checking, setChecking] = useState<string | null>(fromImport);
  const prefill =
    checking !== null && checking === fromImport
      ? { date: search.get("data"), real: (search.get("saldo") ?? "").replace(".", ",") }
      : null;
  const close = useCallback(() => {
    setChecking(null);
    setSearch(
      (current) => {
        for (const key of ["verifica", "data", "saldo"]) current.delete(key);
        return current;
      },
      { replace: true },
    );
  }, [setSearch]);

  // Checks come newest first: the first one per account is its latest.
  const latest = new Map<string, BalanceCheck>();
  for (const check of checks.data ?? []) {
    if (!latest.has(check.account)) latest.set(check.account, check);
  }

  if (!balances.data) return null;

  return (
    <section aria-labelledby="saldi-title" className="mb-6">
      <h2 id="saldi-title" className="mb-3 text-base font-semibold tracking-tight">
        {t("movimenti.balances.title")}
      </h2>
      <ul className="grid grid-cols-2 gap-3 md:grid-cols-3 lg:grid-cols-5">
        {balances.data.map(({ account, balance }) => {
          const last = latest.get(account);
          return (
            <li
              key={account}
              aria-label={account}
              className="flex flex-col gap-1 rounded-card border border-border bg-card p-4 shadow-card"
            >
              <span className="truncate text-xs font-medium text-muted-foreground">{account}</span>
              <span
                className={cn(
                  "text-xl font-bold tracking-tight tabular-nums",
                  Number(balance) < 0 ? "text-danger" : "text-foreground",
                )}
              >
                {formatMoney(balance)}
              </span>
              {last && (
                <span className="text-xs text-muted-foreground">
                  {t("movimenti.balances.lastCheck", {
                    date: formatDate(last.date),
                    gap: formatMoney(last.gap),
                  })}
                </span>
              )}
              <Button
                variant="ghost"
                size="sm"
                className="mt-1 -ml-2 self-start text-primary"
                onClick={() => setChecking(account)}
              >
                {t("movimenti.balances.check")}
              </Button>
            </li>
          );
        })}
      </ul>
      {checking && (
        <BalanceCheckDialog
          account={checking}
          initialDate={prefill?.date ?? undefined}
          initialReal={prefill?.real}
          onClose={close}
        />
      )}
    </section>
  );
}
