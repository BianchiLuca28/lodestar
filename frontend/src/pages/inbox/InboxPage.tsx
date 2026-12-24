import { useState } from "react";
import { useTranslation } from "react-i18next";
import { Link } from "react-router";

import { Alert } from "@/components/ui/alert";
import { Button } from "@/components/ui/button";
import { EmptyState } from "@/components/ui/empty-state";
import { Skeleton } from "@/components/ui/skeleton";
import { formatDate, formatMoney, todayRome } from "@/lib/format";
import { ApiError, useConfig } from "@/pages/movimenti/useTransactions";
import { TradeForm } from "@/pages/portafoglio/TradeForm";
import { useInstruments } from "@/pages/portafoglio/useInstruments";
import { useTradeMutations } from "@/pages/portafoglio/useTrades";

import { BankImportDialog } from "./BankImportDialog";
import { BankImportGroup } from "./BankImportGroup";
import { DraftCard } from "./DraftCard";
import { NewFormatDialog } from "./NewFormatDialog";
import { ReceiptUpload } from "./ReceiptUpload";
import { RejectDuplicates } from "./RejectDuplicates";
import { FailedMessages } from "./FailedMessages";
import {
  type BankImport,
  type Draft,
  hasDuplicate,
  heldBack,
  type ImportApproval,
  useApproveImport,
  useBankImport,
  useDraftMutations,
  usePendingDrafts,
  usePendingImports,
} from "./useDrafts";

/** Skip reasons counted in the report, not listed: already recorded, in the ledger or the
 * Inbox (#135) or as a trade (#139), or a withholding included in its coupon's net line. */
const COUNTED = ["inLedger", "inInbox", "inTrades", "inNet"];

export function InboxPage() {
  const { t } = useTranslation();
  const drafts = usePendingDrafts();
  const config = useConfig();
  const { edit, approve, reject, approveMany, rejectMany } = useDraftMutations();
  const bankImport = useBankImport();
  const imports = usePendingImports();
  const approveImport = useApproveImport();
  const [approval, setApproval] = useState<ImportApproval | null>(null);
  const [importing, setImporting] = useState(false);
  const [report, setReport] = useState<BankImport | null>(null);
  // A statement no format reads: its columns are mapped once (#144).
  const [mapping, setMapping] = useState<{ account: string; file: File } | null>(null);
  // The trade proposal being recorded with the trade form (#139).
  const [recording, setRecording] = useState<Draft | null>(null);
  // The last approve or reject, so a failure can be tried again with "Riprova" (#261).
  const [lastDecision, setLastDecision] = useState<(() => void) | null>(null);
  const decisions = [approve, reject, approveMany, rejectMany];
  const failedDecision = decisions.find((m) => m.isError)?.error ?? null;
  const decide = (run: () => void) => {
    setLastDecision(() => run);
    run();
  };
  const instruments = useInstruments();
  const trade = useTradeMutations();

  // Rows already recorded are counted; the others the bank couldn't give are listed.
  const problems = (report?.skipped ?? []).filter((s) => !COUNTED.includes(s.reason));
  const final = report?.final_balance;
  const items = drafts.data ?? [];
  // Drafts of a bank import still listed go under it (#136); the rest stay in one list.
  const grouped = new Set((imports.data ?? []).map((i) => i.id));
  const loose = items.filter((d) => d.bank_import_id == null || !grouped.has(d.bank_import_id));
  // A draft to complete, a possible duplicate or a note to read needs a look first (#209).
  const clean = loose.filter((d) => heldBack(d) === null);
  const duplicates = loose.filter(hasDuplicate).map((d) => d.id);
  const busy =
    approve.isPending ||
    reject.isPending ||
    approveMany.isPending ||
    rejectMany.isPending ||
    approveImport.isPending;
  // Why the drafts an import approval left behind stayed: counted by reason.
  const left = approval?.left ?? [];
  const count = (reason: string) => left.filter((l) => l.reason === reason).length;
  const known: [string, string][] = [
    ["tradeProposal", "inbox.group.tradeProposal"],
    ["noCategory", "inbox.group.noCategory"],
    ["possibleDuplicate", "inbox.group.duplicate"],
    ["reviewNote", "inbox.group.reviewNote"],
  ];
  const others = left.length - known.reduce((sum, [reason]) => sum + count(reason), 0);
  const leftParts = [
    ...known.map(([reason, key]) => [count(reason), key] as const),
    [others, "inbox.group.invalid"] as const,
  ]
    .filter(([count]) => Number(count) > 0)
    .map(([count, key]) => t(String(key), { count: Number(count) }));

  const card = (draft: Draft) =>
    config.data && (
      <DraftCard
        key={draft.id}
        draft={draft}
        config={config.data}
        today={todayRome()}
        busy={busy}
        onEdit={(lines) => edit.mutateAsync({ id: draft.id, lines })}
        onApprove={() => decide(() => approve.mutate(draft.id))}
        onReject={() => decide(() => reject.mutate(draft.id))}
        onRecordTrade={() => setRecording(draft)}
      />
    );

  function approveAll() {
    const ids = clean.map((d) => d.id);
    const left = loose.flatMap((d) => {
      const reason = heldBack(d);
      return reason === null ? [] : [{ draft_id: d.id, reason }];
    });
    // The same result as an import's "Approva tutte": what was approved, and why the rest stayed
    // (held back on the page, or refused by the server with its reason).
    decide(() =>
      approveMany.mutate(ids, {
        onSuccess: (result) =>
          setApproval({
            approved: result.approved,
            left: [...left, ...result.failed.map((f) => ({ draft_id: f.draft_id, reason: f.key }))],
          }),
      }),
    );
  }

  return (
    <section className="p-6">
      <header className="mb-5 flex flex-wrap items-center justify-between gap-3">
        <h1 className="text-2xl font-bold">{t("nav.inbox")}</h1>
        <div className="flex flex-wrap items-center gap-2">
          <RejectDuplicates
            count={duplicates.length}
            busy={busy}
            onReject={() => decide(() => rejectMany.mutate(duplicates))}
          />
          <ReceiptUpload />
          <Button variant="secondary" onClick={() => setImporting(true)}>
            {t("inbox.import.title")}
          </Button>
          {clean.length > 0 && (
            <Button disabled={busy} onClick={approveAll}>
              {t("inbox.approveAll", { count: clean.length })}
            </Button>
          )}
        </div>
      </header>

      {importing && config.data && (
        <BankImportDialog
          config={config.data}
          onClose={() => setImporting(false)}
          onImport={async (account, file, format) => {
            const result = await bankImport.mutateAsync({ account, file, format });
            setReport(result);
            setImporting(false);
            return result;
          }}
          onUnknown={(account, file) => {
            setImporting(false);
            setMapping({ account, file });
          }}
        />
      )}
      {mapping && (
        <NewFormatDialog
          file={mapping.file}
          onClose={() => setMapping(null)}
          onImport={async (format) => {
            const result = await bankImport.mutateAsync({ ...mapping, format });
            setReport(result);
            setMapping(null);
          }}
        />
      )}
      {report && (
        <Alert tone="info" aria-label={t("inbox.import.report")} className="mb-4">
          <p className="font-semibold">
            {t("inbox.import.done", { format: report.format, account: report.account })}
          </p>
          <p>
            {t("inbox.import.counts", { read: report.rows_read })}
            {COUNTED.map((reason) => {
              const count = report.skipped.filter((s) => s.reason === reason).length;
              return count > 0 ? ` · ${t(`inbox.import.${reason}`, { count })}` : "";
            })}
            {` · ${t("inbox.import.created", { count: report.drafts_created })}`}
            {report.to_check > 0 && `, ${t("inbox.import.toCheck", { count: report.to_check })}`}
          </p>
          {final && report && (
            <p className="mt-1">
              {t("inbox.import.finalBalance", {
                format: report.format,
                date: formatDate(final.date),
                amount: formatMoney(String(final.amount)),
              })}{" "}
              <Link
                className="font-medium text-primary underline underline-offset-2 hover:text-primary/80"
                to={`/movimenti?${new URLSearchParams({
                  verifica: report.account,
                  data: final.date,
                  saldo: String(final.amount),
                }).toString()}`}
              >
                {t("inbox.import.checkBalance")}
              </Link>
            </p>
          )}
          {problems.length > 0 && (
            <ul className="mt-1 list-disc pl-5 text-muted-foreground">
              {problems.map((s) => (
                <li key={s.row}>
                  {t("inbox.import.skippedRow", {
                    row: s.row,
                    reason: t(`inbox.import.reason.${s.reason}`),
                  })}
                </li>
              ))}
            </ul>
          )}
        </Alert>
      )}

      {recording?.proposal && config.data && instruments.data && (
        <TradeForm
          key={recording.id}
          config={config.data}
          instruments={instruments.data}
          prefill={{
            date: recording.lines[0]?.date ?? todayRome(),
            instrument_id: recording.proposal.instrument_id ?? null,
            side: recording.proposal.side,
            quantity: recording.proposal.quantity ?? null,
            price: recording.proposal.price ?? null,
            account:
              recording.lines[0]?.from_account ??
              recording.lines[0]?.to_account ??
              config.data.trade_account,
          }}
          hint={t("inbox.proposal.formHint", {
            amount: formatMoney(String(recording.lines[0]?.amount ?? "0")),
            date: formatDate(recording.lines[0]?.date ?? todayRome()),
          })}
          onCancel={() => setRecording(null)}
          onPreview={(input) => trade.preview.mutateAsync({ input })}
          onSubmit={async (input) => {
            await trade.create.mutateAsync({ input, draftId: recording.id });
            setRecording(null);
          }}
        />
      )}

      {drafts.isPending && (
        <div className="flex flex-col gap-3">
          {[0, 1, 2].map((i) => (
            <Skeleton key={i} className="h-36" />
          ))}
        </div>
      )}
      <FailedMessages />
      {drafts.isError && <Alert tone="danger" className="mb-3">{t("inbox.error")}</Alert>}
      {failedDecision && (
        <Alert tone="danger" className="mb-3">
          <span className="flex flex-wrap items-center gap-3">
            {t("inbox.decisionFailed", {
              reason: failedDecision instanceof ApiError ? t(failedDecision.key) : t("error.domain"),
            })}
            {lastDecision && (
              <Button size="sm" variant="secondary" disabled={busy} onClick={lastDecision}>
                {t("inbox.retry")}
              </Button>
            )}
          </span>
        </Alert>
      )}
      {drafts.isSuccess && items.length === 0 && (
        <EmptyState title={t("inbox.empty")} className="mb-4" />
      )}

      {approval && (
        <Alert tone="success" aria-label={t("inbox.group.result")} className="mb-4">
          {t("inbox.group.approved", { count: approval.approved.length })}
          {approval.left.length > 0 && (
            <>
              {" · "}
              {t("inbox.group.left", { count: approval.left.length })}
              {": "}
              {leftParts.join(", ")}
            </>
          )}
        </Alert>
      )}

      {config.data && (
        <div className="flex flex-col gap-3">
          {loose.map(card)}
          {(imports.data ?? []).map((imp) => {
            const own = items.filter((d) => d.bank_import_id === imp.id);
            return own.length === 0 ? null : (
              <BankImportGroup
                key={imp.id}
                bankImport={imp}
                drafts={own}
                busy={busy}
                onApproveAll={() =>
                  approveImport.mutate(imp.id, { onSuccess: (result) => setApproval(result) })
                }
                onRejectDuplicates={(ids) => rejectMany.mutate(ids)}
              >
                {own.map(card)}
              </BankImportGroup>
            );
          })}
        </div>
      )}
    </section>
  );
}
