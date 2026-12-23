import { useState } from "react";
import { useTranslation } from "react-i18next";

import { AgentActivity, AgentTurn, Composer, DraftAnswer, UserMessage } from "@/components/chat/chat";
import { Markdown } from "@/components/chat/Markdown";
import { useStickToBottom } from "@/components/chat/useStickToBottom";
import { Logo } from "@/components/Logo";
import { Alert } from "@/components/ui/alert";
import { Button } from "@/components/ui/button";
import { Skeleton } from "@/components/ui/skeleton";

import { Citations } from "./Citations";
import { StepLog } from "./StepLog";
import type {
  ChatEvent,
  CitedRow,
  LedgerQuery,
  LiveTurn,
  PendingOut,
  Source,
  TurnOut,
} from "./useChat";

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
    <article aria-label={t("chat.answer")} className="text-sm leading-relaxed text-foreground">
      {/* the agent's steps first, as a chatbot shows its work above the answer (#239) */}
      {threadId && questionId && <StepLog threadId={threadId} questionId={questionId} />}
      {answer.verified ? (
        <Markdown>{answer.text ?? ""}</Markdown>
      ) : (
        <Alert tone="warning" role="status">
          {t(`piano.ask.withheld.${answer.problem ?? "empty"}`)}
        </Alert>
      )}
      {answer.limit && <p className="mt-2 text-xs text-warning">{t(`piano.ask.limit.${answer.limit}`)}</p>}
      {answer.verified && (
        <Citations
          sources={(answer.sources ?? []) as unknown as Source[]}
          transactions={(answer.transactions ?? []) as unknown as CitedRow[]}
          ledger={(answer.ledger ?? []) as unknown as LedgerQuery[]}
          rules={answer.rules ?? []}
          sections={answer.sections ?? []}
        />
      )}
    </article>
  );
}

/** A question with no answer (#256): stopped, cut off by a restart or an error. Riprova asks it again. */
function Interrupted({
  message,
  onRetry,
  failed = false,
}: {
  message: string;
  onRetry: (() => void) | null;
  failed?: boolean; // an error, not a Stop or a restart
}) {
  const { t } = useTranslation();
  return (
    <Alert tone={failed ? "danger" : "warning"}>
      <div className="flex flex-wrap items-center justify-between gap-2">
        <span>{message}</span>
        {onRetry && (
          <Button size="sm" variant="secondary" onClick={onRetry}>
            {t("chat.retry")}
          </Button>
        )}
      </div>
    </Alert>
  );
}

/** The thread's question still waiting for an answer, as the server keeps it (#256). */
function Pending({ pending, onRetry }: { pending: PendingOut; onRetry: () => void }) {
  const { t } = useTranslation();
  return (
    <li className="space-y-5">
      <UserMessage>{pending.question}</UserMessage>
      <AgentTurn>
        {pending.running ? (
          <AgentActivity steps={[]} waiting={t("chat.answering")} label={t("chat.progress.title")} pending />
        ) : (
          <Interrupted message={t("chat.interrupted")} onRetry={onRetry} />
        )}
      </AgentTurn>
    </li>
  );
}

/** The question being answered: what the agent reads, the draft as it streams, then the answer. */
function Live({ live, onRetry }: { live: LiveTurn; onRetry: (question: string) => void }) {
  const { t } = useTranslation();
  const error = live.error === "error.agentFailed" ? "chat.failed" : live.error;
  // Another question is still being answered: asking again now would get the same refusal.
  const retry = live.error === "error.chatBusy" ? null : () => onRetry(live.question);
  const steps = live.progress.map((tool) =>
    t([`chat.progress.${tool}`, `piano.ask.progress.${tool}`], { defaultValue: tool }),
  );
  return (
    <li className="space-y-5">
      <UserMessage>{live.question}</UserMessage>
      <AgentTurn>
        {(live.pending || steps.length > 0) && !live.answer && !live.stopped && (
          <AgentActivity
            steps={steps}
            waiting={t("chat.thinking")}
            label={t("chat.progress.title")}
            pending={live.pending}
          />
        )}
        {live.pending && live.draft && (
          <DraftAnswer checking={t("chat.checking")} label={t("chat.draft")}>
            {live.draft}
          </DraftAnswer>
        )}
        {live.stopped && <Interrupted message={t("chat.interrupted")} onRetry={retry} />}
        {error && <Interrupted message={t(error)} onRetry={retry} failed />}
        {live.answer && <Answer answer={live.answer} />}
      </AgentTurn>
    </li>
  );
}

/** One conversation, like a chatbot: the messages scroll, the message box stays at the bottom. */
export function Conversation({
  threadId,
  turns,
  loading,
  live,
  pendingTurn = null,
  onAsk,
  onStop,
}: {
  threadId: string | null;
  turns: TurnOut[];
  loading: boolean;
  live: LiveTurn | null;
  pendingTurn?: PendingOut | null;
  onAsk: (question: string) => void;
  onStop?: () => void;
}) {
  const { t } = useTranslation();
  const [question, setQuestion] = useState("");
  const pending = live?.pending ?? false;
  const empty = !loading && turns.length === 0 && !live;
  const scroller = useStickToBottom<HTMLDivElement>(
    `${String(turns.length)}-${live?.progress.length ?? 0}-${live?.draft?.length ?? 0}-${live?.answer ? 1 : 0}`,
  );

  function submit() {
    const text = question.trim();
    if (!text || pending) return;
    onAsk(text);
    setQuestion("");
  }

  return (
    <div className="flex min-h-0 min-w-0 flex-1 flex-col">
      <div ref={scroller} className="min-h-0 flex-1 overflow-y-auto">
        <div className="mx-auto w-full max-w-3xl px-1 py-4">
          {loading && !live && (
            <div className="space-y-4" role="status" aria-label={t("chat.loading")}>
              <Skeleton className="ml-auto h-10 w-2/3" />
              <Skeleton className="h-24" />
            </div>
          )}
          {empty && (
            <div className="flex flex-col items-center gap-3 py-16 text-center">
              <Logo size={44} />
              <p className="max-w-md text-sm text-muted-foreground">{t("chat.empty")}</p>
            </div>
          )}
          <ol className="space-y-8">
            {turns.map((turn, i) => (
              <li key={`${turn.asked_at}-${String(i)}`} className="space-y-5">
                <UserMessage>{turn.question}</UserMessage>
                <AgentTurn>
                  <Answer answer={turn} threadId={threadId} />
                </AgentTurn>
              </li>
            ))}
            {/* the live turn is the same question, followed more closely */}
            {pendingTurn && !live && <Pending pending={pendingTurn} onRetry={() => onAsk(pendingTurn.question)} />}
            {live && <Live live={live} onRetry={onAsk} />}
          </ol>
        </div>
      </div>
      <div className="mx-auto w-full max-w-3xl px-1 pt-2 pb-1">
        <Composer
          value={question}
          onChange={setQuestion}
          onSubmit={submit}
          disabled={pending}
          label={t("chat.label")}
          placeholder={t("chat.placeholder")}
          sendLabel={t("chat.send")}
          maxLength={1000}
          onStop={pending ? onStop : undefined}
          stopLabel={t("chat.stop")}
        />
      </div>
    </div>
  );
}
