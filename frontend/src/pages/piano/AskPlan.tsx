import { type FormEvent, useId, useState } from "react";
import { useTranslation } from "react-i18next";

import { useAskPlan } from "./useAskPlan";
import { useRules } from "./useRules";

/**
 * Piano's "Chiedi al piano" (#170): a question to the plan agent, what it is reading while it
 * works, then its answer with the rules and plan sections it relied on. Numbers in the answer
 * were checked against the tools' results in code; an answer that failed the checks is withheld.
 */
export function AskPlan() {
  const { t } = useTranslation();
  const titleId = useId();
  const inputId = useId();
  const [question, setQuestion] = useState(() => t("piano.ask.suggestion"));
  const { pending, progress, answer, error, ask } = useAskPlan();
  const statuses = useRules().data?.rules ?? [];

  function submit(event: FormEvent) {
    event.preventDefault();
    if (question.trim()) void ask(question.trim());
  }

  const ruleName = (kind: string) => {
    const subject = statuses.find((r) => r.kind === kind)?.subject ?? "";
    return t(`piano.rules.kind.${kind}`, {
      subject,
      defaultValue: kind,
    }).trim();
  };

  return (
    <section className="mb-8" aria-labelledby={titleId}>
      <h2 id={titleId} className="mb-2 text-lg font-semibold">
        {t("piano.ask.title")}
      </h2>
      <form onSubmit={submit} className="mb-3 flex max-w-xl gap-2">
        <label htmlFor={inputId} className="sr-only">
          {t("piano.ask.label")}
        </label>
        <input
          id={inputId}
          className="flex-1 rounded border border-gray-300 px-2 py-1 text-sm"
          maxLength={500}
          value={question}
          onChange={(e) => setQuestion(e.target.value)}
        />
        <button
          type="submit"
          disabled={pending || !question.trim()}
          className="rounded border border-blue-700 px-3 py-1 text-sm text-blue-700 disabled:opacity-50"
        >
          {t("piano.ask.submit")}
        </button>
      </form>

      {pending && (
        <ul aria-live="polite" className="mb-3 text-sm text-gray-600">
          {progress.length === 0 && <li>{t("piano.ask.thinking")}</li>}
          {progress.map((tool, i) => (
            <li key={`${tool}-${String(i)}`}>
              {t(`piano.ask.progress.${tool}`, { defaultValue: tool })}
            </li>
          ))}
        </ul>
      )}

      {error && (
        <p role="alert" className="text-red-700">
          {t(error)}
        </p>
      )}

      {answer && (
        <article
          aria-label={t("piano.ask.answer")}
          className="max-w-2xl rounded border border-gray-200 p-3 text-sm"
        >
          {answer.verified ? (
            <p className="whitespace-pre-line">{answer.text}</p>
          ) : (
            <p className="text-amber-800">
              {t(`piano.ask.withheld.${answer.problem ?? "empty"}`)}
            </p>
          )}
          {answer.limit && (
            <p className="mt-2 text-xs text-amber-800">
              {t(`piano.ask.limit.${answer.limit}`)}
            </p>
          )}
          {(answer.rules?.length ?? 0) > 0 && (
            <p className="mt-2 border-t border-gray-100 pt-1 text-xs text-gray-600">
              {t("piano.ask.rules", {
                rules: (answer.rules ?? []).map(ruleName).join(", "),
              })}
            </p>
          )}
          {(answer.sections?.length ?? 0) > 0 && (
            <p className="text-xs text-gray-600">
              {t("piano.rules.section", {
                sections: (answer.sections ?? []).join(", §"),
              })}
            </p>
          )}
        </article>
      )}
    </section>
  );
}
