import type { ComponentProps } from "react";

import { cn } from "@/lib/utils";

const TONES = {
  neutral: "bg-muted text-muted-foreground",
  ok: "bg-success/12 text-success",
  warning: "bg-warning/14 text-warning",
  breach: "bg-danger/12 text-danger",
  info: "bg-accent text-accent-foreground",
} as const;

export type Tone = keyof typeof TONES;

/** A small label: a tag, "escluso", a count. */
export function Badge({ tone = "neutral", className, ...props }: ComponentProps<"span"> & { tone?: Tone }) {
  return (
    <span
      data-tone={tone}
      className={cn(
        "inline-flex items-center gap-1.5 rounded-full px-2 py-0.5 text-xs font-medium whitespace-nowrap",
        TONES[tone],
        className,
      )}
      {...props}
    />
  );
}

/** A status (in regola, attenzione, fuori regola…): its words and a dot, never colour alone. */
export function StatusPill({ tone, children, ...props }: ComponentProps<"span"> & { tone: Tone }) {
  return (
    <Badge tone={tone} {...props}>
      <span aria-hidden="true" className="size-1.5 rounded-full bg-current" />
      {children}
    </Badge>
  );
}
