import { useTranslation } from "react-i18next";

import { cn } from "@/lib/utils";

/** A placeholder shape while data loads; screen readers hear "Caricamento…". */
export function Skeleton({ className }: { className?: string }) {
  const { t } = useTranslation();
  return (
    <div
      role="status"
      aria-label={t("ui.loading")}
      className={cn("animate-pulse rounded-control bg-muted", className)}
    />
  );
}
