import { useId, useState } from "react";
import { useTranslation } from "react-i18next";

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

  const go = (s: Parameters<typeof step.mutate>[0]) =>
    step.mutate(s, { onSuccess: () => setText("") });

  return (
    <section
      className="mb-8 rounded border border-blue-200 bg-blue-50 p-4"
      aria-labelledby={titleId}
    >
      <div className="mb-2 flex items-center justify-between">
        <h2 id={titleId} className="text-lg font-semibold">
          {t("piano.interview.title")}
        </h2>
        <button
          type="button"
          className="text-sm text-gray-600 underline"
          onClick={onClose}
        >
          {t("piano.interview.close")}
        </button>
      </div>

      {interview.isPending && (
        <p className="text-gray-500">{t("piano.loading")}</p>
      )}

      {data?.status === "none" && (
        <div>
          <p className="mb-3 text-sm text-gray-700">
            {t("piano.interview.intro")}
          </p>
          <button
            type="button"
            className="rounded bg-blue-700 px-3 py-2 text-sm text-white disabled:opacity-50"
            disabled={busy}
            onClick={() => go({ action: "start" })}
          >
            {t("piano.interview.start")}
          </button>
        </div>
      )}

      {data &&
        data.transcript.some(
          (turn) => turn.outcome !== "retry" && turn.outcome !== "back",
        ) && (
          <ol
            aria-label={t("piano.interview.answers")}
            className="mb-3 space-y-1 text-sm text-gray-600"
          >
            {data.transcript
              .filter(
                (turn) => turn.outcome !== "retry" && turn.outcome !== "back",
              )
              .map((turn, i) => (
                <li key={i}>
                  <span className="text-gray-500">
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
          <p className="mb-1 text-xs uppercase tracking-wide text-gray-500">
            {t(`piano.interview.section.${q.section}`)} ·{" "}
            {t("piano.interview.progress", {
              n: data.answered + 1,
              total: data.total,
            })}
          </p>
          <p className="mb-2 font-medium">
            {t(`piano.interview.q.${q.id}.text`)}
          </p>
          {q.retry && (
            <p className="mb-2 text-sm text-red-800" role="alert">
              {t(
                `piano.interview.retry.${q.retry.reason}`,
                valueParams(q.retry.params, t),
              )}
            </p>
          )}
          {q.suggestion && (
            <div className="mb-3 rounded border border-gray-200 bg-white p-2 text-sm">
              <p>
                <span className="font-medium">
                  {t("piano.interview.suggestion")}:
                </span>{" "}
                {suggestionText(q, t)}
              </p>
              {q.why && (
                <p className="text-gray-600">
                  {t(
                    `piano.interview.q.${q.id}.why.${q.why}`,
                    valueParams(q.why_params, t),
                  )}
                </p>
              )}
              <button
                type="button"
                className="mt-2 rounded bg-blue-700 px-3 py-1 text-sm text-white disabled:opacity-50"
                disabled={busy}
                onClick={() => go({ action: "accept" })}
              >
                {t("piano.interview.accept")}
              </button>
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
            <textarea
              id={answerId}
              className="mb-2 w-full rounded border border-gray-300 p-2 text-sm"
              rows={2}
              value={text}
              placeholder={t("piano.interview.placeholder")}
              onChange={(e) => setText(e.target.value)}
              disabled={busy}
            />
            <div className="flex flex-wrap gap-2">
              <button
                type="submit"
                className="rounded border border-blue-700 px-3 py-1 text-sm text-blue-800 disabled:opacity-50"
                disabled={busy || !text.trim()}
              >
                {t("piano.interview.send")}
              </button>
              {q.optional && (
                <button
                  type="button"
                  className="rounded border border-gray-300 px-3 py-1 text-sm"
                  disabled={busy}
                  onClick={() => go({ action: "skip" })}
                >
                  {t("piano.interview.skip")}
                </button>
              )}
              {data.answered > 0 && (
                <button
                  type="button"
                  className="rounded border border-gray-300 px-3 py-1 text-sm"
                  disabled={busy}
                  onClick={() => go({ action: "back" })}
                >
                  {t("piano.interview.back")}
                </button>
              )}
            </div>
          </form>
          {busy && (
            <p className="mt-2 text-sm text-gray-500">
              {t("piano.interview.reading")}
            </p>
          )}
        </div>
      )}

      {data?.status === "done" && (
        <p className="text-sm text-gray-800" role="status">
          {t("piano.interview.done")}
        </p>
      )}

      {error && (
        <p className="mt-2 text-sm text-red-800" role="alert">
          {t(error)}
        </p>
      )}

      {data && data.status !== "none" && (
        <button
          type="button"
          className="mt-3 text-sm text-gray-600 underline disabled:opacity-50"
          disabled={busy}
          onClick={() => {
            if (window.confirm(t("piano.interview.restartConfirm")))
              go({ action: "restart" });
          }}
        >
          {t("piano.interview.restart")}
        </button>
      )}

      <p className="mt-3 border-t border-blue-200 pt-2 text-xs text-gray-600">
        {t("piano.interview.disclaimer")}
      </p>
    </section>
  );
}
