import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";

import type { components } from "@/api/schema";
import { request, send } from "@/pages/movimenti/useTransactions";

export type RulesFile = components["schemas"]["RulesFile"];
export type Rule = RulesFile["rules"][number];

/** rules.yaml as the app holds it, for the Regole form (#169). */
export function useRulesFile() {
  return useQuery({
    queryKey: ["rules", "file"],
    queryFn: () => request<RulesFile>("/api/rules"),
  });
}

/** Saves every rule at once; the status, the P3 order and the trajectory refresh. */
export function useSaveRules() {
  const client = useQueryClient();
  return useMutation({
    mutationFn: (rules: RulesFile) =>
      send<RulesFile>("PUT", "/api/rules", rules),
    onSuccess: async () => {
      await client.invalidateQueries({ queryKey: ["rules"] });
      await client.invalidateQueries({ queryKey: ["plan"] });
    },
  });
}
