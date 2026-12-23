import { useTranslation } from "react-i18next";

import { type HealthResponse, useHealth } from "@/components/useHealth";
import { StatusPill } from "@/components/ui/badge";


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
  const { data, isError } = useHealth();

  if (isError) return <Pill ok={false} label={t("status.offline")} />;
  if (!data) return <Pill ok label={t("status.checking")} />;
  if (data.status === "error") return <Pill ok={false} label={t("startup.badge")} />;

  return (
    <div className="flex flex-col items-start gap-1.5">
      <Pill ok label={t("status.online", { version: data.version })} />
      {data.llm && (
        <Pill
          ok={data.llm.reachable}
          label={data.llm.reachable ? t("status.llmOnline") : t("status.llmOffline")}
        />
      )}
      <TelegramPill telegram={data.telegram ?? undefined} />
      {(data.jobs ?? [])
        .filter((job) => job.failing_since)
        .map((job) => (
          <StatusPill key={job.name} tone="breach" title={job.last_error ?? undefined}>
            {t("status.failing", { job: t(`status.jobs.${job.name}`, { defaultValue: job.name }) })}
          </StatusPill>
        ))}
      {data.backup?.error && (
        <StatusPill tone="breach" title={data.backup.error}>
          {t("status.backupPaused")}
        </StatusPill>
      )}
    </div>
  );
}
