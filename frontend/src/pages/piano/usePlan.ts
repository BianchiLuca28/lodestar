import { useQuery } from "@tanstack/react-query";

import type { components } from "@/api/schema";
import { request } from "@/pages/movimenti/useTransactions";

export type P3OrderOut = components["schemas"]["P3OrderOut"];
export type InstrumentPolicyOut = components["schemas"]["InstrumentPolicyOut"];
export type AllowedOut = components["schemas"]["AllowedOut"];

/** The next quarterly P3 order: when, the cash, which bond and how much (#166). */
export function useP3Order() {
  return useQuery({
    queryKey: ["plan", "p3-order"],
    queryFn: () => request<P3OrderOut>("/api/plan/p3-order"),
  });
}

/** instrument_policy.yaml, read-only (#166). */
export function useInstrumentPolicy() {
  return useQuery({
    queryKey: ["plan", "instrument-policy"],
    queryFn: () => request<InstrumentPolicyOut>("/api/plan/instrument-policy"),
  });
}

export type TrajectoryOut = components["schemas"]["TrajectoryOut"];
export type TrajectoryPoint = TrajectoryOut["points"][number];

/** P3's value at each month end against the plan's trajectory (#168). */
export function useTrajectory() {
  return useQuery({
    queryKey: ["plan", "trajectory"],
    queryFn: () => request<TrajectoryOut>("/api/plan/trajectory"),
  });
}

export type DigestOut = components["schemas"]["DigestOut"];

/** The latest monthly digest, or null before the first one (#172). */
export function useDigest() {
  return useQuery({
    queryKey: ["plan", "digest"],
    queryFn: () => request<DigestOut | null>("/api/plan/digest"),
  });
}
