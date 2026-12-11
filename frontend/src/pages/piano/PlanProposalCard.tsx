import { useId, useState } from "react";
import { useTranslation } from "react-i18next";

import { formatDate, formatMoney } from "@/lib/format";
import { ApiError } from "@/pages/movimenti/useTransactions";

import {
  type Applied,
  useDecideProposal,
  usePlanProposal,
} from "./usePlanProposal";

/** A unified diff, its added and removed lines coloured. */
function Diff({ text }: { text: string }) {
  return (
    <pre className="max-h-96 overflow-auto rounded bg-gray-50 p-2 text-xs leading-5">
      {text.split("\n").map((line, i) => {
        const tone =
          line.startsWith("+++") || line.startsWith("---")
            ? "text-gray-500"
            : line.startsWith("+")
              ? "bg-green-50 text-green-800"
              : line.startsWith("-")
                ? "bg-red-50 text-red-800"
                : line.startsWith("@@")
                  ? "text-blue-700"
                  : "text-gray-700";
        return (
          <span key={i} className={`block ${tone}`}>
            {line || " "}
          </span>
        );
      })}
    </pre>
  );
}

/** Piano's plan proposal (#195, ADR 0032): what the new plan would write, file by file, and
 * "Applica" or "Scarta". Shown only while a proposal is pending. */
export function PlanProposalCard() {
  const { t } = useTranslation();
  const titleId = useId();
  const proposal = usePlanProposal();
  const decide = useDecideProposal();
  const [applied, setApplied] = useState<Applied | null>(null);
  const p = proposal.data;

  if (applied)
    return (
      <section
        className="mb-8 rounded border border-green-300 bg-green-50 p-3 text-sm"
        role="status"
      >
        <p>
          {t("piano.proposal.applied", {
            files: applied.written.join(", ") || "—",
          })}
        </p>
        {applied.planned_added.length > 0 && (
          <p>
            {t("piano.proposal.plannedAdded", {
              names: applied.planned_added.join(", "),
            })}
          </p>
        )}
      </section>
    );
  if (!p) return null;
  const changed = p.files.filter((f) => f.changed);
  const error =
    decide.error instanceof ApiError
      ? decide.error.key
      : decide.error && "error.domain";

  return (
    <section
      className="mb-8 rounded border border-amber-300 bg-amber-50 p-3"
      aria-labelledby={titleId}
    >
      <h2 id={titleId} className="mb-1 text-lg font-semibold">
        {t("piano.proposal.title")}
      </h2>
      <p className="mb-2 text-sm text-gray-700">
        {t("piano.proposal.intro", {
          date: formatDate(p.created_at.slice(0, 10)),
        })}{" "}
        {p.spending_from_ledger
          ? t("piano.proposal.spendingLedger", {
              amount: formatMoney(p.spending),
            })
          : t("piano.proposal.spendingEstimate", {
              amount: formatMoney(p.spending),
            })}
      </p>
      {p.problems.length > 0 && (
        <div className="mb-2 text-sm text-red-800" role="alert">
          <p className="font-medium">{t("piano.proposal.problems")}</p>
          <ul className="list-disc pl-5">
            {p.problems.map((problem) => (
              <li key={problem}>{problem}</li>
            ))}
          </ul>
        </div>
      )}
      <ul
        aria-label={t("piano.proposal.files")}
        className="mb-3 space-y-1 text-sm"
      >
        {p.files.map((file) => (
          <li key={file.name}>
            {file.changed ? (
              <details>
                <summary className="cursor-pointer">
                  <code>{file.name}</code> · {t("piano.proposal.changed")}
                </summary>
                <Diff text={file.diff} />
              </details>
            ) : (
              <span className="text-gray-500">
                <code>{file.name}</code> · {t("piano.proposal.unchanged")}
              </span>
            )}
          </li>
        ))}
      </ul>
      {error && (
        <p className="mb-2 text-sm text-red-800" role="alert">
          {t(error)}
        </p>
      )}
      <div className="flex gap-2">
        <button
          type="button"
          className="rounded bg-blue-700 px-3 py-2 text-sm text-white disabled:opacity-50"
          disabled={
            decide.isPending || p.problems.length > 0 || changed.length === 0
          }
          onClick={() =>
            decide.mutate("apply", {
              onSuccess: (out) => out && setApplied(out),
            })
          }
        >
          {t("piano.proposal.apply")}
        </button>
        <button
          type="button"
          className="rounded border border-gray-300 px-3 py-2 text-sm"
          disabled={decide.isPending}
          onClick={() => decide.mutate("discard")}
        >
          {t("piano.proposal.discard")}
        </button>
      </div>
    </section>
  );
}
