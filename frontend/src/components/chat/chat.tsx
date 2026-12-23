import { ArrowUp, Check, LoaderCircle, Square } from "lucide-react";
import { type FormEvent, type ReactNode, useEffect, useId, useRef } from "react";

import { Logo } from "@/components/Logo";
import { cn } from "@/lib/utils";

import { Markdown } from "./Markdown";

// The chatbot pieces Chat and Piano's "Chiedi al piano" share (#225): the user's message as a
// bubble on the right, the agent's turn on the left with the star (what it did, then its answer),
// and the composer pinned under the conversation. Theme tokens only (ADR 0034).

/** The user's question: a bubble on the right. */
export function UserMessage({ children }: { children: ReactNode }) {
  return (
    <div className="flex justify-end">
      <p className="max-w-[85%] rounded-2xl rounded-br-md bg-primary/10 px-4 py-2.5 text-sm leading-relaxed whitespace-pre-line text-foreground">
        {children}
      </p>
    </div>
  );
}

/** The agent's turn: the star on the left, then its steps and its answer. */
export function AgentTurn({ children, label }: { children: ReactNode; label?: string }) {
  return (
    <div className="flex gap-3">
      <span className="mt-0.5" aria-hidden="true">
        <Logo size={26} />
      </span>
      <div className="min-w-0 flex-1 space-y-3" aria-label={label}>
        {children}
      </div>
    </div>
  );
}

/** What the agent is reading, as it works: one line per tool, the last one spinning. */
export function AgentActivity({
  steps,
  waiting,
  label,
  pending = true,
}: {
  steps: string[];
  waiting: string; // shown before the first step ("Sto pensando…")
  label: string;
  pending?: boolean;
}) {
  const lines = steps.length === 0 ? [waiting] : steps;
  return (
    <ul
      aria-live="polite"
      aria-label={label}
      className="space-y-1.5 rounded-control border border-border bg-muted/50 px-3 py-2.5 text-sm text-muted-foreground"
    >
      {lines.map((line, i) => {
        const running = pending && i === lines.length - 1;
        return (
          <li key={`${line}-${String(i)}`} className="flex items-center gap-2">
            {running ? (
              <LoaderCircle size={14} aria-hidden="true" className="shrink-0 animate-spin text-primary" />
            ) : (
              <Check size={14} aria-hidden="true" className="shrink-0 text-success" />
            )}
            <span className={cn(running && "text-foreground")}>{line}</span>
          </li>
        );
      })}
    </ul>
  );
}

/** The answer streaming in, not yet checked: muted and dashed, under "Sto verificando…". */
export function DraftAnswer({ children, checking, label }: { children: string; checking: string; label: string }) {
  return (
    <div aria-label={label} className="rounded-control border border-dashed border-border px-3 py-2.5 text-sm text-muted-foreground">
      <p className="mb-1 flex items-center gap-1.5 text-xs italic">
        <LoaderCircle size={12} aria-hidden="true" className="animate-spin" />
        {checking}
      </p>
      <Markdown>{children}</Markdown>
    </div>
  );
}

/** The message box: a rounded field with the send arrow inside; Enter sends, Shift+Enter is a
 * new line. */
export function Composer({
  value,
  onChange,
  onSubmit,
  disabled,
  label,
  placeholder,
  sendLabel,
  maxLength,
  hint,
  onStop,
  stopLabel,
}: {
  value: string;
  onChange: (value: string) => void;
  onSubmit: () => void;
  disabled: boolean;
  label: string;
  placeholder?: string;
  sendLabel: string;
  maxLength: number;
  hint?: ReactNode;
  /** While an answer is written (#256): a Stop button takes the send button's place. */
  onStop?: () => void;
  stopLabel?: string;
}) {
  const id = useId();
  const box = useRef<HTMLTextAreaElement>(null);
  // grow with the text, up to about eight lines
  useEffect(() => {
    const el = box.current;
    if (!el) return;
    el.style.height = "auto";
    el.style.height = `${String(Math.min(el.scrollHeight, 200))}px`;
  }, [value]);

  function submit(event: FormEvent) {
    event.preventDefault();
    if (!disabled && value.trim()) onSubmit();
  }

  return (
    <form onSubmit={submit}>
      <div className="flex items-end gap-2 rounded-2xl border border-input bg-card p-2 pl-4 shadow-card focus-within:border-ring focus-within:ring-2 focus-within:ring-ring/30">
        <label htmlFor={id} className="sr-only">
          {label}
        </label>
        <textarea
          id={id}
          ref={box}
          rows={1}
          maxLength={maxLength}
          placeholder={placeholder}
          value={value}
          onChange={(e) => onChange(e.target.value)}
          onKeyDown={(e) => {
            if (e.key === "Enter" && !e.shiftKey) submit(e);
          }}
          className="max-h-[200px] min-h-9 flex-1 resize-none bg-transparent py-1.5 text-sm leading-relaxed text-foreground placeholder:text-muted-foreground focus:outline-none"
        />
        {onStop ? (
          <button
            type="button"
            onClick={onStop}
            aria-label={stopLabel}
            title={stopLabel}
            className="flex size-9 shrink-0 items-center justify-center rounded-full bg-foreground text-background transition-colors hover:bg-foreground/85"
          >
            <Square size={14} fill="currentColor" aria-hidden="true" />
          </button>
        ) : (
          <button
            type="submit"
            aria-label={sendLabel}
            title={sendLabel}
            disabled={disabled || !value.trim()}
            className="flex size-9 shrink-0 items-center justify-center rounded-full bg-primary text-primary-foreground transition-colors hover:bg-primary/90 disabled:pointer-events-none disabled:opacity-40"
          >
            <ArrowUp size={18} aria-hidden="true" />
          </button>
        )}
      </div>
      {hint && <p className="mt-1.5 px-2 text-center text-xs text-muted-foreground">{hint}</p>}
    </form>
  );
}
