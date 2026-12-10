import { useCallback } from "react";
import { useTranslation } from "react-i18next";
import { useSearchParams } from "react-router";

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
    <section>
      <div className="mb-4 flex items-center justify-between">
        <h1 className="text-2xl font-semibold">{t("nav.chat")}</h1>
        <button
          type="button"
          className="rounded bg-blue-700 px-3 py-2 text-sm text-white"
          onClick={() => {
            clear();
            open(null);
          }}
        >
          {t("chat.new")}
        </button>
      </div>
      <div className="flex flex-col gap-6 md:flex-row">
        <aside className="md:w-64 md:shrink-0">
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
