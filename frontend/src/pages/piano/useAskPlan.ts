import { useCallback, useRef, useState } from "react";

import type { components } from "@/api/schema";
import { ApiError } from "@/pages/movimenti/useTransactions";

export type AskEvent = components["schemas"]["AskEvent"];

export interface AskState {
  pending: boolean;
  progress: string[]; // tool names, in the order the agent read them
  answer: AskEvent | null;
  error: string | null; // an i18n key
  stopped: boolean; // Stop pressed (#256)
}

const IDLE: AskState = {
  pending: false,
  progress: [],
  answer: null,
  error: null,
  stopped: false,
};

/** The events in a chunk of newline-delimited JSON; the last, unfinished line is kept. */
function lines(buffer: string): [AskEvent[], string] {
  const parts = buffer.split("\n");
  const rest = parts.pop() ?? "";
  return [
    parts.filter((p) => p.trim()).map((p) => JSON.parse(p) as AskEvent),
    rest,
  ];
}

/**
 * Asks the plan agent (POST /api/plan/ask, #170) and follows its stream: one progress event
 * per tool it reads, then the checked answer or an error key.
 */
export function useAskPlan() {
  const [state, setState] = useState<AskState>(IDLE);
  const current = useRef<AbortController | null>(null);

  const ask = useCallback(async (question: string) => {
    current.current?.abort();
    const controller = new AbortController();
    current.current = controller;
    setState({ ...IDLE, pending: true });

    const apply = (event: AskEvent) =>
      setState((s) => {
        if (event.type === "progress" && event.tool) {
          return { ...s, progress: [...s.progress, event.tool] };
        }
        if (event.type === "answer")
          return { ...s, answer: event, pending: false };
        if (event.type === "error") {
          return {
            ...s,
            error: event.key ?? "error.agentFailed",
            pending: false,
          };
        }
        return s;
      });

    try {
      const response = await fetch("/api/plan/ask", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ question }),
        signal: controller.signal,
      });
      if (!response.ok) {
        // Not a stream: the backend's usual error body, when there is one.
        const body = (await response.json().catch(() => null)) as {
          key?: string;
        } | null;
        throw new ApiError(
          response.status,
          body?.key ?? "error.agentFailed",
          null,
          "ask",
        );
      }
      const reader = response.body?.getReader();
      if (!reader) {
        lines((await response.text()) + "\n")[0].forEach(apply);
      } else {
        const decoder = new TextDecoder();
        let buffer = "";
        for (;;) {
          const { done, value } = await reader.read();
          if (done) break;
          const [events, rest] = lines(
            buffer + decoder.decode(value, { stream: true }),
          );
          buffer = rest;
          events.forEach(apply);
        }
        lines(buffer + "\n")[0].forEach(apply);
      }
      // The stream ended with neither an answer nor an error: the connection dropped (#256).
      setState((s) =>
        s.pending ? { ...s, pending: false, error: "error.connectionLost" } : s,
      );
    } catch (err) {
      if (controller.signal.aborted) return;
      const key = err instanceof ApiError ? err.key : "error.connectionLost";
      setState((s) => ({ ...s, pending: false, error: key }));
    }
  }, []);

  /** Stop the answer (#256): closing the request makes the server stop the agent too. */
  const stop = useCallback(() => {
    current.current?.abort();
    current.current = null;
    setState((s) => (s.pending ? { ...s, pending: false, stopped: true } : s));
  }, []);

  return { ...state, ask, stop };
}
