import { useId } from "react";
import { useTranslation } from "react-i18next";

import { Markdown } from "@/components/chat/Markdown";
import { Alert } from "@/components/ui/alert";
import { Card } from "@/components/ui/card";
import { EmptyState } from "@/components/ui/empty-state";
import { Skeleton } from "@/components/ui/skeleton";

import { formatDate } from "@/lib/format";

import { digestMarkdown } from "./digestMarkdown";
import { useDigest } from "./usePlan";

/** Piano's latest monthly digest (#172): the text that went out on Telegram, formatted (#245). */
export function DigestCard() {
  const { t } = useTranslation();
  const titleId = useId();
  const digest = useDigest();
  const d = digest.data;

  return (
    <section aria-labelledby={titleId}>
      <h2 id={titleId} className="sr-only">
        {t("piano.digest.title")}
      </h2>
      {digest.isError && <Alert tone="danger" className="mb-3">{t("piano.digest.error")}</Alert>}
      {digest.isPending && <Skeleton className="h-24" />}
      {digest.isSuccess && !d && <EmptyState title={t("piano.digest.none")} />}
      {d && (
        <Card as="article" className="max-w-2xl p-5 text-sm">
          <p className="mb-3 text-xs text-muted-foreground">
            {d.sent_at
              ? t("piano.digest.sent", { date: formatDate(d.sent_at.slice(0, 10)) })
              : t("piano.digest.notSent", { date: formatDate(d.built_at.slice(0, 10)) })}
          </p>
          <Markdown className="text-foreground">{digestMarkdown(d.text)}</Markdown>
        </Card>
      )}
    </section>
  );
}
