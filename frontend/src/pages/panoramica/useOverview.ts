import { keepPreviousData, useQuery } from "@tanstack/react-query";

import type { components } from "@/api/schema";
import { request } from "@/pages/movimenti/useTransactions";

export type Period = "month" | "year";
export type Categories = components["schemas"]["CategoriesOut"];
export type TripTotal = components["schemas"]["TripTotalOut"];

/** Spending by category in the month (YYYY-MM) or in the year that contains it. */
export function useCategories(month: string, period: Period) {
  return useQuery({
    queryKey: ["overview", "categories", month, period],
    queryFn: () =>
      request<Categories>(
        `/api/overview/categories?${new URLSearchParams({ month, period }).toString()}`,
      ),
    placeholderData: keepPreviousData,
  });
}

/** Every trip ever, newest first. */
export function useTrips() {
  return useQuery({
    queryKey: ["overview", "trips"],
    queryFn: () => request<TripTotal[]>("/api/overview/trips"),
  });
}
