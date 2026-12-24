import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";

import type { components } from "@/api/schema";
import { request, send, type TransactionInput } from "@/pages/movimenti/useTransactions";

export type Draft = components["schemas"]["DraftOut"];
export type ReviewNote = components["schemas"]["ReviewNoteOut"];
export type DraftLine = components["schemas"]["DraftLineOut"];
export type BankImport = components["schemas"]["BankImportOut"];
export type PendingImport = components["schemas"]["PendingImportOut"];
export type ImportApproval = components["schemas"]["ApprovedOut"];
export type ApproveMany = components["schemas"]["ApproveManyOut"];
export type BankFormat = components["schemas"]["BankFormatOut"];
export type FormatColumns = components["schemas"]["ColumnsIO"];
export type DetectedTable = components["schemas"]["DetectOut"];
export type FormatPreview = components["schemas"]["FormatPreviewOut"];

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
    /** "Approva tutte" in one request (#261): the server runs to the end even if the page is
     * closed, and says what it approved and why the rest stayed. */
    approveMany: useMutation({
      mutationFn: (ids: number[]) => send<ApproveMany>("POST", "/api/drafts/approve", { ids }),
      onSettled: reloadAll,
    }),
    /** Reject one after another, the possible duplicates (the mirror of approveMany). */
    rejectMany: useMutation({
      mutationFn: async (ids: number[]) => {
        for (const id of ids) await decide(id, "reject");
      },
      onSettled: reload,
    }),
  };
}

const OCTETS = { "Content-Type": "application/octet-stream" };

/** Upload a bank statement: its file's bytes as the body (#134); `format`: one the user chose
 * (#144), otherwise it is recognised from the file. */
export function useBankImport() {
  const client = useQueryClient();
  return useMutation({
    mutationFn: ({ account, file, format }: { account: string; file: File; format?: string }) => {
      const query = new URLSearchParams({ account, file_name: file.name });
      if (format) query.set("format", format);
      return request<BankImport>(`/api/bank-imports?${query.toString()}`, {
        method: "POST",
        headers: OCTETS,
        body: file,
      });
    },
    onSuccess: async () => {
      await client.invalidateQueries({ queryKey: ["drafts"] });
      await client.invalidateQueries({ queryKey: ["bank-imports"] });
    },
  });
}

/** The built-in bank formats and the ones the user saved (#144). */
export function useBankFormats() {
  return useQuery({
    queryKey: ["bank-formats"],
    queryFn: () => request<BankFormat[]>("/api/bank-formats"),
  });
}

/** Map a new bank format (#144): the file's table and the local model's guess, then a preview
 * read by the server's own code, then save; rename and delete a saved one. */
export function useBankFormatMutations() {
  const client = useQueryClient();
  const reload = () => client.invalidateQueries({ queryKey: ["bank-formats"] });
  return {
    detect: useMutation({
      mutationFn: (file: File) =>
        request<DetectedTable>("/api/bank-formats/detect", {
          method: "POST",
          headers: OCTETS,
          body: file,
        }),
    }),
    preview: useMutation({
      mutationFn: ({ file, columns }: { file: File; columns: FormatColumns }) =>
        request<FormatPreview>(
          `/api/bank-formats/preview?${new URLSearchParams({ columns: JSON.stringify(columns) }).toString()}`,
          { method: "POST", headers: OCTETS, body: file },
        ),
    }),
    save: useMutation({
      mutationFn: (body: { label: string; header: string[]; columns: FormatColumns }) =>
        send<BankFormat>("POST", "/api/bank-formats", body),
      onSuccess: reload,
    }),
    rename: useMutation({
      mutationFn: ({ id, label }: { id: number; label: string }) =>
        send<BankFormat>("PATCH", `/api/bank-formats/${String(id)}`, { label }),
      onSuccess: reload,
    }),
    remove: useMutation({
      mutationFn: (id: number) => send<undefined>("DELETE", `/api/bank-formats/${String(id)}`),
      onSuccess: reload,
    }),
  };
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

export function hasDuplicate(draft: Draft): boolean {
  return draft.lines.some((l) => l.possible_duplicates.length > 0);
}

/** Why a draft can't be approved in bulk as it is, or null: the same reasons, in the same
 * order, as the server's `held_back` for an import's "Approva tutte" (#136, #209). */
export function heldBack(draft: Draft): string | null {
  if (draft.proposal != null) return "tradeProposal";
  if (draft.lines.some((l) => l.category === "")) return "noCategory";
  if (hasDuplicate(draft)) return "possibleDuplicate";
  if (draft.review_notes.length > 0) return "reviewNote";
  return null;
}
