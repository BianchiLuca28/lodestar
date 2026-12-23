import { useId } from "react";
import { BookOpen, FileText } from "lucide-react";
import { useTranslation } from "react-i18next";

import { Alert } from "@/components/ui/alert";
import { Skeleton } from "@/components/ui/skeleton";

import { formatDate, formatDateTime } from "@/lib/format";

import { type KnowledgeFileOut, useKnowledge } from "./useKnowledge";

/** What the chat will read (#185): each file of knowledge/, indexed or waiting, and why not. */
export function KnowledgeList() {
  const { t } = useTranslation();
  const titleId = useId();
  const knowledge = useKnowledge();
  const data = knowledge.data;

  function status(f: KnowledgeFileOut, ocr: boolean): string[] {
    if (f.indexed_at === null) return [t("chat.knowledge.pending")];
    if (f.error === "failed") {
      const lines = [t("chat.knowledge.failed")];
      if (f.failure) lines.push(f.failure);
      if (f.retry_at) lines.push(t("chat.knowledge.retryAt", { time: formatDateTime(f.retry_at) }));
      return lines;
    }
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
    <section aria-labelledby={titleId} className="rounded-card border border-border bg-card p-3 shadow-card">
      <h2 id={titleId} className="mb-1 flex items-center gap-1.5 text-sm font-semibold">
        <BookOpen size={14} aria-hidden="true" className="text-primary" />
        {t("chat.knowledge.title")}
      </h2>
      <p className="mb-2 text-xs text-muted-foreground">{t("chat.knowledge.intro")}</p>
      {knowledge.isError && <Alert tone="danger" className="mb-3">{t("chat.knowledge.error")}</Alert>}
      {knowledge.isPending && <Skeleton className="h-12" />}
      {data && data.files.length === 0 && (
        <p className="text-xs text-muted-foreground">{t("chat.knowledge.empty")}</p>
      )}
      {data && data.files.length > 0 && (
        <ul aria-labelledby={titleId} className="divide-y divide-border text-xs">
          {data.files.map((f) => (
            <li key={f.path} className="py-2">
              <span className="flex items-center gap-1.5 font-medium break-all text-foreground">
                <FileText size={12} aria-hidden="true" className="shrink-0 text-muted-foreground" />
                {f.path}
              </span>
              {status(f, data.ocr_available).map((line) => (
                <p key={line} className={f.error ? "text-danger" : "text-muted-foreground"}>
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
