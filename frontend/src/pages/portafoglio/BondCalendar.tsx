import { useId } from "react";
import { useTranslation } from "react-i18next";

import { formatDate, formatMoney, formatQuantity, fractionToPercent } from "@/lib/format";

import { type BondHolding, type BondMaturity, useBondCalendar } from "./useInstruments";

const cell = "py-1 pr-3";
const number = `${cell} text-right tabular-nums`;

/**
 * Portafoglio's bond calendar (design §8, issue #103): the held bonds' coupons over the next
 * 12 months, gross and net, and their maturities. A forecast, computed by the backend: a coupon
 * received is entered in Movimenti like any other income. A matured bond still held offers to
 * record its redemption; a bond whose coupon kind is missing offers to complete it.
 */
export function BondCalendar({
  onComplete,
  onRedeem,
}: {
  onComplete: (instrumentId: number) => void;
  onRedeem: (maturity: BondMaturity, holding: BondHolding) => void;
}) {
  const { t } = useTranslation();
  const titleId = useId();
  const couponsId = useId();
  const maturitiesId = useId();
  const calendar = useBondCalendar();
  const data = calendar.data;

  return (
    <section aria-labelledby={titleId} className="mb-8">
      <h2 id={titleId} className="mb-2 text-lg font-semibold">
        {t("portafoglio.bonds.title")}
      </h2>
      {calendar.isError && <p className="text-red-700">{t("portafoglio.bonds.error")}</p>}
      {calendar.isPending && <p className="text-gray-500">{t("portafoglio.loading")}</p>}
      {data?.maturities.length === 0 && (
        <p className="text-gray-500">{t("portafoglio.bonds.empty")}</p>
      )}

      {data && data.incomplete.length > 0 && (
        <div className="mb-3 rounded border border-amber-200 bg-amber-50 p-3 text-sm">
          <p className="text-amber-900">{t("portafoglio.bonds.incomplete")}</p>
          <ul className="mt-1 flex flex-wrap gap-2">
            {data.incomplete.map((bond) => (
              <li key={bond.instrument_id}>
                <button
                  type="button"
                  aria-label={t("portafoglio.bonds.completeOne", { name: bond.name })}
                  onClick={() => onComplete(bond.instrument_id)}
                  className="rounded border border-amber-300 bg-white px-2 py-0.5"
                >
                  {bond.name}: {t("portafoglio.bonds.complete")}
                </button>
              </li>
            ))}
          </ul>
        </div>
      )}

      {data && data.maturities.length > 0 && (
        <>
          <h3 id={couponsId} className="mb-1 text-sm font-semibold text-gray-700">
            {t("portafoglio.bonds.coupons")}
          </h3>
          {data.coupons.length === 0 ? (
            <p className="mb-4 text-sm text-gray-500">{t("portafoglio.bonds.noCoupons")}</p>
          ) : (
            <div className="mb-4 overflow-x-auto">
              <table aria-labelledby={couponsId} className="w-full text-sm">
                <thead className="text-left text-gray-500">
                  <tr>
                    <th className={`${cell} font-normal`}>{t("portafoglio.bonds.date")}</th>
                    <th className={`${cell} font-normal`}>{t("portafoglio.form.name")}</th>
                    <th className={`${number} font-normal`}>{t("portafoglio.bonds.nominal")}</th>
                    <th className={`${number} font-normal`}>{t("portafoglio.bonds.rate")}</th>
                    <th className={`${number} font-normal`}>{t("portafoglio.bonds.gross")}</th>
                    <th className={`${number} font-normal`}>{t("portafoglio.bonds.net")}</th>
                  </tr>
                </thead>
                <tbody>
                  {data.coupons.map((c) => (
                    <tr key={`${c.date}-${String(c.instrument_id)}`} className="border-t border-gray-100">
                      <td className={`${cell} tabular-nums`}>{formatDate(c.date)}</td>
                      <td className={cell}>{c.name}</td>
                      <td className={number}>{formatQuantity(c.nominal)}</td>
                      <td className={number}>{fractionToPercent(c.rate)}%</td>
                      <td className={number}>{formatMoney(c.gross)}</td>
                      <td className={number}>{formatMoney(c.net)}</td>
                    </tr>
                  ))}
                  <tr className="border-t border-gray-300 font-semibold">
                    <td className={cell} colSpan={4}>
                      {t("portafoglio.bonds.total")}
                    </td>
                    <td className={number}>{formatMoney(data.gross_total)}</td>
                    <td className={number}>{formatMoney(data.net_total)}</td>
                  </tr>
                </tbody>
              </table>
              <p className="mt-1 text-xs text-gray-500">{t("portafoglio.bonds.netHint")}</p>
            </div>
          )}

          <h3 id={maturitiesId} className="mb-1 text-sm font-semibold text-gray-700">
            {t("portafoglio.bonds.maturities")}
          </h3>
          <div className="overflow-x-auto">
            <table aria-labelledby={maturitiesId} className="w-full text-sm">
              <thead className="text-left text-gray-500">
                <tr>
                  <th className={`${cell} font-normal`}>{t("portafoglio.form.name")}</th>
                  <th className={`${cell} font-normal`}>{t("portafoglio.form.maturity")}</th>
                  <th className={`${cell} font-normal`}>{t("portafoglio.bonds.when")}</th>
                  <th className={`${number} font-normal`}>{t("portafoglio.bonds.nominal")}</th>
                </tr>
              </thead>
              <tbody>
                {data.maturities.map((m) => (
                  <tr key={m.instrument_id} className="border-t border-gray-100 align-top">
                    <td className={cell}>{m.name}</td>
                    <td className={`${cell} tabular-nums`}>{formatDate(m.date)}</td>
                    <td className={cell}>
                      {m.matured ? (
                        <span className="flex flex-col items-start gap-1">
                          <span className="rounded bg-amber-100 px-1 text-amber-800">
                            {t("portafoglio.bonds.matured")}
                          </span>
                          {m.holdings.map((h) => (
                            <button
                              key={h.account}
                              type="button"
                              aria-label={t("portafoglio.bonds.redeemOne", {
                                name: m.name,
                                account: h.account,
                              })}
                              onClick={() => onRedeem(m, h)}
                              className="rounded border border-gray-300 px-2 py-0.5 text-xs"
                            >
                              {t("portafoglio.bonds.redeem")}
                              {m.holdings.length > 1 && ` (${h.account})`}
                            </button>
                          ))}
                        </span>
                      ) : (
                        t("portafoglio.bonds.daysLeft", { count: m.days_left })
                      )}
                    </td>
                    <td className={number}>
                      {formatQuantity(
                        String(m.holdings.reduce((sum, h) => sum + Number(h.nominal), 0)),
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
