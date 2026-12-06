import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";

import type { components } from "@/api/schema";
import { request, send, type TransactionInput } from "@/pages/movimenti/useTransactions";

export type Draft = components["schemas"]["DraftOut"];
export type DraftLine = components["schemas"]["DraftLineOut"];
export type BankImport = components["schemas"]["BankImportOut"];
export type PendingImport = components["schemas"]["PendingImportOut"];
export type ImportApproval = components["schemas"]["ApprovedOut"];

/** The bank imports that still have drafts to review (#136). */
export function usePendingImports() {
  return useQuery({
    queryKey: ["bank-imports"],
    queryFn: () => request<PendingImport[]>("/api/bank-imports"),
    refetchInterval: 30_000,
  });
}

/** Approve an import's drafts that can go as they are; the server reports the others. */
export function useApproveImport() {
  const client = useQueryClient();
  return useMutation({
    mutationFn: (id: number) =>
      send<ImportApproval>("POST", `/api/bank-imports/${String(id)}/approve`),
    onSettled: async () => {
      for (const key of ["drafts", "bank-imports", "transactions"]) {
        await client.invalidateQueries({ queryKey: [key] });
      }
    },
  });
}

const PENDING = ["drafts", "pending"];

export function usePendingDrafts() {
  return useQuery({
    queryKey: PENDING,
    queryFn: () => request<Draft[]>("/api/drafts?status=pending"),
    // While the model is suggesting categories (#137), drafts fill in every few seconds.
    refetchInterval: (query) => (query.state.data?.some((d) => d.categorising) ? 3_000 : 30_000),
  });
}

/** Edit, approve and reject; each reloads the drafts, and approval also the ledger. */
export function useDraftMutations() {
  const client = useQueryClient();
  const reload = () => client.invalidateQueries({ queryKey: ["drafts"] });
  const reloadAll = async () => {
    await reload();
    await client.invalidateQueries({ queryKey: ["transactions"] });
  };
  const decide = (id: number, action: "approve" | "reject") =>
    send<Draft>("POST", `/api/drafts/${String(id)}/${action}`);
  return {
    edit: useMutation({
      mutationFn: ({ id, lines }: { id: number; lines: TransactionInput[] }) =>
        send<Draft>("PUT", `/api/drafts/${String(id)}/lines`, { lines }),
      onSuccess: reload,
    }),
    approve: useMutation({ mutationFn: (id: number) => decide(id, "approve"), onSuccess: reloadAll }),
    reject: useMutation({ mutationFn: (id: number) => decide(id, "reject"), onSuccess: reload }),
    /** Approve one after another, so a failure stops at a known draft. */
    approveMany: useMutation({
      mutationFn: async (ids: number[]) => {
        for (const id of ids) await decide(id, "approve");
      },
      onSettled: reloadAll,
    }),
  };
}

/** Upload a bank statement: its file's bytes as the body (#134). */
export function useBankImport() {
  const client = useQueryClient();
  return useMutation({
    mutationFn: ({ account, file }: { account: string; file: File }) =>
      request<BankImport>(
        `/api/bank-imports?${new URLSearchParams({ account, file_name: file.name }).toString()}`,
        { method: "POST", headers: { "Content-Type": "application/octet-stream" }, body: file },
      ),
    onSuccess: async () => {
      await client.invalidateQueries({ queryKey: ["drafts"] });
      await client.invalidateQueries({ queryKey: ["bank-imports"] });
    },
  });
}

/** Upload one receipt photo: read into a receipt draft while the request waits (#142). */
export function useReceiptUpload() {
  const client = useQueryClient();
  return useMutation({
    mutationFn: (file: File) =>
      request<Draft>(`/api/receipts?${new URLSearchParams({ file_name: file.name }).toString()}`, {
        method: "POST",
        headers: { "Content-Type": "application/octet-stream" },
        body: file,
      }),
    onSuccess: () => client.invalidateQueries({ queryKey: ["drafts"] }),
  });
}

/** Every line has a category: the draft can be approved as it is. */
/** Every line has a category, and it is not a trade to record with the trade form (#139). */
export function isComplete(draft: Draft): boolean {
  return draft.proposal == null && draft.lines.every((l) => l.category !== "");
}

export function hasDuplicate(draft: Draft): boolean {
  return draft.lines.some((l) => l.possible_duplicates.length > 0);
}
