import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";

import type { components } from "@/api/schema";
import { request, send } from "@/pages/movimenti/useTransactions";

export type Planned = components["schemas"]["PlannedOut"];
export type PlannedInput = components["schemas"]["PlannedIn"];
export type PlannedStatus = Planned["status"];

const KEY = ["planned-expenses"];

/** Planned expenses in plan order: planned by date, undated, done, cancelled (#167). */
export function usePlannedExpenses() {
  return useQuery({
    queryKey: KEY,
    queryFn: () => request<Planned[]>("/api/planned-expenses"),
  });
}

export function usePlannedMutations() {
  const client = useQueryClient();
  const onSuccess = () => client.invalidateQueries({ queryKey: KEY });
  return {
    create: useMutation({
      mutationFn: (input: PlannedInput) =>
        send<Planned>("POST", "/api/planned-expenses", input),
      onSuccess,
    }),
    update: useMutation({
      mutationFn: ({ id, input }: { id: number; input: PlannedInput }) =>
        send<Planned>("PUT", `/api/planned-expenses/${String(id)}`, input),
      onSuccess,
    }),
    setStatus: useMutation({
      mutationFn: ({ id, status }: { id: number; status: PlannedStatus }) =>
        send<Planned>("PATCH", `/api/planned-expenses/${String(id)}/status`, {
          status,
        }),
      onSuccess,
    }),
  };
}
