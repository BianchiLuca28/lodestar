import { useTranslation } from "react-i18next";

import { KnowledgeList } from "./KnowledgeList";

/** Chat (design §8): until the chat itself lands (#189), what it will read. */
export function ChatPage() {
  const { t } = useTranslation();
  return (
    <section>
      <h1 className="text-2xl font-semibold">{t("nav.chat")}</h1>
      <p className="mt-2 text-neutral-500">{t("chat.comingSoon")}</p>
      <KnowledgeList />
    </section>
  );
}
