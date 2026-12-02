import { useId } from "react";
import { useTranslation } from "react-i18next";

import {
  formatDate,
  formatMoney,
  formatPnl,
  formatPnlPercent,
  formatPrice,
  formatQuantity,
} from "@/lib/format";
import { cn } from "@/lib/utils";
import { type AppConfig, useConfig } from "@/pages/movimenti/useTransactions";

import { usePositions } from "./useInstruments";
import { HIDDEN_BUCKET } from "@/lib/useShowP4";

function bucketLabel(config: AppConfig | undefined, id: string): string {
  const bucket = config?.buckets.find((b) => b.id === id);
  return bucket ? `${bucket.id} · ${bucket.name}` : id;
}

const cell = "py-1 pr-3";
const number = `${cell} text-right tabular-nums`;

function pnlClass(amount: string | null): string | undefined {
  if (amount === null || Number(amount) === 0) return undefined;
  return Number(amount) > 0 ? "text-green-700" : "text-red-700";
}

/** Portafoglio's positions (design §8, issue #100): what is held, its value and P/L. */
export function Positions({ showP4 }: { showP4: boolean }) {
  const { t } = useTranslation();
  const titleId = useId();
  const totalsId = useId();
  const config = useConfig();
  const positions = usePositions();
  const masked = (bucket: string | null) =>
    !showP4 && (bucket === null || bucket === HIDDEN_BUCKET);
  const hidden = (
    <span className="text-gray-400">
      <span aria-hidden="true">•••</span>
      <span className="sr-only">{t("portafoglio.positions.hidden")}</span>
    </span>
  );

  const data = positions.data;
  return (
    <section className="mb-8">
      <h2 id={titleId} className="mb-2 text-lg font-semibold">
        {t("portafoglio.positions.title")}
      </h2>
      {positions.isError && <p className="text-red-700">{t("portafoglio.positions.error")}</p>}
      {positions.isPending && <p className="text-gray-500">{t("portafoglio.loading")}</p>}
      {data?.positions.length === 0 && (
        <p className="text-gray-500">{t("portafoglio.positions.empty")}</p>
      )}
      {data && data.positions.length > 0 && (
        <>
          <div className="overflow-x-auto">
            <table aria-labelledby={titleId} className="w-full text-sm">
              <thead className="text-left text-gray-500">
                <tr>
                  <th className={`${cell} font-normal`}>{t("portafoglio.form.name")}</th>
                  <th className={`${cell} font-normal`}>{t("portafoglio.form.bucket")}</th>
                  <th className={`${number} font-normal`}>
                    {t("portafoglio.positions.quantity")}
                  </th>
                  <th className={`${number} font-normal`}>
                    {t("portafoglio.positions.averagePrice")}
                  </th>
                  <th className={`${number} font-normal`}>{t("portafoglio.lastPrice")}</th>
                  <th className={`${number} font-normal`}>{t("portafoglio.positions.value")}</th>
                  <th className={`${number} font-normal`}>{t("portafoglio.positions.pnl")}</th>
                </tr>
              </thead>
              <tbody>
                {data.positions.map((p) => (
                  <tr key={p.instrument_id} className="border-t border-gray-100">
                    <td className={cell}>{p.name}</td>
                    <td className={cell}>{bucketLabel(config.data, p.bucket)}</td>
                    <td className={number}>{formatQuantity(p.quantity)}</td>
                    <td className={number}>{formatPrice(p.average_price, p.asset_class)}</td>
                    <td className={number}>
                      {p.last_price ? (
                        <span className="flex flex-col items-end">
                          <span>{formatPrice(p.last_price.price, p.asset_class)}</span>
                          <span className="text-xs text-gray-500">
                            {formatDate(p.last_price.date)}
                            {p.last_price.stale && (
                              <span className="ml-1 rounded bg-amber-100 px-1 text-amber-800">
                                {t("portafoglio.stale")}
                              </span>
                            )}
                          </span>
                        </span>
                      ) : (
                        <span className="rounded bg-gray-100 px-1 text-xs text-gray-600">
                          {t("portafoglio.positions.atCost")}
                        </span>
                      )}
                    </td>
                    <td className={number}>{masked(p.bucket) ? hidden : formatMoney(p.value)}</td>
                    <td className={cn(number, pnlClass(p.pnl))}>
                      {masked(p.bucket) ? (
                        hidden
                      ) : p.pnl !== null && p.pnl_pct !== null ? (
                        <span className="flex flex-col items-end">
                          <span>{formatPnl(p.pnl)}</span>
                          <span className="text-xs">{formatPnlPercent(p.pnl_pct)}</span>
                        </span>
                      ) : (
                        "—"
                      )}
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
          <p className="mt-1 text-xs text-gray-500">{t("portafoglio.positions.costNote")}</p>

          <h3 id={totalsId} className="mt-4 mb-1 font-semibold">
            {t("portafoglio.positions.totals")}
          </h3>
          <div className="overflow-x-auto">
            <table aria-labelledby={totalsId} className="w-full text-sm">
              <thead className="text-left text-gray-500">
                <tr>
                  <th className={`${cell} font-normal`}>{t("portafoglio.form.bucket")}</th>
                  <th className={`${number} font-normal`}>{t("portafoglio.positions.cost")}</th>
                  <th className={`${number} font-normal`}>{t("portafoglio.positions.value")}</th>
                  <th className={`${number} font-normal`}>{t("portafoglio.positions.pnl")}</th>
                </tr>
              </thead>
              <tbody>
                {[
                  ...data.buckets.map((b) => ({ ...b, label: bucketLabel(config.data, b.bucket) })),
                  { ...data.total, bucket: null, label: t("portafoglio.positions.total") },
                ].map((row) => (
                  <tr
                    key={row.bucket ?? "total"}
                    className={cn(
                      "border-t border-gray-100",
                      row.bucket === null && "border-gray-300 font-semibold",
                    )}
                  >
                    <td className={cell}>{row.label}</td>
                    <td className={number}>{formatMoney(row.cost)}</td>
                    <td className={number}>
                      {masked(row.bucket) ? hidden : formatMoney(row.value)}
                    </td>
                    <td className={cn(number, pnlClass(row.pnl))}>
                      {masked(row.bucket) ? (
                        hidden
                      ) : (
                        <>
                          {formatPnl(row.pnl)}
                          {row.pnl_pct !== null && (
                            <span className="ml-2 text-xs">{formatPnlPercent(row.pnl_pct)}</span>
                          )}
                        </>
                      )}
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </>
      )}
    </section>
  );
}
