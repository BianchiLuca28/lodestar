import { useId } from "react";
import { useTranslation } from "react-i18next";

import { formatDate } from "@/lib/format";

import { type KnowledgeFileOut, useKnowledge } from "./useKnowledge";

/** What the chat will read (#185): each file of knowledge/, indexed or waiting, and why not. */
export function KnowledgeList() {
  const { t } = useTranslation();
  const titleId = useId();
  const knowledge = useKnowledge();
  const data = knowledge.data;

  function status(f: KnowledgeFileOut, ocr: boolean): string[] {
    if (f.indexed_at === null) return [t("chat.knowledge.pending")];
    if (f.error === "unreadable") return [t("chat.knowledge.unreadable")];
    if (f.error === "no_text") {
      return [ocr ? t("chat.knowledge.noText") : t("chat.knowledge.noTextNeedsOcr")];
    }
    const date = t("chat.knowledge.indexedAt", { date: formatDate(f.indexed_at.slice(0, 10)) });
    const parts = [t("chat.knowledge.chunks", { count: f.chunks }), date];
    if (f.pages !== null) parts.unshift(t("chat.knowledge.pages", { count: f.pages }));
    const lines = [parts.join(" · ")];
    if (f.pending) lines.push(t("chat.knowledge.changed"));
    if (f.unread_pages > 0) {
      lines.push(t("chat.knowledge.unreadPages", { count: f.unread_pages }));
    }
    return lines;
  }

  return (
    <section className="mt-6" aria-labelledby={titleId}>
      <h2 id={titleId} className="mb-1 text-lg font-semibold">
        {t("chat.knowledge.title")}
      </h2>
      <p className="mb-3 max-w-xl text-sm text-gray-600">{t("chat.knowledge.intro")}</p>
      {knowledge.isError && <p className="text-red-700">{t("chat.knowledge.error")}</p>}
      {knowledge.isPending && <p className="text-gray-500">{t("chat.loading")}</p>}
      {data && data.files.length === 0 && (
        <p className="text-gray-500">{t("chat.knowledge.empty")}</p>
      )}
      {data && data.files.length > 0 && (
        <ul aria-labelledby={titleId} className="max-w-xl divide-y divide-gray-200 text-sm">
          {data.files.map((f) => (
            <li key={f.path} className="py-2">
              <span className="font-medium text-gray-900">{f.path}</span>
              {status(f, data.ocr_available).map((line) => (
                <p key={line} className={f.error ? "text-red-700" : "text-gray-600"}>
                  {line}
                </p>
              ))}
            </li>
          ))}
        </ul>
      )}
    </section>
  );
}
