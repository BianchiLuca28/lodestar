import { keepPreviousData, useQuery } from "@tanstack/react-query";

import type { components } from "@/api/schema";
import { request } from "@/pages/movimenti/useTransactions";

export type MonthSummary = components["schemas"]["MonthSummaryOut"];

/** How the month (YYYY-MM) went: income, expenses, savings rate, discretionary vs cap. */
export function useMonthSummary(month: string) {
  return useQuery({
    queryKey: ["overview", "month", month],
    queryFn: () =>
      request<MonthSummary>(`/api/overview/month?${new URLSearchParams({ month }).toString()}`),
    placeholderData: keepPreviousData,
  });
}
