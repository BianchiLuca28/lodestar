import { type FormEvent, useId, useState } from "react";
import { useTranslation } from "react-i18next";

import { Citations } from "./Citations";
import { StepLog } from "./StepLog";
import type { ChatEvent, CitedRow, LedgerQuery, LiveTurn, Source, TurnOut } from "./useChat";

/** The checked answer, or why it was withheld (as on Piano), with what it cites. */
function Answer({
  answer,
  threadId = null,
}: {
  answer: TurnOut | ChatEvent;
  threadId?: string | null;
}) {
  const questionId: string | null = "asked_at" in answer ? (answer.question_id ?? null) : null;
  const { t } = useTranslation();
  return (
    <article aria-label={t("chat.answer")} className="rounded border border-gray-200 p-3 text-sm">
      {answer.verified ? (
        <p className="whitespace-pre-line">{answer.text}</p>
      ) : (
        <p className="text-amber-800">{t(`piano.ask.withheld.${answer.problem ?? "empty"}`)}</p>
      )}
      {answer.limit && (
        <p className="mt-2 text-xs text-amber-800">{t(`piano.ask.limit.${answer.limit}`)}</p>
      )}
      {answer.verified && (
        <Citations
          sources={(answer.sources ?? []) as unknown as Source[]}
          transactions={(answer.transactions ?? []) as unknown as CitedRow[]}
          ledger={(answer.ledger ?? []) as unknown as LedgerQuery[]}
          rules={answer.rules ?? []}
          sections={answer.sections ?? []}
        />
      )}
      {threadId && questionId && <StepLog threadId={threadId} questionId={questionId} />}
    </article>
  );
}

function Question({ text }: { text: string }) {
  return (
    <p className="ml-auto max-w-[80%] rounded bg-blue-50 px-3 py-2 text-sm whitespace-pre-line">
      {text}
    </p>
  );
}

/** The question being answered: what the agent reads, the draft as it streams, then the answer. */
function Live({ live }: { live: LiveTurn }) {
  const { t } = useTranslation();
  const error = live.error === "error.agentFailed" ? "chat.failed" : live.error;
  return (
    <li className="space-y-2">
      <Question text={live.question} />
      {live.pending && (
        <ul aria-live="polite" aria-label={t("chat.progress.title")} className="text-sm text-gray-600">
          {live.progress.length === 0 && <li>{t("chat.thinking")}</li>}
          {live.progress.map((tool, i) => (
            <li key={`${tool}-${String(i)}`}>
              {t([`chat.progress.${tool}`, `piano.ask.progress.${tool}`], { defaultValue: tool })}
            </li>
          ))}
        </ul>
      )}
      {live.pending && live.draft && (
        <div aria-label={t("chat.draft")} className="rounded border border-dashed border-gray-300 p-3 text-sm text-gray-400">
          <p className="mb-1 text-xs italic">{t("chat.checking")}</p>
          <p className="whitespace-pre-line">{live.draft}</p>
        </div>
      )}
      {error && (
        <p role="alert" className="text-sm text-red-700">
          {t(error)}
        </p>
      )}
      {live.answer && <Answer answer={live.answer} />}
    </li>
  );
}

/** One conversation: its turns, the one being answered, and the question box. */
export function Conversation({
  threadId,
  turns,
  loading,
  live,
  onAsk,
}: {
  threadId: string | null;
  turns: TurnOut[];
  loading: boolean;
  live: LiveTurn | null;
  onAsk: (question: string) => void;
}) {
  const { t } = useTranslation();
  const inputId = useId();
  const [question, setQuestion] = useState("");
  const pending = live?.pending ?? false;

  function submit(event: FormEvent) {
    event.preventDefault();
    const text = question.trim();
    if (!text || pending) return;
    onAsk(text);
    setQuestion("");
  }

  return (
    <div className="flex min-w-0 flex-1 flex-col gap-4">
      {loading && !live && <p className="text-sm text-gray-500">{t("chat.loading")}</p>}
      {!loading && turns.length === 0 && !live && (
        <p className="text-sm text-gray-500">{t("chat.empty")}</p>
      )}
      <ol className="space-y-4">
        {turns.map((turn, i) => (
          <li key={`${turn.asked_at}-${String(i)}`} className="space-y-2">
            <Question text={turn.question} />
            <Answer answer={turn} threadId={threadId} />
          </li>
        ))}
        {live && <Live live={live} />}
      </ol>
      <form onSubmit={submit} className="flex gap-2">
        <label htmlFor={inputId} className="sr-only">
          {t("chat.label")}
        </label>
        <textarea
          id={inputId}
          rows={2}
          maxLength={1000}
          placeholder={t("chat.placeholder")}
          className="flex-1 rounded border border-gray-300 px-2 py-1 text-sm"
          value={question}
          onChange={(e) => setQuestion(e.target.value)}
          onKeyDown={(e) => {
            if (e.key === "Enter" && !e.shiftKey) submit(e);
          }}
        />
        <button
          type="submit"
          disabled={pending || !question.trim()}
          className="self-end rounded border border-blue-700 px-3 py-1 text-sm text-blue-700 disabled:opacity-50"
        >
          {t("chat.send")}
        </button>
      </form>
    </div>
  );
}
