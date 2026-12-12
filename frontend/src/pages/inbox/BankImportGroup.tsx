import { type ReactNode, useId } from "react";
import { useTranslation } from "react-i18next";

import { Button } from "@/components/ui/button";
import { formatDate } from "@/lib/format";

import { RejectDuplicates } from "./RejectDuplicates";
import { type Draft, hasDuplicate, heldBack, type PendingImport } from "./useDrafts";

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
  const ready = drafts.filter((d) => heldBack(d) === null).length;
  const stay = drafts.length - ready;
  const categorising = drafts.filter((d) => d.categorising).length;
  const duplicates = drafts.filter(hasDuplicate).map((d) => d.id);

  return (
    <section
      aria-labelledby={titleId}
      className="flex flex-col gap-3 rounded-card border border-border bg-muted/60 p-4"
    >
      <header className="flex flex-wrap items-center justify-between gap-3">
        <div>
          <h2 id={titleId} className="text-sm font-semibold">
            {t("inbox.group.title", {
              file: bankImport.file_name,
              format: bankImport.format,
            })}
          </h2>
          <p className="mt-0.5 text-xs text-muted-foreground">
            {bankImport.account} · {formatDate(bankImport.created_at.slice(0, 10))} ·{" "}
            {t("inbox.group.pending", { count: bankImport.pending })}
            {categorising > 0 && ` · ${t("inbox.group.categorising", { count: categorising })}`}
          </p>
        </div>
        <div className="flex items-center gap-2 text-xs text-muted-foreground">
          <RejectDuplicates
            count={duplicates.length}
            busy={busy}
            onReject={() => onRejectDuplicates(duplicates)}
          />
          {ready > 0 && (
            <>
              {stay > 0 && <span>{t("inbox.group.stay", { count: stay })}</span>}
              <Button size="sm" disabled={busy} onClick={onApproveAll}>
                {t("inbox.approveAll", { count: ready })}
              </Button>
            </>
          )}
        </div>
      </header>
      {children}
    </section>
  );
}
