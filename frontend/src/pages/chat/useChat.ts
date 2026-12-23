import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useCallback, useRef, useState } from "react";

import type { components } from "@/api/schema";
import { ApiError, request } from "@/pages/movimenti/useTransactions";

export type ThreadOut = components["schemas"]["ThreadOut"];
export type ThreadDetail = components["schemas"]["ThreadDetail"];
export type TurnOut = components["schemas"]["TurnOut"];
export type ChatEvent = components["schemas"]["ChatEvent"];
export type PlanSectionOut = components["schemas"]["PlanSectionOut"];
export type PendingOut = components["schemas"]["PendingOut"];

/** A cited course passage, as the answer lists it (#187, #189). */
export interface Source {
  n: number;
  file: string;
  pages: string | null; // "12" or "12-13"; null for Markdown
  section: string | null;
  text?: string | null;
  source?: "knowledge" | "manual"; // absent on answers from before #194: the course
}

/** A cited ledger row (#187). */
export interface CitedRow {
  id: number;
  date: string;
  amount: string;
  note: string | null;
}

/** A ledger query a total in the answer came from (#203): the filters it applied. */
export interface LedgerQuery {
  filters: Partial<Record<"date_from" | "date_to" | "account" | "category" | "tag" | "text", string>>;
  count: number | null;
}

/** Movimenti with the same filters as a cited ledger query. */
export function ledgerUrl(query: LedgerQuery): string {
  const params = new URLSearchParams();
  for (const [key, value] of Object.entries(query.filters)) {
    if (value) params.set(key === "text" ? "q" : key, value);
  }
  const search = params.toString();
  return search ? `/movimenti?${search}` : "/movimenti";
}

const THREADS = ["chat", "threads"] as const;
const thread = (id: string) => ["chat", "thread", id] as const;

/** Every conversation, the latest question first (#188). */
export function useThreads() {
  return useQuery({
    queryKey: THREADS,
    queryFn: () => request<ThreadOut[]>("/api/chat/threads"),
  });
}

/** One conversation with every question and its checked answer. */
export function useThread(id: string | null) {
  return useQuery({
    queryKey: thread(id ?? ""),
    queryFn: () => request<ThreadDetail>(`/api/chat/threads/${encodeURIComponent(id ?? "")}`),
    enabled: id !== null,
  });
}

export function useRenameThread() {
  const client = useQueryClient();
  return useMutation({
    mutationFn: ({ id, title }: { id: string; title: string }) =>
      request<ThreadOut>(`/api/chat/threads/${encodeURIComponent(id)}`, {
        method: "PATCH",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ title }),
      }),
    onSuccess: () => client.invalidateQueries({ queryKey: ["chat"] }),
  });
}

export function useDeleteThread() {
  const client = useQueryClient();
  return useMutation({
    mutationFn: (id: string) =>
      request<null>(`/api/chat/threads/${encodeURIComponent(id)}`, { method: "DELETE" }),
    onSuccess: () => client.invalidateQueries({ queryKey: THREADS }),
  });
}

/** A plan section's text, fetched when a citation is opened (#189). */
export function usePlanSection(ref: string, open: boolean) {
  return useQuery({
    queryKey: ["plan", "section", ref],
    queryFn: () => request<PlanSectionOut>(`/api/plan/sections/${encodeURIComponent(ref)}`),
    enabled: open,
  });
}

/** Where a cited course file opens: the file itself, at its first cited page. */
export function fileUrl(source: Source): string {
  if (source.source === "manual") return `/api/manual/file?path=${encodeURIComponent(source.file)}`;
  const url = `/api/knowledge/file?path=${encodeURIComponent(source.file)}`;
  const first = source.pages?.split("-")[0];
  return first ? `${url}#page=${first}` : url;
}

export interface LiveTurn {
  question: string;
  pending: boolean;
  progress: string[]; // tool names, in the order the agent read them
  draft: string; // the answer as it is written, before its checks
  answer: ChatEvent | null;
  error: string | null; // an i18n key
  stopped: boolean; // Stop pressed (#256): the question waits as "Risposta interrotta"
}

/** The events in a chunk of newline-delimited JSON; the last, unfinished line is kept. */
function lines(buffer: string): [ChatEvent[], string] {
  const parts = buffer.split("\n");
  const rest = parts.pop() ?? "";
  return [parts.filter((p) => p.trim()).map((p) => JSON.parse(p) as ChatEvent), rest];
}

/**
 * Asks the chat agent (POST /api/chat/ask, #187) in a thread, or in a new one (#188), and
 * follows its stream: the thread, a line per tool, the draft as it is written (cleared on a
 * reset), then the checked answer or an error key. Once answered, the thread is read again and
 * the live turn gives way to the stored one.
 */
export function useAsk(onThread: (id: string) => void) {
  const client = useQueryClient();
  const [live, setLive] = useState<LiveTurn | null>(null);
  const current = useRef<AbortController | null>(null);

  const clear = useCallback(() => {
    current.current?.abort();
    current.current = null;
    setLive(null);
  }, []);

  const ask = useCallback(
    async (question: string, threadId: string | null) => {
      current.current?.abort();
      const controller = new AbortController();
      current.current = controller;
      setLive({
        question,
        pending: true,
        progress: [],
        draft: "",
        answer: null,
        error: null,
        stopped: false,
      });
      let asked = threadId;

      const apply = (event: ChatEvent) => {
        if (event.type === "thread" && event.id) {
          asked = event.id;
          if (event.id !== threadId) onThread(event.id);
          return;
        }
        setLive((s) => {
          if (s === null) return s;
          switch (event.type) {
            case "progress":
              return event.tool ? { ...s, progress: [...s.progress, event.tool] } : s;
            case "token":
              return { ...s, draft: s.draft + (event.text ?? "") };
            case "reset":
              return { ...s, draft: "" };
            case "answer":
              return { ...s, answer: event, draft: "", pending: false };
            case "error":
              return { ...s, error: event.key ?? "error.agentFailed", pending: false };
            default:
              return s;
          }
        });
      };

      try {
        const response = await fetch("/api/chat/ask", {
          method: "POST",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify(threadId ? { question, thread_id: threadId } : { question }),
          signal: controller.signal,
        });
        if (!response.ok) {
          const body = (await response.json().catch(() => null)) as { key?: string } | null;
          throw new ApiError(response.status, body?.key ?? "error.agentFailed", null, "ask");
        }
        const reader = response.body?.getReader();
        let answered = false;
        const each = (events: ChatEvent[]) =>
          events.forEach((e) => {
            if (e.type === "answer") answered = true;
            apply(e);
          });
        if (!reader) {
          each(lines((await response.text()) + "\n")[0]);
        } else {
          const decoder = new TextDecoder();
          let buffer = "";
          for (;;) {
            const { done, value } = await reader.read();
            if (done) break;
            const [events, rest] = lines(buffer + decoder.decode(value, { stream: true }));
            buffer = rest;
            each(events);
          }
          each(lines(buffer + "\n")[0]);
        }
        void client.invalidateQueries({ queryKey: THREADS });
        if (answered && asked) {
          await client.invalidateQueries({ queryKey: thread(asked) });
          if (current.current === controller) setLive(null); // the stored turn shows it now
          return;
        }
        // The stream ended with neither an answer nor an error: the connection dropped (#256).
        setLive((s) => (s?.pending ? { ...s, pending: false, error: "error.connectionLost" } : s));
      } catch (err) {
        if (controller.signal.aborted) return;
        // No response, or a stream cut short: the network, not the model (#256).
        const key = err instanceof ApiError ? err.key : "error.connectionLost";
        setLive((s) => (s ? { ...s, pending: false, error: key } : s));
      }
    },
    [client, onThread],
  );

  /** Stop the answer (#256): closing the request makes the server stop the agent too. */
  const stop = useCallback(() => {
    current.current?.abort();
    current.current = null;
    setLive((s) => (s?.pending ? { ...s, pending: false, draft: "", stopped: true } : s));
  }, []);

  return { live, ask, clear, stop };
}

/** One logged step of an answer (#190): what the agent did, never what a tool returned. */
export interface Step {
  at: string;
  step: "question" | "model" | "tool" | "check" | "limit" | "stream" | "answer" | string;
  [field: string]: unknown;
}

/** An answer's steps, fetched when its "Dettagli" is opened. */
export function useSteps(threadId: string, questionId: string, open: boolean) {
  return useQuery({
    queryKey: ["chat", "steps", threadId, questionId],
    queryFn: () =>
      request<Step[]>(
        `/api/chat/threads/${encodeURIComponent(threadId)}/steps/${encodeURIComponent(questionId)}`,
      ),
    enabled: open,
  });
}
