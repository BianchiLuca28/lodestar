import { type FormEvent, useId, useState } from "react";
import { useTranslation } from "react-i18next";

import { DateField } from "@/components/DateField";
import { Button } from "@/components/ui/button";
import { Dialog, DialogContent, DialogFooter } from "@/components/ui/dialog";
import { Input, Label } from "@/components/ui/form";
import { formatMoney, parseAmount, todayRome } from "@/lib/format";

import { usePreviewBalanceCheck, useCreateBalanceCheck } from "./useBalances";
import { ApiError } from "./useTransactions";

/** Parses a balance the user typed; unlike an amount, it may be negative (an overdraft). */
function parseBalance(input: string): string | null {
  const text = input.trim();
  const negative = text.startsWith("-") || text.startsWith("−");
  const parsed = parseAmount(negative ? text.slice(1) : text);
  if (parsed === null) return null;
  return negative && Number(parsed) !== 0 ? `-${parsed}` : parsed;
}

export function BalanceCheckDialog({
  account,
  initialDate,
  initialReal = "",
  onClose,
}: {
  account: string;
  initialDate?: string; // ISO; an import's final balance fills these in (#138)
  initialReal?: string;
  onClose: () => void;
}) {
  const { t } = useTranslation();
  const ids = useId();
  const [date, setDate] = useState<string | null>(initialDate ?? todayRome());
  const [real, setReal] = useState(initialReal);
  const [localError, setLocalError] = useState<string | null>(null);
  const preview = usePreviewBalanceCheck();
  const create = useCreateBalanceCheck();

  function input() {
    if (!date) {
      setLocalError(t("error.invalidDate"));
      return null;
    }
    const parsed = parseBalance(real);
    if (parsed === null) {
      setLocalError(t("error.invalidAmount"));
      return null;
    }
    setLocalError(null);
    return { account, date, real_balance: parsed };
  }

  function calculate(event: FormEvent) {
    event.preventDefault();
    const body = input();
    if (body) preview.mutate(body);
  }

  function confirm() {
    const body = input();
    if (body) create.mutate(body, { onSuccess: onClose });
  }

  const apiError = preview.error ?? create.error;
  const error =
    localError ??
    (apiError instanceof ApiError ? t(apiError.key) : apiError ? t("error.domain") : null);
  const gap = preview.data ? Number(preview.data.gap) : null;

  return (
    <Dialog open onOpenChange={(open) => !open && onClose()}>
      <DialogContent title={t("movimenti.balances.dialogTitle", { account })} className="max-w-md">
        <form onSubmit={calculate} className="flex flex-col gap-4">
          <div className="flex flex-col gap-1.5">
            <Label htmlFor={`${ids}-date`}>{t("movimenti.form.date")}</Label>
            <DateField
              id={`${ids}-date`}
              value={date ?? ""}
              onChange={(iso) => {
                setDate(iso);
                preview.reset();
              }}
            />
          </div>
          <div className="flex flex-col gap-1.5">
            <Label htmlFor={`${ids}-real`}>{t("movimenti.balances.real")}</Label>
            <Input
              id={`${ids}-real`}
              inputMode="decimal"
              value={real}
              onChange={(e) => {
                setReal(e.target.value);
                preview.reset();
              }}
            />
          </div>
          {error && <p className="text-sm text-danger">{error}</p>}
          {preview.data && gap !== null && (
            <div className="flex flex-col gap-1 rounded-control bg-muted p-3 text-sm">
              <p>
                {t("movimenti.balances.computed")}:{" "}
                <span className="font-medium tabular-nums">{formatMoney(preview.data.computed)}</span>
              </p>
              {gap === 0 ? (
                <p className="font-medium text-success">{t("movimenti.balances.noGap")}</p>
              ) : (
                <>
                  <p className={gap > 0 ? "font-medium text-success" : "font-medium text-danger"}>
                    {t("movimenti.balances.gap")}: {formatMoney(preview.data.gap)}
                  </p>
                  <p className="text-xs text-muted-foreground">{t("movimenti.balances.adjustmentHint")}</p>
                </>
              )}
            </div>
          )}
          <DialogFooter className="mt-0">
            <Button variant="secondary" onClick={onClose}>
              {t("movimenti.cancel")}
            </Button>
            {preview.data ? (
              <Button disabled={create.isPending} onClick={confirm}>
                {t("movimenti.balances.confirm")}
              </Button>
            ) : (
              <Button type="submit" disabled={preview.isPending}>
                {t("movimenti.balances.calculate")}
              </Button>
            )}
          </DialogFooter>
        </form>
      </DialogContent>
    </Dialog>
  );
}
