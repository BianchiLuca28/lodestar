import { type ReactNode, useId } from "react";
import { useTranslation } from "react-i18next";

import { formatDate } from "@/lib/format";

import { RejectDuplicates } from "./RejectDuplicates";
import { type Draft, hasDuplicate, isComplete, type PendingImport } from "./useDrafts";

/**
 * One bank import's drafts, together (issue #136): which file, account and day, how many are
 * left, and an "Approva tutte" for those that can go as they are. The server applies the same
 * rule and approves each in its own transaction. Its possible duplicates, which approval leaves
 * behind, are rejected together after a confirmation.
 */
export function BankImportGroup({
  bankImport,
  drafts,
  busy,
  onApproveAll,
  onRejectDuplicates,
  children,
}: {
  bankImport: PendingImport;
  drafts: Draft[];
  busy: boolean;
  onApproveAll: () => void;
  onRejectDuplicates: (ids: number[]) => void;
  children: ReactNode;
}) {
  const { t } = useTranslation();
  const titleId = useId();
  // As the backend's bulk approval decides: complete, no possible duplicate, no note to read.
  const ready = drafts.filter((d) => isComplete(d) && !hasDuplicate(d) && !d.review_note).length;
  const stay = drafts.length - ready;
  const categorising = drafts.filter((d) => d.categorising).length;
  const duplicates = drafts.filter(hasDuplicate).map((d) => d.id);

  return (
    <section
      aria-labelledby={titleId}
      className="flex flex-col gap-3 rounded border border-gray-300 bg-gray-50 p-3"
    >
      <header className="flex flex-wrap items-center justify-between gap-2">
        <div>
          <h2 id={titleId} className="text-sm font-semibold">
            {t("inbox.group.title", {
              file: bankImport.file_name,
              format: bankImport.format,
            })}
          </h2>
          <p className="text-xs text-gray-600">
            {bankImport.account} · {formatDate(bankImport.created_at.slice(0, 10))} ·{" "}
            {t("inbox.group.pending", { count: bankImport.pending })}
            {categorising > 0 && ` · ${t("inbox.group.categorising", { count: categorising })}`}
          </p>
        </div>
        <div className="flex items-center gap-2 text-xs text-gray-600">
          <RejectDuplicates count={duplicates.length} busy={busy}
            onReject={() => onRejectDuplicates(duplicates)} />
          {ready > 0 && (
            <>
              {stay > 0 && <span>{t("inbox.group.stay", { count: stay })}</span>}
              <button
                type="button"
                disabled={busy}
                onClick={onApproveAll}
                className="rounded bg-neutral-900 px-3 py-1.5 text-sm text-white disabled:opacity-50"
              >
                {t("inbox.approveAll", { count: ready })}
              </button>
            </>
          )}
        </div>
      </header>
      {children}
    </section>
  );
}
