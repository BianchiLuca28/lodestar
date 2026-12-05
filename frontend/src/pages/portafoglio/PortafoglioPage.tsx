import { useId, useState } from "react";
import { useTranslation } from "react-i18next";

import { formatDate, formatPrice, fractionToPercent } from "@/lib/format";
import { type AppConfig, useConfig } from "@/pages/movimenti/useTransactions";

import { BondCalendar } from "./BondCalendar";
import { BucketCards } from "./BucketCards";
import { BucketSplit } from "./BucketSplit";
import { InstrumentForm } from "./InstrumentForm";
import { Positions } from "./Positions";
import { PriceForm } from "./PriceForm";
import { TradeForm, type TradePrefill } from "./TradeForm";
import { TradesLog } from "./TradesLog";
import {
  type Instrument,
  type InstrumentPatch,
  useInstrumentMutations,
  useInstruments,
} from "./useInstruments";
import { useShowP4 } from "@/lib/useShowP4";
import { type Trade, useTradeMutations } from "./useTrades";

type Editing =
  | { mode: "trade"; prefill?: TradePrefill }
  | { mode: "editTrade"; trade: Trade }
  | { mode: "add" }
  | { mode: "edit"; instrument: Instrument }
  | { mode: "price"; instrument: Instrument }
  | null;

function bucketLabel(config: AppConfig | undefined, id: string): string {
  const bucket = config?.buckets.find((b) => b.id === id);
  return bucket ? `${bucket.id} · ${bucket.name}` : id;
}

/** Portafoglio (design §8): buckets against target (#101), positions with value and P/L (#100),
 * the trades log with "Aggiungi operazione" as the primary action (#102), then the instruments
 * with their price source and last price (#97, #98). */
export function PortafoglioPage() {
  const { t } = useTranslation();
  const titleId = useId();
  const config = useConfig();
  const instruments = useInstruments();
  const { create, update, addPrice } = useInstrumentMutations();
  const trade = useTradeMutations();
  const [editing, setEditing] = useState<Editing>(null);
  const [showP4, setShowP4] = useShowP4();

  const source = (i: Instrument) => {
    const name = t(`portafoglio.priceProvider.${i.price_provider ?? "manual"}`);
    return i.price_symbol ? `${name} (${i.price_symbol})` : name;
  };

  /** A bond's coupon kind ("Fissa 2,5%", "Zero coupon", "Da completare"); — for ETFs. */
  const coupon = (i: Instrument) => {
    if (i.asset_class !== "govt_bond") return "—";
    if (i.coupon_kind === "fixed" && i.coupon_rate)
      return t("portafoglio.fixedCoupon", { rate: fractionToPercent(i.coupon_rate) });
    return t(`portafoglio.couponKind.${i.coupon_kind ?? "none"}`);
  };

  return (
    <section>
      <div className="mb-4 flex items-center justify-between">
        <h1 className="text-2xl font-semibold">{t("nav.portafoglio")}</h1>
        <button
          type="button"
          onClick={() => setEditing({ mode: "trade" })}
          className="rounded bg-blue-600 px-3 py-1.5 text-sm text-white"
        >
          {t("portafoglio.trades.add")}
        </button>
      </div>

      {(editing?.mode === "trade" || editing?.mode === "editTrade") &&
        config.data &&
        instruments.data && (
          <TradeForm
            key={
              editing.mode === "editTrade"
                ? `trade-${String(editing.trade.id)}`
                : `new-trade-${editing.prefill ? `${String(editing.prefill.instrument_id)}-${editing.prefill.account}` : ""}`
            }
            config={config.data}
            instruments={instruments.data}
            initial={editing.mode === "editTrade" ? editing.trade : undefined}
            prefill={editing.mode === "trade" ? editing.prefill : undefined}
            onCancel={() => setEditing(null)}
            onPreview={(input) =>
              trade.preview.mutateAsync({
                input,
                replacing: editing.mode === "editTrade" ? editing.trade.id : undefined,
              })
            }
            onSubmit={async (input) => {
              if (editing.mode === "editTrade") {
                await trade.update.mutateAsync({ id: editing.trade.id, input });
              } else {
                await trade.create.mutateAsync({ input });
              }
              setEditing(null);
            }}
          />
        )}

      {editing?.mode === "price" && (
        <PriceForm
          key={`price-${String(editing.instrument.id)}`}
          instrument={editing.instrument}
          onCancel={() => setEditing(null)}
          onSubmit={async (price) => {
            await addPrice.mutateAsync({ id: editing.instrument.id, price });
            setEditing(null);
          }}
        />
      )}

      {(editing?.mode === "add" || editing?.mode === "edit") && config.data && (
        <InstrumentForm
          key={editing.mode === "edit" ? editing.instrument.id : "new"}
          config={config.data}
          initial={editing.mode === "edit" ? editing.instrument : undefined}
          onCancel={() => setEditing(null)}
          onSubmit={async (input) => {
            if (editing.mode === "edit") {
              // The ISIN and the type are fixed once the instrument exists.
              const patch: InstrumentPatch = {
                ticker: input.ticker,
                name: input.name,
                bucket: input.bucket,
                price_provider: input.price_provider,
                price_symbol: input.price_symbol,
                maturity: input.maturity,
                coupon_kind: input.coupon_kind,
                coupon_rate: input.coupon_rate,
                coupon_dates: input.coupon_dates,
                coupon_steps: input.coupon_steps,
              };
              await update.mutateAsync({ id: editing.instrument.id, patch });
            } else {
              await create.mutateAsync(input);
            }
            setEditing(null);
          }}
        />
      )}

      <label className="mb-4 flex items-center gap-2 text-sm text-gray-600">
        <input type="checkbox" checked={showP4} onChange={(e) => setShowP4(e.target.checked)} />
        {t("portafoglio.buckets.showP4")}
      </label>

      <BucketCards showP4={showP4} />

      <BucketSplit showP4={showP4} />

      <Positions showP4={showP4} />

      <BondCalendar
        onComplete={(id) => {
          const bond = instruments.data?.find((i) => i.id === id);
          if (bond) setEditing({ mode: "edit", instrument: bond });
        }}
        onRedeem={(maturity, holding) => {
          setEditing({
            mode: "trade",
            prefill: {
              date: maturity.date,
              instrument_id: maturity.instrument_id,
              side: "sell",
              quantity: holding.nominal,
              price: "100",
              account: holding.account,
            },
          });
          window.scrollTo({ top: 0 });
        }}
      />

      <TradesLog onEdit={(chosen) => setEditing({ mode: "editTrade", trade: chosen })} />

      <div className="mb-2 flex items-center justify-between">
        <h2 id={titleId} className="text-lg font-semibold">
          {t("portafoglio.instruments")}
        </h2>
        <button
          type="button"
          onClick={() => setEditing({ mode: "add" })}
          className="rounded border border-gray-300 px-3 py-1 text-sm"
        >
          {t("portafoglio.add")}
        </button>
      </div>
      {instruments.isError && <p className="text-red-700">{t("portafoglio.error")}</p>}
      {instruments.isPending && <p className="text-gray-500">{t("portafoglio.loading")}</p>}
      {instruments.data?.length === 0 && (
        <p className="text-gray-500">{t("portafoglio.empty")}</p>
      )}
      {instruments.data && instruments.data.length > 0 && (
        <div className="overflow-x-auto">
          <table aria-labelledby={titleId} className="w-full text-sm">
            <thead className="text-left text-gray-500">
              <tr>
                <th className="py-1 pr-3 font-normal">{t("portafoglio.form.name")}</th>
                <th className="py-1 pr-3 font-normal">{t("portafoglio.form.ticker")}</th>
                <th className="py-1 pr-3 font-normal">{t("portafoglio.form.isin")}</th>
                <th className="py-1 pr-3 font-normal">{t("portafoglio.form.assetClass")}</th>
                <th className="py-1 pr-3 font-normal">{t("portafoglio.form.bucket")}</th>
                <th className="py-1 pr-3 font-normal">{t("portafoglio.form.priceProvider")}</th>
                <th className="py-1 pr-3 font-normal">{t("portafoglio.form.maturity")}</th>
                <th className="py-1 pr-3 font-normal">{t("portafoglio.coupon")}</th>
                <th className="py-1 pr-3 text-right font-normal">{t("portafoglio.lastPrice")}</th>
                <th className="py-1 font-normal">
                  <span className="sr-only">{t("portafoglio.actions")}</span>
                </th>
              </tr>
            </thead>
            <tbody>
              {instruments.data.map((i) => (
                <tr key={i.id} className="border-t border-gray-100">
                  <td className="py-1 pr-3">{i.name}</td>
                  <td className="py-1 pr-3">{i.ticker ?? "—"}</td>
                  <td className="py-1 pr-3 font-mono text-xs">{i.isin}</td>
                  <td className="py-1 pr-3">{t(`portafoglio.assetClass.${i.asset_class}`)}</td>
                  <td className="py-1 pr-3">{bucketLabel(config.data, i.bucket)}</td>
                  <td className="py-1 pr-3">{source(i)}</td>
                  <td className="py-1 pr-3 tabular-nums">
                    {i.maturity ? formatDate(i.maturity) : "—"}
                  </td>
                  <td className="py-1 pr-3">{coupon(i)}</td>
                  <td className="py-1 pr-3 text-right tabular-nums">
                    {i.last_price ? (
                      <span className="flex flex-col items-end">
                        <span>{formatPrice(i.last_price.price, i.asset_class)}</span>
                        <span className="text-xs text-gray-500">
                          {formatDate(i.last_price.date)}
                          {i.stale && (
                            <span className="ml-1 rounded bg-amber-100 px-1 text-amber-800">
                              {t("portafoglio.stale")}
                            </span>
                          )}
                        </span>
                      </span>
                    ) : (
                      <span className="text-gray-500">{t("portafoglio.noPrice")}</span>
                    )}
                  </td>
                  <td className="space-x-3 py-1 text-right whitespace-nowrap">
                    <button
                      type="button"
                      aria-label={t("portafoglio.price.enterOne", { name: i.name })}
                      onClick={() => setEditing({ mode: "price", instrument: i })}
                      className="text-blue-700 hover:underline"
                    >
                      {t("portafoglio.price.enter")}
                    </button>
                    <button
                      type="button"
                      aria-label={t("portafoglio.editOne", { name: i.name })}
                      onClick={() => setEditing({ mode: "edit", instrument: i })}
                      className="text-blue-700 hover:underline"
                    >
                      {t("portafoglio.edit")}
                    </button>
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}
    </section>
  );
}
