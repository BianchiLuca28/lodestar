import type { ComponentProps } from "react";

import { cn } from "@/lib/utils";

/** A card; `as` keeps the element's meaning: a `section` landmark with a heading, an `article` in a list. */
export function Card({ className, as: Element = "div", ...props }: ComponentProps<"div"> & { as?: "div" | "section" | "article" }) {
  return (
    <Element
      className={cn("rounded-card border border-border bg-card text-card-foreground shadow-card", className)}
      {...props}
    />
  );
}

export function CardHeader({ className, ...props }: ComponentProps<"div">) {
  return <div className={cn("flex items-start justify-between gap-3 px-5 pt-5", className)} {...props} />;
}

/** A card's title; a level-2 heading unless `level` says otherwise. */
export function CardTitle({
  className,
  level = 2,
  ...props
}: ComponentProps<"h2"> & { level?: 2 | 3 | 4 }) {
  const Heading = `h${String(level)}` as "h2";
  return <Heading className={cn("text-base font-semibold tracking-tight", className)} {...props} />;
}

export function CardDescription({ className, ...props }: ComponentProps<"p">) {
  return <p className={cn("text-sm text-muted-foreground", className)} {...props} />;
}

export function CardContent({ className, ...props }: ComponentProps<"div">) {
  return <div className={cn("px-5 py-4", className)} {...props} />;
}

export function CardFooter({ className, ...props }: ComponentProps<"div">) {
  return (
    <div className={cn("flex items-center gap-2 border-t border-border px-5 py-3", className)} {...props} />
  );
}
