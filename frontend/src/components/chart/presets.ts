// Shared anatomy for Recharts (ADR 0034, #219): a recessive grid and axes, 2px lines, rounded bar
// ends. Spread them on the Recharts element: <CartesianGrid {...gridProps} />.

const tick = { fontSize: 12, fill: "var(--muted-foreground)" };

export const gridProps = { stroke: "var(--chart-grid)", vertical: false } as const;

export const xAxisProps = {
  tick,
  tickLine: false,
  axisLine: { stroke: "var(--chart-axis)" },
  minTickGap: 16,
} as const;

export const yAxisProps = { tick, tickLine: false, axisLine: false, width: 64 } as const;

export const lineProps = { strokeWidth: 2, dot: false, isAnimationActive: false } as const;

export const areaProps = { strokeWidth: 2, fillOpacity: 0.16, isAnimationActive: false } as const;

export const barProps = { radius: [4, 4, 0, 0] as [number, number, number, number], isAnimationActive: false };

/** The hover band under the pointer. */
export const cursorProps = { stroke: "var(--chart-axis)", strokeWidth: 1 } as const;
