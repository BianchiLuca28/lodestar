import { useQueryClient } from "@tanstack/react-query";
import { useEffect, useRef } from "react";
import { useTranslation } from "react-i18next";

import { Alert } from "@/components/ui/alert";

import { useHealth } from "./useHealth";

/**
 * The backend doesn't answer (#261): it's restarting, after an update or a crash. Says so over
 * the page instead of every section failing, and when it answers again refetches everything,
 * so the page recovers by itself.
 */
export function RestartingBanner() {
  const { t } = useTranslation();
  const client = useQueryClient();
  const health = useHealth();
  const wasDown = useRef(false);

  useEffect(() => {
    if (health.isError) {
      wasDown.current = true;
    } else if (health.isSuccess && wasDown.current) {
      wasDown.current = false;
      void client.invalidateQueries();
    }
  }, [client, health.isError, health.isSuccess, health.dataUpdatedAt]);

  if (!health.isError) return null;
  return (
    <Alert tone="warning" className="mb-4">
      {t("restarting.banner")}
    </Alert>
  );
}
