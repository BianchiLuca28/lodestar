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

/** One pill when every model server answers; otherwise one per server down, naming its models
 * when the models are spread over more than one server (#273). */
function LlmPills({ llm }: { llm: NonNullable<HealthResponse["llm"]> }) {
  const { t } = useTranslation();
  const endpoints = llm.endpoints ?? [];
  if (llm.reachable || endpoints.length < 2) {
    return (
      <Pill ok={llm.reachable} label={llm.reachable ? t("status.llmOnline") : t("status.llmOffline")} />
    );
  }
  return (
    <>
      {endpoints
        .filter((e) => !e.reachable)
        .map((e) => (
          <Pill
            key={e.base_url}
            ok={false}
            label={t("status.llmOfflineAt", { url: e.base_url, models: e.models.join(", ") })}
          />
        ))}
    </>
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
      {data.llm && <LlmPills llm={data.llm} />}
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
