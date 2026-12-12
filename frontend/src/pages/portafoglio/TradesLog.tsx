import { useId, useState } from "react";
import { Pencil, Trash2 } from "lucide-react";
import { useTranslation } from "react-i18next";

import { Alert } from "@/components/ui/alert";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Card } from "@/components/ui/card";
import { EmptyState } from "@/components/ui/empty-state";
import { Skeleton } from "@/components/ui/skeleton";
import { Table, TBody, TCell, THead, THeadCell, TRow } from "@/components/ui/table";

import { formatDate, formatMoney, formatPrice, formatQuantity } from "@/lib/format";
import { ConfirmDialog } from "@/components/ui/dialog";
import { ApiError } from "@/pages/movimenti/useTransactions";

import { type Trade, useTradeMutations, useTrades } from "./useTrades";

/** Every trade, newest first; edit or delete one, and its ledger lines follow (#102, #122). */
export function TradesLog({ onEdit }: { onEdit: (trade: Trade) => void }) {
  const { t } = useTranslation();
  const titleId = useId();
  const trades = useTrades();
  const { remove } = useTradeMutations();
  const [deleting, setDeleting] = useState<Trade | null>(null);
  const [deleteError, setDeleteError] = useState<string | null>(null);

  const close = () => {
    setDeleting(null);
    setDeleteError(null);
  };
  const money = (amount: string) => (Number(amount) ? formatMoney(amount) : "—");

  return (
    <section aria-labelledby={titleId}>
      <h2 id={titleId} className="sr-only">
        {t("portafoglio.trades.title")}
      </h2>
      {trades.isError && <Alert tone="danger" className="mb-3">{t("portafoglio.trades.error")}</Alert>}
      {trades.isPending && <Skeleton className="h-40" />}
      {trades.data?.length === 0 && <EmptyState title={t("portafoglio.trades.empty")} />}
      {trades.data && trades.data.length > 0 && (
        <Card className="overflow-x-auto px-2 py-1">
          <Table aria-labelledby={titleId}>
            <THead>
              <TRow>
                <THeadCell>{t("portafoglio.trades.date")}</THeadCell>
                <THeadCell>{t("portafoglio.trades.instrument")}</THeadCell>
                <THeadCell>{t("portafoglio.trades.side")}</THeadCell>
                <THeadCell numeric>{t("portafoglio.positions.quantity")}</THeadCell>
                <THeadCell numeric>{t("portafoglio.trades.price")}</THeadCell>
                <THeadCell numeric>{t("portafoglio.trades.valueColumn")}</THeadCell>
                <THeadCell numeric>{t("portafoglio.trades.accrued")}</THeadCell>
                <THeadCell numeric>{t("portafoglio.trades.fees")}</THeadCell>
                <THeadCell numeric>{t("portafoglio.trades.taxes")}</THeadCell>
                <THeadCell>{t("portafoglio.trades.account")}</THeadCell>
                <THeadCell>
                  <span className="sr-only">{t("portafoglio.actions")}</span>
                </THeadCell>
              </TRow>
            </THead>
            <TBody>
              {trades.data.map((trade) => (
                <TRow key={trade.id}>
                  <TCell className="tabular-nums">{formatDate(trade.date)}</TCell>
                  <TCell className="font-medium">{trade.name}</TCell>
                  <TCell>
                    <Badge tone={trade.side === "buy" ? "info" : "neutral"}>
                      {t(`portafoglio.trades.${trade.side}`)}
                    </Badge>
                  </TCell>
                  <TCell numeric>{formatQuantity(trade.quantity)}</TCell>
                  <TCell numeric>{formatPrice(trade.price, trade.asset_class)}</TCell>
                  <TCell numeric className="font-medium">
                    {formatMoney(trade.value)}
                  </TCell>
                  <TCell numeric className="text-muted-foreground">
                    {money(trade.accrued_interest)}
                  </TCell>
                  <TCell numeric className="text-muted-foreground">
                    {money(trade.fees)}
                  </TCell>
                  <TCell numeric className="text-muted-foreground">
                    {money(trade.taxes)}
                  </TCell>
                  <TCell className="text-muted-foreground">{trade.account}</TCell>
                  <TCell>
                    <div className="flex justify-end gap-0.5 whitespace-nowrap">
                      <Button
                        variant="ghost"
                        size="icon"
                        aria-label={t("portafoglio.trades.editOne", {
                          name: trade.name,
                          date: formatDate(trade.date),
                        })}
                        title={t("portafoglio.edit")}
                        onClick={() => onEdit(trade)}
                      >
                        <Pencil size={15} aria-hidden="true" />
                      </Button>
                      <Button
                        variant="ghost"
                        size="icon"
                        aria-label={t("portafoglio.trades.deleteOne", {
                          name: trade.name,
                          date: formatDate(trade.date),
                        })}
                        title={t("portafoglio.trades.delete")}
                        className="hover:text-danger"
                        onClick={() => setDeleting(trade)}
                      >
                        <Trash2 size={15} aria-hidden="true" />
                      </Button>
                    </div>
                  </TCell>
                </TRow>
              ))}
            </TBody>
          </Table>
        </Card>
      )}
      {deleting && (
        <ConfirmDialog
          open
          onOpenChange={(open) => !open && close()}
          message={t("portafoglio.trades.confirmDelete")}
          confirmLabel={t("portafoglio.trades.delete")}
          error={deleteError}
          busy={remove.isPending}
          onConfirm={() =>
            remove.mutate(deleting.id, {
              onSuccess: close,
              onError: (err) =>
                setDeleteError(
                  t(err instanceof ApiError ? err.key : "portafoglio.form.genericError"),
                ),
            })
          }
        />
      )}
    </section>
  );
}
