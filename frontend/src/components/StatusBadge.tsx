import { useQuery } from "@tanstack/react-query";
import { useTranslation } from "react-i18next";

import type { components } from "@/api/schema";
import { StatusPill } from "@/components/ui/badge";

type HealthResponse = components["schemas"]["HealthResponse"];

async function fetchHealth(): Promise<HealthResponse> {
  const response = await fetch("/api/health");
  if (!response.ok) throw new Error(`Health check failed: ${response.status}`);
  return (await response.json()) as HealthResponse;
}

/** A status in words with its dot, never colour alone (ADR 0034). */
function Pill({ ok, label }: { ok: boolean; label: string }) {
  return <StatusPill tone={ok ? "ok" : "breach"}>{label}</StatusPill>;
}

/** Where Telegram is read from (#243): directly, or through the relay with its state. */
function TelegramPill({ telegram }: { telegram?: HealthResponse["telegram"] }) {
  const { t } = useTranslation();
  if (!telegram?.enabled) return null;
  if (telegram.source !== "relay") return <Pill ok label={t("status.telegramPolling")} />;
  const ok = telegram.relay_reachable === true;
  return (
    <StatusPill
      tone={ok ? "ok" : "breach"}
      title={ok ? undefined : (telegram.relay_error ?? undefined)}
    >
      {ok ? t("status.relayOnline") : t("status.relayOffline")}
    </StatusPill>
  );
}

export function StatusBadge() {
  const { t } = useTranslation();
  const { data, isError } = useQuery({
    queryKey: ["health"],
    queryFn: fetchHealth,
    refetchInterval: 30_000,
  });

  if (isError) return <Pill ok={false} label={t("status.offline")} />;
  if (!data) return <Pill ok label={t("status.checking")} />;

  return (
    <div className="flex flex-col items-start gap-1.5">
      <Pill ok label={t("status.online", { version: data.version })} />
      <Pill
        ok={data.llm.reachable}
        label={data.llm.reachable ? t("status.llmOnline") : t("status.llmOffline")}
      />
      <TelegramPill telegram={data.telegram} />
    </div>
  );
}
