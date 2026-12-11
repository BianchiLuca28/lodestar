import { useState } from "react";
import { useTranslation } from "react-i18next";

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
    <article className="rounded border border-gray-200 p-4">
      <header className="mb-3 flex items-baseline justify-between gap-4">
        <blockquote className="text-sm text-gray-800 italic">
          &ldquo;{draft.origin_text ?? "—"}&rdquo;
        </blockquote>
        <span className="shrink-0 text-xs text-gray-500">
          {t(`inbox.source.${draft.source}`)} · {formatDate(draft.created_at.slice(0, 10))}
          {draft.version > 1 && ` · ${t("inbox.version", { version: draft.version })}`}
        </span>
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
            className="h-32 rounded border border-gray-200 object-contain"
          />
        </a>
      )}

      {draft.photo_text && (
        <details className="mb-3 text-xs text-gray-600">
          <summary className="cursor-pointer">{t("inbox.photoText")}</summary>
          <pre className="mt-1 max-h-64 overflow-auto rounded bg-gray-50 p-2 whitespace-pre-wrap">
            {draft.photo_text}
          </pre>
        </details>
      )}

      {draft.proposal && (
        <p className="mb-3 rounded bg-sky-50 p-2 text-xs text-sky-900">
          {t(`inbox.proposal.${draft.proposal.kind}Hint`)}
        </p>
      )}

      {draft.review_notes.length > 0 && (
        <div role="alert" className="mb-3 rounded bg-amber-50 p-2 text-xs text-amber-900">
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
        </div>
      )}

      <ul className="mb-3 divide-y divide-gray-100">
        {draft.lines.map((line, index) =>
          editing === index ? (
            <li key={index} className="py-2">
              <TransactionForm
                config={config}
                initial={asTransaction(line)}
                today={today}
                onSubmit={(edited) => save(index, edited)}
                onCancel={() => setEditing(null)}
              />
            </li>
          ) : (
            <li key={index} className="flex items-center gap-3 py-2 text-sm">
              <span className="w-24">{formatDate(line.date)}</span>
              <span className="w-28 text-right tabular-nums">
                {formatSignedMoney(String(line.amount), directionOf(line))}
              </span>
              <span className="w-48 truncate">{accounts(line)}</span>
              <span className="flex-1 truncate">
                {line.category === "" &&
                  (draft.categorising ? (
                    <span className="mr-1 rounded bg-sky-100 px-2 py-0.5 text-xs text-sky-800">
                      {t("inbox.categorising")}
                    </span>
                  ) : (
                    <span className="mr-1 rounded bg-amber-100 px-2 py-0.5 text-xs text-amber-800">
                      {t("inbox.chooseCategory")}
                    </span>
                  ))}
                {line.category}
                {line.subcategory && ` · ${line.subcategory}`}
                {line.note && <span className="text-gray-500"> — {line.note}</span>}
              </span>
              {line.possible_duplicates.length > 0 && (
                <span
                  className="rounded bg-amber-100 px-2 py-0.5 text-xs text-amber-800"
                  title={t("inbox.duplicateOf", { ids: line.possible_duplicates.join(", ") })}
                >
                  {t("inbox.possibleDuplicate")}
                </span>
              )}
              <button
                type="button"
                aria-label={t("inbox.editLine")}
                className="text-gray-500 hover:text-gray-900"
                onClick={() => setEditing(index)}
              >
                ✏️
              </button>
            </li>
          ),
        )}
      </ul>

      <footer className="flex justify-end gap-2">
        <button
          type="button"
          aria-label={t("inbox.reject")}
          disabled={busy}
          className="rounded border border-gray-300 px-3 py-1 text-sm hover:bg-gray-50"
          onClick={onReject}
        >
          ❌ {t("inbox.reject")}
        </button>
        {draft.proposal ? (
          <button
            type="button"
            disabled={busy || editing !== null}
            className="rounded bg-neutral-900 px-3 py-1 text-sm text-white disabled:opacity-50"
            onClick={onRecordTrade}
          >
            {t(`inbox.proposal.${draft.proposal.kind}`)}
          </button>
        ) : (
          <button
            type="button"
            aria-label={t("inbox.approve")}
            disabled={busy || editing !== null}
            className="rounded bg-neutral-900 px-3 py-1 text-sm text-white disabled:opacity-50"
            onClick={onApprove}
          >
            ✅ {t("inbox.approve")}
          </button>
        )}
      </footer>
    </article>
  );
}
