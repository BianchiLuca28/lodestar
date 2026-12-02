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

export type Balances = components["schemas"]["BalancesOut"];
export type NetWorthPoint = components["schemas"]["NetWorthPointOut"];
export type SavingsRate = components["schemas"]["SavingsRateOut"];

/** Every account's balance at the month's end, with the total. */
export function useBalances(month: string) {
  return useQuery({
    queryKey: ["overview", "balances", month],
    queryFn: () =>
      request<Balances>(`/api/overview/balances?${new URLSearchParams({ month }).toString()}`),
    placeholderData: keepPreviousData,
  });
}

/** Cash net worth at each month end, up to the month. */
export function useNetWorth(month: string) {
  return useQuery({
    queryKey: ["overview", "net-worth", month],
    queryFn: () =>
      request<NetWorthPoint[]>(
        `/api/overview/net-worth?${new URLSearchParams({ month }).toString()}`,
      ),
    placeholderData: keepPreviousData,
  });
}

/** Each month's savings rate up to the month, against the plan's target (#116). */
export function useSavingsRate(month: string) {
  return useQuery({
    queryKey: ["overview", "savings-rate", month],
    queryFn: () =>
      request<SavingsRate>(
        `/api/overview/savings-rate?${new URLSearchParams({ month }).toString()}`,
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
