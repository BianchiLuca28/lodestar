import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";

import type { components } from "@/api/schema";
import { ApiError, request, send } from "@/pages/movimenti/useTransactions";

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

/**
 * One step of the interview; the last answer leaves a proposal for the card below. Each step
 * names the question the page shows (#257): if another one is current by then (an answer that
 * outlived the page, a second tab), the server refuses it and the current question is loaded.
 */
export function useInterviewStep() {
  const client = useQueryClient();
  return useMutation({
    mutationFn: (step: Step) => {
      if (step.action === "restart") return send<Interview>("DELETE", "/api/plan/interview");
      const shown = client.getQueryData<Interview>(["plan-interview"])?.question?.id ?? null;
      const body = step.action === "answer" ? { question_id: shown, text: step.text } : { question_id: shown };
      return send<Interview>("POST", `/api/plan/interview/${step.action}`, body);
    },
    onSuccess: async (out) => {
      client.setQueryData(["plan-interview"], out);
      if (out.status === "done")
        await client.invalidateQueries({ queryKey: ["plan-proposal"] });
    },
    onError: async (error) => {
      if (error instanceof ApiError && error.key === "error.interviewMoved")
        await client.invalidateQueries({ queryKey: ["plan-interview"] });
    },
  });
}
