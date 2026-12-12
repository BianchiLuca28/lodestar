import { useId, useState } from "react";
import { ChevronDown, Workflow } from "lucide-react";
import { useTranslation } from "react-i18next";

import { type Step, useSteps } from "./useChat";

const seconds = new Intl.NumberFormat("it-IT", {
  minimumFractionDigits: 1,
  maximumFractionDigits: 1,
});
const whole = new Intl.NumberFormat("it-IT");

const num = (value: unknown): number | null => (typeof value === "number" ? value : null);
const list = (value: unknown): string[] =>
  Array.isArray(value) ? value.map((v) => String(v)) : [];

/** "a: 1, b: x": a tool's arguments, on one line. */
function args(value: unknown): string {
  if (!value || typeof value !== "object") return "";
  return Object.entries(value as Record<string, unknown>)
    .map(([k, v]) => `${k}: ${String(v)}`)
    .join(", ");
}

/** What one step did, in words, and its figures (time, tokens, size). */
function describe(step: Step, t: (key: string, o?: Record<string, unknown>) => string) {
  const ms = num(step.ms);
  const took =
    ms === null
      ? null
      : ms < 1000
        ? t("chat.steps.tookMs", { ms: whole.format(ms) })
        : t("chat.steps.took", { s: seconds.format(ms / 1000) });
  const error = typeof step.error === "string" ? step.error : null;
  switch (step.step) {
    case "question":
      return { what: t("chat.steps.question"), meta: [] };
    case "model": {
      if (error) return { what: t("chat.steps.modelError", { error }), meta: [took] };
      const calls = list(step.tool_calls);
      const what = calls.length
        ? t("chat.steps.modelCalls", { tools: calls.join(", ") })
        : t("chat.steps.modelAnswers");
      const total = num(step.tokens);
      const input = num(step.input_tokens);
      const output = num(step.output_tokens);
      const tokens =
        total === null
          ? null
          : input !== null && output !== null
            ? t("chat.steps.tokensSplit", {
                total: whole.format(total),
                input: whole.format(input),
                output: whole.format(output),
              })
            : t("chat.steps.tokens", { total: whole.format(total) });
      const finish =
        typeof step.finish === "string" ? t("chat.steps.finish", { finish: step.finish }) : null;
      return { what, meta: [took, tokens, finish] };
    }
    case "tool": {
      const name = String(step.name ?? "");
      const given = args(step.args);
      const what = given
        ? t("chat.steps.toolWith", { name, args: given })
        : t("chat.steps.tool", { name });
      if (error) return { what, meta: [t("chat.steps.toolError", { error }), took] };
      const chars = num(step.result_chars);
      const size =
        chars === null ? null : t("chat.steps.chars", { count: chars, n: whole.format(chars) });
      return { what, meta: [size, took] };
    }
    case "check": {
      if (step.empty) {
        return {
          what: t(step.context_full ? "chat.steps.checkContext" : "chat.steps.checkEmpty"),
          meta: [],
        };
      }
      const ungrounded = list(step.ungrounded);
      const timing = list(step.market_timing);
      if (!ungrounded.length && !timing.length) return { what: t("chat.steps.checkOk"), meta: [] };
      return {
        what: [
          ungrounded.length ? t("chat.steps.ungrounded", { figures: ungrounded.join(", ") }) : "",
          timing.length ? t("chat.steps.timing", { words: timing.join(", ") }) : "",
        ]
          .filter(Boolean)
          .join(" · "),
        meta: [],
      };
    }
    case "limit":
      return {
        what: t("chat.steps.limit", {
          limit: t(`piano.ask.limit.${String(step.limit)}`, { defaultValue: String(step.limit) }),
        }),
        meta: list(step.unrun).length
          ? [t("chat.steps.unrun", { tools: list(step.unrun).join(", ") })]
          : [],
      };
    case "stream":
      return { what: t("chat.steps.stream", { error: error ?? "" }), meta: [] };
    case "answer":
      return {
        what: step.verified
          ? t("chat.steps.shown")
          : t("chat.steps.withheld", { problem: String(step.problem ?? "") }),
        meta: [ms === null ? null : t("chat.steps.total", { s: seconds.format(ms / 1000) })],
      };
    default:
      return { what: step.step, meta: [took] };
  }
}

/** An answer's "Dettagli" (design §6.4 guideline 9, #190): every step, in order, with times. */
export function StepLog({ threadId, questionId }: { threadId: string; questionId: string }) {
  const { t } = useTranslation();
  const [open, setOpen] = useState(false);
  const steps = useSteps(threadId, questionId, open);
  const id = useId();
  const first = steps.data?.[0] ? Date.parse(steps.data[0].at) : null;

  return (
    <div className="mt-3 text-xs">
      <button
        type="button"
        className="inline-flex items-center gap-1 rounded-control px-1.5 py-1 text-muted-foreground transition-colors hover:bg-muted hover:text-foreground"
        aria-expanded={open}
        aria-controls={id}
        onClick={() => setOpen((o) => !o)}
      >
        <Workflow size={13} aria-hidden="true" />
        {open ? t("chat.steps.hide") : t("chat.steps.show")}
        <ChevronDown size={13} aria-hidden="true" className={open ? "rotate-180 transition-transform" : "transition-transform"} />
      </button>
      {open && (
        <div id={id} className="mt-1.5 rounded-control border border-border bg-muted/50 p-3 text-muted-foreground">
          {steps.isPending && <p>{t("chat.loading")}</p>}
          {steps.isError && <p className="text-danger">{t("chat.steps.error")}</p>}
          {steps.data?.length === 0 && <p>{t("chat.steps.none")}</p>}
          {steps.data && steps.data.length > 0 && (
            <ol aria-label={t("chat.steps.title")} className="space-y-1 font-mono leading-relaxed">
              {steps.data.map((step, i) => {
                const { what, meta } = describe(step, t);
                const offset = first === null ? 0 : (Date.parse(step.at) - first) / 1000;
                return (
                  <li key={`${step.at}-${String(i)}`}>
                    <span className="text-muted-foreground/70">+{seconds.format(offset)} s</span>{" "}
                    <span className="text-foreground">{what}</span>
                    {meta.filter(Boolean).map((m) => (
                      <span key={m} className="text-muted-foreground">
                        {" "}
                        · {m}
                      </span>
                    ))}
                  </li>
                );
              })}
            </ol>
          )}
        </div>
      )}
    </div>
  );
}
