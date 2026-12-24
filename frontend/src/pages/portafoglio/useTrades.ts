import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";

import type { components } from "@/api/schema";
import { request, send, useSaveKey } from "@/pages/movimenti/useTransactions";

export type Trade = components["schemas"]["TradeOut"];
export type TradeInput = components["schemas"]["TradeIn"];
export type TradePreview = components["schemas"]["PreviewOut"];

/** Every trade, newest first (#102). */
export function useTrades() {
  return useQuery({ queryKey: ["trades"], queryFn: () => request<Trade[]>("/api/trades") });
}

/** Preview, add, edit and delete. A trade owns its ledger lines (ADR 0023): it moves cash,
 * positions and buckets, so all of them reload. */
export function useTradeMutations() {
  const client = useQueryClient();
  const saveKey = useSaveKey();
  const onSuccess = () =>
    Promise.all(
      ["trades", "positions", "buckets", "bonds", "transactions", "overview", "drafts", "bank-imports"].map((key) =>
        client.invalidateQueries({ queryKey: [key] }),
      ),
    );
  return {
    preview: useMutation({
      mutationFn: ({ input, replacing }: { input: TradeInput; replacing?: number }) =>
        send<TradePreview>(
          "POST",
          replacing === undefined
            ? "/api/trades/preview"
            : `/api/trades/preview?replacing=${String(replacing)}`,
          input,
        ),
    }),
    /** With `draftId`, the trade proposal of a bank import it records is approved with it (#139). */
    create: useMutation({
      mutationFn: ({ input, draftId }: { input: TradeInput; draftId?: number }) =>
        send<Trade>(
          "POST",
          draftId === undefined ? "/api/trades" : `/api/trades?draft_id=${String(draftId)}`,
          input,
          saveKey.headerFor({ input, draftId }),
        ),
      onSuccess: () => {
        saveKey.done();
        return onSuccess();
      },
    }),
    update: useMutation({
      mutationFn: ({ id, input }: { id: number; input: TradeInput }) =>
        send<Trade>("PUT", `/api/trades/${String(id)}`, input),
      onSuccess,
    }),
    remove: useMutation({
      mutationFn: (id: number) => send<unknown>("DELETE", `/api/trades/${String(id)}`),
      onSuccess,
    }),
  };
}
