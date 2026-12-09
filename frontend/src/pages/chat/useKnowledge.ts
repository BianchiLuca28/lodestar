import { useQuery } from "@tanstack/react-query";

import type { components } from "@/api/schema";
import { request } from "@/pages/movimenti/useTransactions";

export type KnowledgeOut = components["schemas"]["KnowledgeOut"];
export type KnowledgeFileOut = components["schemas"]["KnowledgeFileOut"];

/** The files of knowledge/ and what the index holds of each (#185). */
export function useKnowledge() {
  return useQuery({
    queryKey: ["knowledge"],
    queryFn: () => request<KnowledgeOut>("/api/knowledge"),
  });
}
