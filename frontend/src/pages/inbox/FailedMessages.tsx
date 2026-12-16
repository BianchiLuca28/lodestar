import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useTranslation } from "react-i18next";

import type { components } from "@/api/schema";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card";
import { request, send } from "@/pages/movimenti/useTransactions";

export type FailedMessage = components["schemas"]["FailedMessageOut"];

const FAILED = ["inbound", "failed"];

const when = new Intl.DateTimeFormat("it-IT", {
  timeZone: "Europe/Rome",
  day: "2-digit",
  month: "2-digit",
  year: "numeric",
  hour: "2-digit",
  minute: "2-digit",
});

/**
 * Telegram messages the app gave up reading after a few tries (#252), so they never block the
 * ones after them. "Riprova" puts one back in the queue; "Ignora" takes it off this list.
 */
export function FailedMessages() {
  const { t } = useTranslation();
  const client = useQueryClient();
  const failed = useQuery({
    queryKey: FAILED,
    queryFn: () => request<FailedMessage[]>("/api/inbound/failed"),
    refetchInterval: 30_000,
  });
  const act = useMutation({
    mutationFn: ({ id, action }: { id: number; action: "retry" | "dismiss" }) =>
      send<undefined>("POST", `/api/inbound/${String(id)}/${action}`),
    onSettled: () => client.invalidateQueries({ queryKey: FAILED }),
  });
  const messages = failed.data ?? [];
  if (messages.length === 0) return null;
  return (
    <Card as="section" aria-label={t("inbox.failed.title")} className="mb-4">
      <CardHeader>
        <CardTitle>{t("inbox.failed.title")}</CardTitle>
        <p className="text-sm text-muted-foreground">{t("inbox.failed.hint")}</p>
      </CardHeader>
      <CardContent>
        <ul className="flex flex-col divide-y divide-border">
          {messages.map((m) => (
            <li key={m.id} className="flex flex-wrap items-center justify-between gap-3 py-2">
              <div className="min-w-0">
                <p className="truncate">
                  {m.kind === "photo" ? `📷 ${m.text ?? t("inbox.failed.photo")}` : m.text}
                </p>
                <p className="text-xs text-muted-foreground">{when.format(new Date(m.sent_at))}</p>
              </div>
              <div className="flex gap-2">
                <Button
                  size="sm"
                  disabled={act.isPending}
                  onClick={() => act.mutate({ id: m.id, action: "retry" })}
                >
                  {t("inbox.failed.retry")}
                </Button>
                <Button
                  size="sm"
                  variant="secondary"
                  disabled={act.isPending}
                  onClick={() => act.mutate({ id: m.id, action: "dismiss" })}
                >
                  {t("inbox.failed.dismiss")}
                </Button>
              </div>
            </li>
          ))}
        </ul>
        {act.isError && <p role="alert" className="mt-2 text-sm text-danger">{t("inbox.failed.error")}</p>}
      </CardContent>
    </Card>
  );
}
