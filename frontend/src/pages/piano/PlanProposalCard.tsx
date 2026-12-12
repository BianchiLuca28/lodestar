import { useId, useState } from "react";
import { useTranslation } from "react-i18next";

import { Alert } from "@/components/ui/alert";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";

import { formatDate, formatMoney } from "@/lib/format";
import { ApiError } from "@/pages/movimenti/useTransactions";

import { type Applied, useDecideProposal, usePlanProposal } from "./usePlanProposal";

/** A unified diff, its added and removed lines coloured. */
function Diff({ text }: { text: string }) {
  return (
    <pre className="mt-2 max-h-96 overflow-auto rounded-control border border-border bg-muted/60 p-3 font-mono text-xs leading-5">
      {text.split("\n").map((line, i) => {
        const tone = line.startsWith("+++") || line.startsWith("---")
          ? "text-muted-foreground"
          : line.startsWith("+")
            ? "bg-success/10 text-success"
            : line.startsWith("-")
              ? "bg-danger/10 text-danger"
              : line.startsWith("@@")
                ? "text-primary"
                : "text-muted-foreground";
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
      <Alert tone="success" className="mb-6">
        <p>{t("piano.proposal.applied", { files: applied.written.join(", ") || "—" })}</p>
        {applied.planned_added.length > 0 && (
          <p>{t("piano.proposal.plannedAdded", { names: applied.planned_added.join(", ") })}</p>
        )}
      </Alert>
    );
  if (!p) return null;
  const changed = p.files.filter((f) => f.changed);
  const error = decide.error instanceof ApiError ? decide.error.key : decide.error && "error.domain";

  return (
    <section
      className="mb-6 rounded-card border border-warning/40 bg-card p-5 shadow-card"
      aria-labelledby={titleId}
    >
      <h2 id={titleId} className="mb-1 text-base font-semibold tracking-tight">
        {t("piano.proposal.title")}
      </h2>
      <p className="mb-2 text-sm text-muted-foreground">
        {t("piano.proposal.intro", { date: formatDate(p.created_at.slice(0, 10)) })}{" "}
        {p.spending_from_ledger
          ? t("piano.proposal.spendingLedger", { amount: formatMoney(p.spending) })
          : t("piano.proposal.spendingEstimate", { amount: formatMoney(p.spending) })}
      </p>
      {p.problems.length > 0 && (
        <Alert tone="danger" className="mb-3">
          <p className="font-medium">{t("piano.proposal.problems")}</p>
          <ul className="list-disc pl-5">
            {p.problems.map((problem) => (
              <li key={problem}>{problem}</li>
            ))}
          </ul>
        </Alert>
      )}
      <ul aria-label={t("piano.proposal.files")} className="mb-4 divide-y divide-border rounded-control border border-border text-sm">
        {p.files.map((file) => (
          <li key={file.name} className="px-3 py-2">
            {file.changed ? (
              <details>
                <summary className="cursor-pointer">
                  <code className="font-mono">{file.name}</code>{" "}
                  <Badge tone="warning">{t("piano.proposal.changed")}</Badge>
                </summary>
                <Diff text={file.diff} />
              </details>
            ) : (
              <span className="text-muted-foreground">
                <code className="font-mono">{file.name}</code>{" "}
                <Badge tone="neutral">{t("piano.proposal.unchanged")}</Badge>
              </span>
            )}
          </li>
        ))}
      </ul>
      {error && (
        <Alert tone="danger" className="mb-3">
          {t(error)}
        </Alert>
      )}
      <div className="flex gap-2">
        <Button
          disabled={decide.isPending || p.problems.length > 0 || changed.length === 0}
          onClick={() =>
            decide.mutate("apply", { onSuccess: (out) => out && setApplied(out) })
          }
        >
          {t("piano.proposal.apply")}
        </Button>
        <Button variant="secondary" disabled={decide.isPending} onClick={() => decide.mutate("discard")}>
          {t("piano.proposal.discard")}
        </Button>
      </div>
    </section>
  );
}
