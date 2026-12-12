import { useId, useState } from "react";
import { useTranslation } from "react-i18next";

import { formatDate, formatMoney, formatPrice, formatQuantity } from "@/lib/format";
import { ConfirmDialog } from "@/components/ui/dialog";
import { ApiError } from "@/pages/movimenti/useTransactions";

import { type Trade, useTradeMutations, useTrades } from "./useTrades";

const cell = "py-1 pr-3";
const number = `${cell} text-right tabular-nums`;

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
    <section className="mb-8">
      <h2 id={titleId} className="mb-2 text-lg font-semibold">
        {t("portafoglio.trades.title")}
      </h2>
      {trades.isError && <p className="text-red-700">{t("portafoglio.trades.error")}</p>}
      {trades.isPending && <p className="text-gray-500">{t("portafoglio.loading")}</p>}
      {trades.data?.length === 0 && <p className="text-gray-500">{t("portafoglio.trades.empty")}</p>}
      {trades.data && trades.data.length > 0 && (
        <div className="overflow-x-auto">
          <table aria-labelledby={titleId} className="w-full text-sm">
            <thead className="text-left text-gray-500">
              <tr>
                <th className={`${cell} font-normal`}>{t("portafoglio.trades.date")}</th>
                <th className={`${cell} font-normal`}>{t("portafoglio.trades.instrument")}</th>
                <th className={`${cell} font-normal`}>{t("portafoglio.trades.side")}</th>
                <th className={`${number} font-normal`}>{t("portafoglio.positions.quantity")}</th>
                <th className={`${number} font-normal`}>{t("portafoglio.trades.price")}</th>
                <th className={`${number} font-normal`}>{t("portafoglio.trades.valueColumn")}</th>
                <th className={`${number} font-normal`}>{t("portafoglio.trades.accrued")}</th>
                <th className={`${number} font-normal`}>{t("portafoglio.trades.fees")}</th>
                <th className={`${number} font-normal`}>{t("portafoglio.trades.taxes")}</th>
                <th className={`${cell} font-normal`}>{t("portafoglio.trades.account")}</th>
                <th className="py-1 font-normal">
                  <span className="sr-only">{t("portafoglio.actions")}</span>
                </th>
              </tr>
            </thead>
            <tbody>
              {trades.data.map((trade) => (
                <tr key={trade.id} className="border-t border-gray-100">
                  <td className={`${cell} tabular-nums`}>{formatDate(trade.date)}</td>
                  <td className={cell}>{trade.name}</td>
                  <td className={cell}>{t(`portafoglio.trades.${trade.side}`)}</td>
                  <td className={number}>{formatQuantity(trade.quantity)}</td>
                  <td className={number}>{formatPrice(trade.price, trade.asset_class)}</td>
                  <td className={number}>{formatMoney(trade.value)}</td>
                  <td className={number}>{money(trade.accrued_interest)}</td>
                  <td className={number}>{money(trade.fees)}</td>
                  <td className={number}>{money(trade.taxes)}</td>
                  <td className={cell}>{trade.account}</td>
                  <td className="space-x-3 py-1 text-right whitespace-nowrap">
                    <button
                      type="button"
                      aria-label={t("portafoglio.trades.editOne", {
                        name: trade.name,
                        date: formatDate(trade.date),
                      })}
                      onClick={() => onEdit(trade)}
                      className="text-blue-700 hover:underline"
                    >
                      {t("portafoglio.edit")}
                    </button>
                    <button
                      type="button"
                      aria-label={t("portafoglio.trades.deleteOne", {
                        name: trade.name,
                        date: formatDate(trade.date),
                      })}
                      onClick={() => setDeleting(trade)}
                      className="text-red-700 hover:underline"
                    >
                      {t("portafoglio.trades.delete")}
                    </button>
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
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
