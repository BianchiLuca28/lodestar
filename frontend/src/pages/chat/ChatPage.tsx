import { SquarePen } from "lucide-react";
import { useCallback } from "react";
import { useTranslation } from "react-i18next";
import { useSearchParams } from "react-router";

import { Button } from "@/components/ui/button";

import { Conversation } from "./Conversation";
import { KnowledgeList } from "./KnowledgeList";
import { ThreadList } from "./ThreadList";
import { useAsk, useThread } from "./useChat";

/**
 * Chat (design §8, #189): the conversations on the side, the open one in the middle. The open
 * conversation is in the URL (?thread=…); a new one starts with its first question.
 */
export function ChatPage() {
  const { t } = useTranslation();
  const [search, setSearch] = useSearchParams();
  const current = search.get("thread");
  const thread = useThread(current);

  const open = useCallback(
    (id: string | null, replace = false) =>
      setSearch(id ? { thread: id } : {}, { replace }),
    [setSearch],
  );
  const { live, ask, clear } = useAsk(useCallback((id: string) => open(id, true), [open]));

  const switchTo = (id: string | null) => {
    if (id === current) return;
    clear();
    open(id);
  };

  return (
    // A chatbot fills the window: the conversation scrolls, the message box stays in view.
    <section className="flex h-[calc(100dvh-6.5rem)] flex-col md:h-[calc(100dvh-3.5rem)]">
      <div className="mb-4 flex items-center justify-between gap-3">
        <h1 className="text-2xl font-bold">{t("nav.chat")}</h1>
        <Button
          onClick={() => {
            clear();
            open(null);
          }}
        >
          <SquarePen size={16} aria-hidden="true" />
          {t("chat.new")}
        </Button>
      </div>
      <div className="flex min-h-0 flex-1 flex-col gap-4 md:flex-row md:gap-6">
        <aside className="flex max-h-48 shrink-0 flex-col gap-4 overflow-y-auto md:max-h-none md:w-64">
          <ThreadList
            current={current}
            onOpen={switchTo}
            onDeleted={(id) => {
              if (id === current) switchTo(null);
            }}
          />
          <KnowledgeList />
        </aside>
        <Conversation
          threadId={current}
          turns={current ? (thread.data?.turns ?? []) : []}
          loading={current !== null && thread.isPending}
          live={live}
          onAsk={(question) => void ask(question, current)}
        />
      </div>
    </section>
  );
}
