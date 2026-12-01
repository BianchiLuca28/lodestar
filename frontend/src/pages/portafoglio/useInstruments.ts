import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";

import type { components } from "@/api/schema";
import { request, send } from "@/pages/movimenti/useTransactions";

export type Instrument = components["schemas"]["InstrumentOut"];
export type InstrumentInput = components["schemas"]["InstrumentIn"];
export type InstrumentPatch = components["schemas"]["InstrumentPatch"];
export type PriceInput = components["schemas"]["PriceIn"];
export type PositionsOut = components["schemas"]["PositionsOut"];
export type Position = PositionsOut["positions"][number];
export type BucketsOut = components["schemas"]["BucketsOut"];
export type Bucket = BucketsOut["buckets"][number];
export type AssetClass = Instrument["asset_class"];
export type PriceProvider = NonNullable<Instrument["price_provider"]>;
export type CouponKind = NonNullable<Instrument["coupon_kind"]>;

export const ASSET_CLASSES: AssetClass[] = ["equity_etf", "money_market_etf", "govt_bond"];
export const PRICE_PROVIDERS: PriceProvider[] = ["yfinance", "borsa_italiana", "manual"];
export const COUPON_KINDS: CouponKind[] = ["fixed", "zero", "step_up"];

/** Every instrument, held or on the watchlist, by name. */
export function useInstruments() {
  return useQuery({
    queryKey: ["instruments"],
    queryFn: () => request<Instrument[]>("/api/instruments"),
  });
}

/** Open positions with value and P/L, and totals per bucket and overall (#100). */
export function usePositions() {
  return useQuery({
    queryKey: ["positions"],
    queryFn: () => request<PositionsOut>("/api/positions"),
  });
}

/** Each bucket's value today against its target (#101). */
export function useBuckets() {
  return useQuery({
    queryKey: ["buckets"],
    queryFn: () => request<BucketsOut>("/api/buckets"),
  });
}

/** Add and edit; each reloads the list when it succeeds. */
export function useInstrumentMutations() {
  const client = useQueryClient();
  // A new price or bucket changes the positions and the buckets' values too.
  const onSuccess = () =>
    Promise.all(
      ["instruments", "positions", "buckets"].map((key) =>
        client.invalidateQueries({ queryKey: [key] }),
      ),
    );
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
