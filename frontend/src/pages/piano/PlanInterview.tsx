import { useId, useState } from "react";
import { Sparkles } from "lucide-react";
import { useTranslation } from "react-i18next";

import { Alert } from "@/components/ui/alert";
import { Button } from "@/components/ui/button";
import { ConfirmDialog } from "@/components/ui/dialog";
import { Textarea } from "@/components/ui/form";
import { Skeleton } from "@/components/ui/skeleton";

import { ApiError } from "@/pages/movimenti/useTransactions";

import { formatValue, suggestionText, valueParams } from "./interviewFormat";
import { useInterviewStep, usePlanInterview } from "./usePlanInterview";

/** Piano's plan interview (#196, ADR 0033): one question at a time, each with code's suggestion
 * and why; the model only reads the answer. It ends in the "Proposta di piano" card. */
export function PlanInterview({ onClose }: { onClose: () => void }) {
  const { t } = useTranslation();
  const titleId = useId();
  const answerId = useId();
  const interview = usePlanInterview();
  const step = useInterviewStep();
  const [text, setText] = useState("");
  const data = interview.data;
  const q = data?.question ?? null;
  const busy = step.isPending;
  const error =
    step.error instanceof ApiError
      ? step.error.key
      : step.error
        ? "error.domain"
        : null;

  const [restarting, setRestarting] = useState(false);
  const go = (s: Parameters<typeof step.mutate>[0]) =>
    step.mutate(s, { onSuccess: () => setText("") });

  return (
    <section
      className="mb-6 rounded-card border border-primary/30 bg-card p-5 shadow-card"
      aria-labelledby={titleId}
    >
      <div className="mb-3 flex items-center justify-between gap-2">
        <h2 id={titleId} className="flex items-center gap-2 text-base font-semibold tracking-tight">
          <Sparkles size={16} aria-hidden="true" className="text-primary" />
          {t("piano.interview.title")}
        </h2>
        <Button variant="ghost" size="sm" onClick={onClose}>
          {t("piano.interview.close")}
        </Button>
      </div>

      {interview.isPending && (
        <Skeleton className="h-24" />
      )}

      {data?.status === "none" && (
        <div>
          <p className="mb-3 text-sm text-muted-foreground">
            {t("piano.interview.intro")}
          </p>
          <Button disabled={busy} onClick={() => go({ action: "start" })}>
            {t("piano.interview.start")}
          </Button>
        </div>
      )}

      {data &&
        data.transcript.some(
          (turn) => turn.outcome !== "retry" && turn.outcome !== "back",
        ) && (
          <ol
            aria-label={t("piano.interview.answers")}
            className="mb-4 space-y-1 border-l-2 border-border pl-3 text-sm text-muted-foreground"
          >
            {data.transcript
              .filter(
                (turn) => turn.outcome !== "retry" && turn.outcome !== "back",
              )
              .map((turn, i) => (
                <li key={i}>
                  <span className="font-medium text-foreground">
                    {t(`piano.interview.q.${turn.question}.short`)}:
                  </span>{" "}
                  {turn.outcome === "skipped"
                    ? t("piano.interview.skipped")
                    : (turn.value ?? [])
                        .map((v) => formatValue(v, t))
                        .join(" · ")}
                </li>
              ))}
          </ol>
        )}

      {q && data && (
        <div>
          <p className="mb-1 text-xs font-medium uppercase tracking-wide text-primary">
            {t(`piano.interview.section.${q.section}`)} ·{" "}
            {t("piano.interview.progress", {
              n: data.answered + 1,
              total: data.total,
            })}
          </p>
          <p className="mb-3 text-base font-semibold">
            {t(`piano.interview.q.${q.id}.text`)}
          </p>
          {q.retry && (
            <Alert tone="danger" className="mb-3">
              {t(`piano.interview.retry.${q.retry.reason}`, valueParams(q.retry.params, t))}
            </Alert>
          )}
          {q.suggestion && (
            <div className="mb-3 rounded-control border border-border bg-muted/60 p-3 text-sm">
              <p>
                <span className="font-medium">
                  {t("piano.interview.suggestion")}:
                </span>{" "}
                {suggestionText(q, t)}
              </p>
              {q.why && (
                <p className="mt-1 text-muted-foreground">
                  {t(
                    `piano.interview.q.${q.id}.why.${q.why}`,
                    valueParams(q.why_params, t),
                  )}
                </p>
              )}
              <Button size="sm" className="mt-3" disabled={busy} onClick={() => go({ action: "accept" })}>
                {t("piano.interview.accept")}
              </Button>
            </div>
          )}
          <form
            onSubmit={(e) => {
              e.preventDefault();
              if (text.trim()) go({ action: "answer", text: text.trim() });
            }}
          >
            <label htmlFor={answerId} className="sr-only">
              {t("piano.interview.answer")}
            </label>
            <Textarea
              id={answerId}
              className="mb-2"
              rows={2}
              value={text}
              placeholder={t("piano.interview.placeholder")}
              onChange={(e) => setText(e.target.value)}
              disabled={busy}
            />
            <div className="flex flex-wrap gap-2">
              <Button type="submit" variant="secondary" size="sm" disabled={busy || !text.trim()}>
                {t("piano.interview.send")}
              </Button>
              {q.optional && (
                <Button variant="ghost" size="sm" disabled={busy} onClick={() => go({ action: "skip" })}>
                  {t("piano.interview.skip")}
                </Button>
              )}
              {data.answered > 0 && (
                <Button variant="ghost" size="sm" disabled={busy} onClick={() => go({ action: "back" })}>
                  {t("piano.interview.back")}
                </Button>
              )}
            </div>
          </form>
          {busy && (
            <p className="mt-2 text-sm text-muted-foreground">
              {t("piano.interview.reading")}
            </p>
          )}
        </div>
      )}

      {data?.status === "done" && (
        <Alert tone="success">{t("piano.interview.done")}</Alert>
      )}

      {error && (
        <Alert tone="danger" className="mt-3">
          {t(error)}
        </Alert>
      )}

      {data && data.status !== "none" && (
        <Button
          variant="ghost"
          size="sm"
          className="mt-3"
          disabled={busy}
          onClick={() => setRestarting(true)}
        >
          {t("piano.interview.restart")}
        </Button>
      )}
      <ConfirmDialog
        open={restarting}
        onOpenChange={setRestarting}
        message={t("piano.interview.restartConfirm")}
        confirmLabel={t("piano.interview.restart")}
        cancelLabel={t("ui.cancel")}
        onConfirm={() => {
          setRestarting(false);
          go({ action: "restart" });
        }}
      />

      <p className="mt-4 border-t border-border pt-3 text-xs text-muted-foreground">
        {t("piano.interview.disclaimer")}
      </p>
    </section>
  );
}
