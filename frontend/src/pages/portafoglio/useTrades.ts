import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";

import type { components } from "@/api/schema";
import { request, send } from "@/pages/movimenti/useTransactions";

export type Trade = components["schemas"]["TradeOut"];
export type TradeInput = components["schemas"]["TradeIn"];
export type TradePreview = components["schemas"]["PreviewOut"];
export type LinkedLine = components["schemas"]["LinkedLineOut"];

/** Every trade, newest first (#102). */
export function useTrades() {
  return useQuery({ queryKey: ["trades"], queryFn: () => request<Trade[]>("/api/trades") });
}

/** Ledger lines that could already hold a trade's cash, closest to its date first. */
export function useLinkable(date: string, side: string, account: string, enabled: boolean) {
  const params = new URLSearchParams({ date, side, account });
  return useQuery({
    queryKey: ["trades", "linkable", date, side, account],
    queryFn: () => request<LinkedLine[]>(`/api/trades/linkable?${params.toString()}`),
    enabled: enabled && date !== "",
  });
}

/** Preview, add and delete. A trade moves cash, positions and buckets, so all of them reload. */
export function useTradeMutations() {
  const client = useQueryClient();
  const onSuccess = () =>
    Promise.all(
      ["trades", "positions", "buckets", "transactions", "overview"].map((key) =>
        client.invalidateQueries({ queryKey: [key] }),
      ),
    );
  return {
    preview: useMutation({
      mutationFn: (input: TradeInput) =>
        send<TradePreview>("POST", "/api/trades/preview", input),
    }),
    create: useMutation({
      mutationFn: (input: TradeInput) => send<Trade>("POST", "/api/trades", input),
      onSuccess,
    }),
    remove: useMutation({
      mutationFn: (id: number) => send<unknown>("DELETE", `/api/trades/${String(id)}`),
      onSuccess,
    }),
  };
}
