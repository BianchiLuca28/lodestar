import { Plus } from "lucide-react";
import { useState } from "react";
import { useTranslation } from "react-i18next";
import { useSearchParams } from "react-router";

import { Button } from "@/components/ui/button";
import { Dialog, DialogContent } from "@/components/ui/dialog";
import { Checkbox } from "@/components/ui/form";
import { Tabs, TabsContent, TabsList, TabsTrigger } from "@/components/ui/tabs";
import { formatDate } from "@/lib/format";

import { useConfig } from "@/pages/movimenti/useTransactions";

import { BondCalendar } from "./BondCalendar";
import { BucketCards } from "./BucketCards";
import { BucketSplit } from "./BucketSplit";
import { InstrumentForm } from "./InstrumentForm";
import { Instruments } from "./Instruments";
import { Positions, PositionTotals } from "./Positions";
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

/** The detail tabs below the summary; the chosen one is kept in the URL (?sezione=…). */
const SECTIONS = ["posizioni", "scadenze", "operazioni", "strumenti"] as const;
type Section = (typeof SECTIONS)[number];

/** Portafoglio (design §8), in two levels (#223): the summary always in view (the pillars
 * against target, the split and the totals per pillar), then the detail in tabs: positions,
 * coupons and maturities, trades, instruments. Every form opens in a dialog; "Aggiungi
 * operazione" is the primary action. */
export function PortafoglioPage() {
  const { t } = useTranslation();
  const config = useConfig();
  const instruments = useInstruments();
  const { create, update, addPrice } = useInstrumentMutations();
  const trade = useTradeMutations();
  const [editing, setEditing] = useState<Editing>(null);
  const [showP4, setShowP4] = useShowP4();
  const [search, setSearch] = useSearchParams();
  const section: Section = SECTIONS.find((s) => s === search.get("sezione")) ?? "posizioni";
  const close = () => setEditing(null);

  const title = (() => {
    switch (editing?.mode) {
      case "trade":
        return t("portafoglio.trades.add");
      case "editTrade":
        return t("portafoglio.trades.editOne", {
          name: editing.trade.name,
          date: formatDate(editing.trade.date),
        });
      case "add":
        return t("portafoglio.add");
      case "edit":
        return t("portafoglio.editOne", { name: editing.instrument.name });
      case "price":
        return t("portafoglio.price.formLabel", { name: editing.instrument.name });
      default:
        return "";
    }
  })();

  return (
    <section>
      <div className="mb-5 flex flex-wrap items-center justify-between gap-3">
        <h1 className="text-2xl font-bold">{t("nav.portafoglio")}</h1>
        <Button onClick={() => setEditing({ mode: "trade" })}>
          <Plus size={16} aria-hidden="true" />
          {t("portafoglio.trades.add")}
        </Button>
      </div>

      <Dialog open={editing !== null} onOpenChange={(open) => !open && close()}>
        <DialogContent title={title} className="max-w-3xl">
          {(editing?.mode === "trade" || editing?.mode === "editTrade") &&
            config.data &&
            instruments.data && (
              <TradeForm
                key={
                  editing.mode === "editTrade"
                    ? `trade-${String(editing.trade.id)}`
                    : `new-trade-${editing.prefill ? `${String(editing.prefill.instrument_id)}-${editing.prefill.account}` : ""}`
                }
                framed={false}
                config={config.data}
                instruments={instruments.data}
                initial={editing.mode === "editTrade" ? editing.trade : undefined}
                prefill={editing.mode === "trade" ? editing.prefill : undefined}
                onCancel={close}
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
                  close();
                }}
              />
            )}

          {editing?.mode === "price" && (
            <PriceForm
              key={`price-${String(editing.instrument.id)}`}
              instrument={editing.instrument}
              onCancel={close}
              onSubmit={async (price) => {
                await addPrice.mutateAsync({ id: editing.instrument.id, price });
                close();
              }}
            />
          )}

          {(editing?.mode === "add" || editing?.mode === "edit") && config.data && (
            <InstrumentForm
              key={editing.mode === "edit" ? editing.instrument.id : "new"}
              config={config.data}
              initial={editing.mode === "edit" ? editing.instrument : undefined}
              onCancel={close}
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
                close();
              }}
            />
          )}
        </DialogContent>
      </Dialog>

      <BucketCards
        showP4={showP4}
        action={
          <label className="flex items-center gap-2 text-sm text-muted-foreground">
            <Checkbox checked={showP4} onChange={(e) => setShowP4(e.target.checked)} />
            {t("portafoglio.buckets.showP4")}
          </label>
        }
      />

      <div className="mb-8 grid gap-4 lg:grid-cols-2">
        <BucketSplit showP4={showP4} />
        <PositionTotals showP4={showP4} />
      </div>

      <Tabs
        value={section}
        onValueChange={(value) =>
          setSearch(
            (prev) => {
              const next = new URLSearchParams(prev);
              if (value === "posizioni") next.delete("sezione");
              else next.set("sezione", value);
              return next;
            },
            { replace: true },
          )
        }
      >
        <TabsList aria-label={t("portafoglio.sections")} className="mb-1 flex w-full">
          <TabsTrigger value="posizioni">{t("portafoglio.positions.title")}</TabsTrigger>
          <TabsTrigger value="scadenze">{t("portafoglio.bonds.title")}</TabsTrigger>
          <TabsTrigger value="operazioni">{t("portafoglio.trades.title")}</TabsTrigger>
          <TabsTrigger value="strumenti">{t("portafoglio.instruments")}</TabsTrigger>
        </TabsList>
        <TabsContent value="posizioni">
          <Positions showP4={showP4} />
        </TabsContent>
        <TabsContent value="scadenze">
          <BondCalendar
            onComplete={(id) => {
              const bond = instruments.data?.find((i) => i.id === id);
              if (bond) setEditing({ mode: "edit", instrument: bond });
            }}
            onRedeem={(maturity, holding) =>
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
              })
            }
          />
        </TabsContent>
        <TabsContent value="operazioni">
          <TradesLog onEdit={(chosen) => setEditing({ mode: "editTrade", trade: chosen })} />
        </TabsContent>
        <TabsContent value="strumenti">
          <Instruments
            onAdd={() => setEditing({ mode: "add" })}
            onEdit={(instrument) => setEditing({ mode: "edit", instrument })}
            onPrice={(instrument) => setEditing({ mode: "price", instrument })}
          />
        </TabsContent>
      </Tabs>
    </section>
  );
}
