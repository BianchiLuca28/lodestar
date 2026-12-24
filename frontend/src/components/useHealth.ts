import { useQuery } from "@tanstack/react-query";

import type { components } from "@/api/schema";

export type HealthResponse = components["schemas"]["HealthResponse"];

async function fetchHealth(): Promise<HealthResponse> {
  const response = await fetch("/api/health");
  if (!response.ok) throw new Error(`Health check failed: ${response.status}`);
  return (await response.json()) as HealthResponse;
}

export const HEALTH_EVERY_MS = 30_000;
export const RESTARTING_EVERY_MS = 3_000; // while the backend restarts (#261)

/** The backend's state, shared by the status badge, the error-mode page (#259) and the
 * restarting banner (#261): asked every 30 s, every 3 s while it doesn't answer. */
export function useHealth() {
  return useQuery({
    queryKey: ["health"],
    queryFn: fetchHealth,
    retry: false, // a failure is shown at once: the banner, then a quick poll
    refetchInterval: (query) =>
      query.state.status === "error" ? RESTARTING_EVERY_MS : HEALTH_EVERY_MS,
  });
}
