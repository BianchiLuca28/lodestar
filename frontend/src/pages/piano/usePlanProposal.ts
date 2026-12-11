import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";

import type { components } from "@/api/schema";
import { request, send } from "@/pages/movimenti/useTransactions";

export type PlanProposal = components["schemas"]["PlanProposalOut"];
export type Applied = components["schemas"]["AppliedOut"];

/** The pending plan proposal with its preview (#195), or null. */
export function usePlanProposal() {
  return useQuery({
    queryKey: ["plan-proposal"],
    queryFn: () => request<PlanProposal | null>("/api/plan/proposal"),
  });
}

/** "Applica" or "Scarta". After applying, everything the plan feeds is read again. */
export function useDecideProposal() {
  const client = useQueryClient();
  return useMutation({
    mutationFn: (decision: "apply" | "discard") =>
      send<Applied | null>("POST", `/api/plan/proposal/${decision}`, {}),
    onSuccess: async (_, decision) => {
      if (decision === "apply") await client.invalidateQueries();
      else await client.invalidateQueries({ queryKey: ["plan-proposal"] });
    },
  });
}
