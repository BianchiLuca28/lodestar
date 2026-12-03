import { useState } from "react";
import { useTranslation } from "react-i18next";

import { todayRome } from "@/lib/format";
import { useConfig } from "@/pages/movimenti/useTransactions";

import { BankImportDialog } from "./BankImportDialog";
import { DraftCard } from "./DraftCard";
import {
  type BankImport,
  hasDuplicate,
  isComplete,
  useBankImport,
  useDraftMutations,
  usePendingDrafts,
} from "./useDrafts";

/** Skip reasons that mean "already recorded" (#135): counted in the report, not listed. */
const RECORDED = ["inLedger", "inInbox"];

export function InboxPage() {
  const { t } = useTranslation();
  const drafts = usePendingDrafts();
  const config = useConfig();
  const { edit, approve, reject, approveMany } = useDraftMutations();
  const bankImport = useBankImport();
  const [skipped, setSkipped] = useState<number | null>(null);
  const [importing, setImporting] = useState(false);
  const [report, setReport] = useState<BankImport | null>(null);

  // Rows already recorded are counted; the others the bank couldn't give are listed.
  const problems = (report?.skipped ?? []).filter((s) => !RECORDED.includes(s.reason));
  const items = drafts.data ?? [];
  // A draft with a line to categorise, or a possible duplicate, needs a look first.
  const clean = items.filter((d) => isComplete(d) && !hasDuplicate(d));
  const busy = approve.isPending || reject.isPending || approveMany.isPending;

  function approveAll() {
    setSkipped(items.length - clean.length);
    approveMany.mutate(clean.map((d) => d.id));
  }

  return (
    <section className="p-6">
      <header className="mb-4 flex items-center justify-between">
        <h1 className="text-xl font-semibold">{t("nav.inbox")}</h1>
        <div className="flex gap-2">
          <button
            type="button"
            className="rounded border border-gray-300 px-3 py-2 text-sm hover:bg-gray-50"
            onClick={() => setImporting(true)}
          >
            {t("inbox.import.title")}
          </button>
          {clean.length > 0 && (
          <button
            type="button"
            disabled={busy}
            className="rounded bg-neutral-900 px-3 py-2 text-sm text-white disabled:opacity-50"
            onClick={approveAll}
          >
            {t("inbox.approveAll", { count: clean.length })}
          </button>
          )}
        </div>
      </header>

      {importing && config.data && (
        <BankImportDialog
          config={config.data}
          onClose={() => setImporting(false)}
          onImport={async (account, file) => {
            const result = await bankImport.mutateAsync({ account, file });
            setReport(result);
            setImporting(false);
            return result;
          }}
        />
      )}
      {report && (
        <section
          role="status"
          aria-label={t("inbox.import.report")}
          className="mb-4 rounded border border-blue-200 bg-blue-50 p-3 text-sm"
        >
          <p className="font-semibold">
            {t("inbox.import.done", { format: report.format, account: report.account })}
          </p>
          <p>
            {t("inbox.import.counts", { read: report.rows_read })}
            {RECORDED.map((reason) => {
              const count = report.skipped.filter((s) => s.reason === reason).length;
              return count > 0 ? ` · ${t(`inbox.import.${reason}`, { count })}` : "";
            })}
            {` · ${t("inbox.import.created", { count: report.drafts_created })}`}
            {report.to_check > 0 && `, ${t("inbox.import.toCheck", { count: report.to_check })}`}
          </p>
          {problems.length > 0 && (
            <ul className="mt-1 list-disc pl-5 text-gray-700">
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
        </section>
      )}

      {skipped !== null && skipped > 0 && (
        <p className="mb-3 text-sm text-amber-800">{t("inbox.skipped", { count: skipped })}</p>
      )}
      {drafts.isPending && <p className="text-sm text-gray-500">{t("inbox.loading")}</p>}
      {drafts.isError && <p className="text-sm text-red-700">{t("inbox.error")}</p>}
      {drafts.isSuccess && items.length === 0 && (
        <p className="text-sm text-gray-500">{t("inbox.empty")}</p>
      )}

      {config.data && (
        <div className="flex flex-col gap-3">
          {items.map((draft) => (
            <DraftCard
              key={draft.id}
              draft={draft}
              config={config.data}
              today={todayRome()}
              busy={busy}
              onEdit={(lines) => edit.mutateAsync({ id: draft.id, lines })}
              onApprove={() => approve.mutate(draft.id)}
              onReject={() => reject.mutate(draft.id)}
            />
          ))}
        </div>
      )}
    </section>
  );
}
