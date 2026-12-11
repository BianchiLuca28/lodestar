import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";

import type { components } from "@/api/schema";
import { request, send } from "@/pages/movimenti/useTransactions";

export type Interview = components["schemas"]["InterviewOut"];
export type InterviewQuestion = components["schemas"]["InterviewQuestionOut"];
export type InterviewValue = components["schemas"]["InterviewValueOut"];

/** Where the plan interview is (#196). */
export function usePlanInterview() {
  return useQuery({
    queryKey: ["plan-interview"],
    queryFn: () => request<Interview>("/api/plan/interview"),
  });
}

type Step =
  | { action: "start" | "accept" | "skip" | "back" }
  | { action: "answer"; text: string }
  | { action: "restart" };

/** One step of the interview; the last answer leaves a proposal for the card below. */
export function useInterviewStep() {
  const client = useQueryClient();
  return useMutation({
    mutationFn: (step: Step) =>
      step.action === "restart"
        ? send<Interview>("DELETE", "/api/plan/interview")
        : send<Interview>(
            "POST",
            `/api/plan/interview/${step.action}`,
            step.action === "answer" ? { text: step.text } : {},
          ),
    onSuccess: async (out) => {
      client.setQueryData(["plan-interview"], out);
      if (out.status === "done")
        await client.invalidateQueries({ queryKey: ["plan-proposal"] });
    },
  });
}
