import { useQuery } from "@tanstack/react-query";

import type { components } from "@/api/schema";
import { request } from "@/pages/movimenti/useTransactions";

export type RulesStatusOut = components["schemas"]["RulesStatusOut"];
export type RuleStatus = RulesStatusOut["rules"][number];

/** Every rule of rules.yaml checked today, in file order (issue #164). */
export function useRules() {
  return useQuery({
    queryKey: ["rules", "status"],
    queryFn: () => request<RulesStatusOut>("/api/rules/status"),
  });
}
