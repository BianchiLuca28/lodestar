import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";

import type { components } from "@/api/schema";
import { request, send } from "@/pages/movimenti/useTransactions";

export type Instrument = components["schemas"]["InstrumentOut"];
export type InstrumentInput = components["schemas"]["InstrumentIn"];
export type InstrumentPatch = components["schemas"]["InstrumentPatch"];
export type PriceInput = components["schemas"]["PriceIn"];
export type AssetClass = Instrument["asset_class"];
export type PriceProvider = NonNullable<Instrument["price_provider"]>;

export const ASSET_CLASSES: AssetClass[] = ["equity_etf", "money_market_etf", "govt_bond"];
export const PRICE_PROVIDERS: PriceProvider[] = ["yfinance", "tradegate", "borsa_italiana", "manual"];

/** Every instrument, held or on the watchlist, by name. */
export function useInstruments() {
  return useQuery({
    queryKey: ["instruments"],
    queryFn: () => request<Instrument[]>("/api/instruments"),
  });
}

/** Add and edit; each reloads the list when it succeeds. */
export function useInstrumentMutations() {
  const client = useQueryClient();
  const onSuccess = () => client.invalidateQueries({ queryKey: ["instruments"] });
  return {
    create: useMutation({
      mutationFn: (input: InstrumentInput) => send<Instrument>("POST", "/api/instruments", input),
      onSuccess,
    }),
    update: useMutation({
      mutationFn: ({ id, patch }: { id: number; patch: InstrumentPatch }) =>
        send<Instrument>("PATCH", `/api/instruments/${String(id)}`, patch),
      onSuccess,
    }),
    addPrice: useMutation({
      mutationFn: ({ id, price }: { id: number; price: PriceInput }) =>
        send<unknown>("POST", `/api/instruments/${String(id)}/prices`, price),
      onSuccess,
    }),
  };
}
