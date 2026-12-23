import { useId, useState } from "react";
import { useTranslation } from "react-i18next";

import { Alert } from "@/components/ui/alert";
import { Markdown } from "@/components/chat/Markdown";
import { AgentActivity, AgentTurn, Composer, UserMessage } from "@/components/chat/chat";
import { Logo } from "@/components/Logo";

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
  const [question, setQuestion] = useState(() => t("piano.ask.suggestion"));
  const [asked, setAsked] = useState<string | null>(null);
  const { pending, progress, answer, error, stopped, ask, stop } = useAskPlan();
  const statuses = useRules().data?.rules ?? [];

  function submit() {
    const text = question.trim();
    if (!text) return;
    setAsked(text);
    setQuestion("");
    void ask(text);
  }

  const ruleName = (kind: string) => {
    const subject = statuses.find((r) => r.kind === kind)?.subject ?? "";
    return t(`piano.rules.kind.${kind}`, {
      subject,
      defaultValue: kind,
    }).trim();
  };

  // The same chatbot look as Chat (#225): the question as a bubble, the agent's steps and its
  // answer next to the star, the message box at the bottom.
  return (
    <section
      aria-labelledby={titleId}
      className="flex flex-col rounded-card border border-border bg-card shadow-card"
    >
      <h2 id={titleId} className="sr-only">
        {t("piano.ask.title")}
      </h2>
      <div className="min-h-64 space-y-5 p-5">
        {asked === null && (
          <div className="flex flex-col items-center gap-3 py-8 text-center">
            <Logo size={40} />
            <p className="max-w-md text-sm text-muted-foreground">{t("piano.ask.intro")}</p>
          </div>
        )}
        {asked !== null && <UserMessage>{asked}</UserMessage>}
        {asked !== null && (
          <AgentTurn>
            {pending && (
              <AgentActivity
                steps={progress.map((tool) => t(`piano.ask.progress.${tool}`, { defaultValue: tool }))}
                waiting={t("piano.ask.thinking")}
                label={t("piano.ask.working")}
              />
            )}
            {stopped && <Alert tone="warning" role="status">{t("chat.interrupted")}</Alert>}
            {error && <Alert tone="danger">{t(error)}</Alert>}
            {answer && (
              <article aria-label={t("piano.ask.answer")} className="text-sm leading-relaxed text-foreground">
                {answer.verified ? (
                  <Markdown>{answer.text ?? ""}</Markdown>
                ) : (
                  <Alert tone="warning">{t(`piano.ask.withheld.${answer.problem ?? "empty"}`)}</Alert>
                )}
                {answer.limit && (
                  <p className="mt-2 text-xs text-warning">{t(`piano.ask.limit.${answer.limit}`)}</p>
                )}
                {((answer.rules?.length ?? 0) > 0 || (answer.sections?.length ?? 0) > 0) && (
                  <div className="mt-3 flex flex-wrap gap-1.5 border-t border-border pt-3 text-xs text-muted-foreground">
                    {(answer.rules?.length ?? 0) > 0 && (
                      <span className="rounded-full border border-border px-2.5 py-0.5">
                        {t("piano.ask.rules", { rules: (answer.rules ?? []).map(ruleName).join(", ") })}
                      </span>
                    )}
                    {(answer.sections?.length ?? 0) > 0 && (
                      <span className="rounded-full border border-border px-2.5 py-0.5">
                        {t("piano.rules.section", { sections: (answer.sections ?? []).join(", §") })}
                      </span>
                    )}
                  </div>
                )}
              </article>
            )}
          </AgentTurn>
        )}
      </div>
      <div className="border-t border-border p-3">
        <Composer
          value={question}
          onChange={setQuestion}
          onSubmit={submit}
          disabled={pending}
          label={t("piano.ask.label")}
          placeholder={t("piano.ask.suggestion")}
          sendLabel={t("piano.ask.submit")}
          maxLength={500}
          onStop={pending ? stop : undefined}
          stopLabel={t("chat.stop")}
        />
      </div>
    </section>
  );
}
