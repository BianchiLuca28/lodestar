import { useState } from "react";
import { Check, Pencil, X } from "lucide-react";
import { useTranslation } from "react-i18next";

import { Alert } from "@/components/ui/alert";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Card } from "@/components/ui/card";

import { type Direction, formatDate, formatMoney, formatSignedMoney } from "@/lib/format";
import { TransactionForm } from "@/pages/movimenti/TransactionForm";
import type { AppConfig, Transaction, TransactionInput } from "@/pages/movimenti/useTransactions";

import type { Draft, DraftLine, ReviewNote } from "./useDrafts";

function directionOf(line: DraftLine): Direction {
  if (line.from_account && line.to_account) return "transfer";
  return line.from_account ? "expense" : "income";
}

function accounts(line: DraftLine): string {
  if (line.from_account && line.to_account) return `${line.from_account} → ${line.to_account}`;
  return line.from_account ?? line.to_account ?? "";
}

function input(line: DraftLine): TransactionInput {
  // eslint-disable-next-line @typescript-eslint/no-unused-vars -- dropping the field
  const { possible_duplicates, ...rest } = line;
  return rest;
}

/** TransactionForm edits ledger lines; a draft line gets the fields a stored one would have. */
function asTransaction(line: DraftLine): Transaction {
  return {
    ...input(line),
    amount: String(line.amount),
    id: 0,
    direction: directionOf(line),
    source: "telegram",
    created_at: "",
  };
}

export function DraftCard({
  draft,
  config,
  today,
  busy,
  onEdit,
  onApprove,
  onReject,
  onRecordTrade,
}: {
  draft: Draft;
  config: AppConfig;
  today: string;
  busy: boolean;
  onEdit: (lines: TransactionInput[]) => Promise<unknown>;
  onApprove: () => void;
  onReject: () => void;
  onRecordTrade: () => void; // a trade proposal (#139): recorded with the trade form
}) {
  const { t } = useTranslation();
  // A note's values as the user reads them: money and dates in Italian, a check by its text.
  const noteText = (note: ReviewNote) => {
    const values: Record<string, string> = {};
    for (const [name, value] of Object.entries(note.params)) {
      if (["amount", "drafted", "total"].includes(name)) values[name] = formatMoney(value);
      else if (name === "date") values[name] = formatDate(value);
      else if (name === "error") values[name] = t(value);
      else values[name] = value;
    }
    return t(`inbox.review.${note.code}`, values);
  };
  const [editing, setEditing] = useState<number | null>(null);

  async function save(index: number, edited: TransactionInput) {
    await onEdit(draft.lines.map((l, i) => (i === index ? edited : input(l))));
    setEditing(null);
  }

  return (
    <Card as="article" className="p-5">
      <header className="mb-4 flex items-start justify-between gap-4">
        <blockquote className="border-l-2 border-primary/40 pl-3 text-sm text-foreground italic">
          &ldquo;{draft.origin_text ?? "—"}&rdquo;
        </blockquote>
        <div className="flex shrink-0 flex-col items-end gap-1.5">
          <span className="text-xs text-muted-foreground">
            {t(`inbox.source.${draft.source}`)} · {formatDate(draft.created_at.slice(0, 10))}
            {draft.version > 1 && ` · ${t("inbox.version", { version: draft.version })}`}
          </span>
          {draft.review_notes.length > 0 && (
            <Badge tone="warning">{t("inbox.reviewNote").replace(/:$/, "")}</Badge>
          )}
        </div>
      </header>

      {draft.has_photo && (
        <a
          href={`/api/drafts/${draft.id}/photo`}
          target="_blank"
          rel="noreferrer"
          className="mb-3 inline-block"
          title={t("inbox.openPhoto")}
        >
          <img
            src={`/api/drafts/${draft.id}/photo`}
            alt={t("inbox.receiptPhoto")}
            loading="lazy"
            className="h-32 rounded-control border border-border object-contain"
          />
        </a>
      )}

      {draft.photo_text && (
        <details className="mb-3 text-xs text-muted-foreground">
          <summary className="cursor-pointer hover:text-foreground">{t("inbox.photoText")}</summary>
          <pre className="mt-1.5 max-h-64 overflow-auto rounded-control bg-muted p-3 whitespace-pre-wrap">
            {draft.photo_text}
          </pre>
        </details>
      )}

      {draft.proposal && (
        <Alert tone="info" className="mb-3 text-xs">
          {t(`inbox.proposal.${draft.proposal.kind}Hint`)}
        </Alert>
      )}

      {draft.review_notes.length > 0 && (
        <Alert tone="warning" role="alert" className="mb-3 text-xs">
          {t("inbox.reviewNote")}{" "}
          {draft.review_notes.length === 1 ? (
            noteText(draft.review_notes[0] as ReviewNote)
          ) : (
            <ul className="list-disc pl-4">
              {draft.review_notes.map((note, i) => (
                <li key={i}>{noteText(note)}</li>
              ))}
            </ul>
          )}
        </Alert>
      )}

      <ul className="mb-4 divide-y divide-border">
        {draft.lines.map((line, index) =>
          editing === index ? (
            <li key={index} className="py-3">
              <TransactionForm
                config={config}
                initial={asTransaction(line)}
                today={today}
                onSubmit={(edited) => save(index, edited)}
                onCancel={() => setEditing(null)}
              />
            </li>
          ) : (
            <li key={index} className="flex flex-wrap items-center gap-x-3 gap-y-1 py-2.5 text-sm">
              <span className="w-24 text-muted-foreground tabular-nums">{formatDate(line.date)}</span>
              <span className="w-28 text-right font-semibold tabular-nums">
                {formatSignedMoney(String(line.amount), directionOf(line))}
              </span>
              <span className="w-48 truncate text-muted-foreground">{accounts(line)}</span>
              <span className="flex min-w-0 flex-1 items-center gap-1.5 truncate">
                {line.category === "" &&
                  (draft.categorising ? (
                    <Badge tone="info">{t("inbox.categorising")}</Badge>
                  ) : (
                    <Badge tone="warning">{t("inbox.chooseCategory")}</Badge>
                  ))}
                <span className="truncate">
                  {line.category}
                  {line.subcategory && ` · ${line.subcategory}`}
                  {line.note && <span className="text-muted-foreground"> — {line.note}</span>}
                </span>
              </span>
              {line.possible_duplicates.length > 0 && (
                <Badge
                  tone="warning"
                  title={t("inbox.duplicateOf", { ids: line.possible_duplicates.join(", ") })}
                >
                  {t("inbox.possibleDuplicate")}
                </Badge>
              )}
              <Button
                variant="ghost"
                size="icon"
                aria-label={t("inbox.editLine")}
                onClick={() => setEditing(index)}
              >
                <Pencil size={15} aria-hidden="true" />
              </Button>
            </li>
          ),
        )}
      </ul>

      <footer className="flex justify-end gap-2">
        <Button variant="secondary" aria-label={t("inbox.reject")} disabled={busy} onClick={onReject}>
          <X size={16} aria-hidden="true" />
          {t("inbox.reject")}
        </Button>
        {draft.proposal ? (
          <Button disabled={busy || editing !== null} onClick={onRecordTrade}>
            {t(`inbox.proposal.${draft.proposal.kind}`)}
          </Button>
        ) : (
          <Button aria-label={t("inbox.approve")} disabled={busy || editing !== null} onClick={onApprove}>
            <Check size={16} aria-hidden="true" />
            {t("inbox.approve")}
          </Button>
        )}
      </footer>
    </Card>
  );
}
