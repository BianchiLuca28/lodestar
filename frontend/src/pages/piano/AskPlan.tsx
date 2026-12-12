import { type FormEvent, useId, useState } from "react";
import { useTranslation } from "react-i18next";

import { Alert } from "@/components/ui/alert";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/form";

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
    <section aria-labelledby={titleId}>
      <h2 id={titleId} className="sr-only">
        {t("piano.ask.title")}
      </h2>
      <form onSubmit={submit} className="mb-4 flex max-w-2xl gap-2">
        <label htmlFor={inputId} className="sr-only">
          {t("piano.ask.label")}
        </label>
        <Input
          id={inputId}
          className="flex-1"
          maxLength={500}
          value={question}
          onChange={(e) => setQuestion(e.target.value)}
        />
        <Button type="submit" disabled={pending || !question.trim()}>
          {t("piano.ask.submit")}
        </Button>
      </form>

      {pending && (
        <ul aria-live="polite" className="mb-3 text-sm text-muted-foreground">
          {progress.length === 0 && <li>{t("piano.ask.thinking")}</li>}
          {progress.map((tool, i) => (
            <li key={`${tool}-${String(i)}`}>
              {t(`piano.ask.progress.${tool}`, { defaultValue: tool })}
            </li>
          ))}
        </ul>
      )}

      {error && (
        <Alert tone="danger">{t(error)}</Alert>
      )}

      {answer && (
        <article
          aria-label={t("piano.ask.answer")}
          className="max-w-2xl rounded-card border border-border bg-card p-5 shadow-card text-sm"
        >
          {answer.verified ? (
            <p className="whitespace-pre-line">{answer.text}</p>
          ) : (
            <p className="text-warning">
              {t(`piano.ask.withheld.${answer.problem ?? "empty"}`)}
            </p>
          )}
          {answer.limit && (
            <p className="mt-2 text-xs text-warning">
              {t(`piano.ask.limit.${answer.limit}`)}
            </p>
          )}
          {(answer.rules?.length ?? 0) > 0 && (
            <p className="mt-2 border-t border-border pt-1 text-xs text-muted-foreground">
              {t("piano.ask.rules", {
                rules: (answer.rules ?? []).map(ruleName).join(", "),
              })}
            </p>
          )}
          {(answer.sections?.length ?? 0) > 0 && (
            <p className="text-xs text-muted-foreground">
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
