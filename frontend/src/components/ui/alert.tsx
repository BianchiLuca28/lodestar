import { CircleAlert, CircleCheck, Info, TriangleAlert } from "lucide-react";
import type { ComponentProps } from "react";

import { cn } from "@/lib/utils";

const TONES = {
  danger: { style: "border-danger/30 bg-danger/8 text-danger", Icon: CircleAlert },
  warning: { style: "border-warning/30 bg-warning/10 text-warning", Icon: TriangleAlert },
  success: { style: "border-success/30 bg-success/8 text-success", Icon: CircleCheck },
  info: { style: "border-border bg-muted text-foreground", Icon: Info },
} as const;

/** A message in the page: an error is announced at once, anything else politely. */
export function Alert({
  tone = "info",
  className,
  children,
  ...props
}: ComponentProps<"div"> & { tone?: keyof typeof TONES }) {
  const { style, Icon } = TONES[tone];
  return (
    <div
      role={tone === "danger" ? "alert" : "status"}
      className={cn("flex items-start gap-2.5 rounded-control border px-3.5 py-2.5 text-sm", style, className)}
      {...props}
    >
      <Icon size={16} aria-hidden="true" className="mt-0.5 shrink-0" />
      <div className="min-w-0 flex-1">{children}</div>
    </div>
  );
}
