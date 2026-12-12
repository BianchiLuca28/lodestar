/**
 * The chart palette (ADR 0034, #219). Six categorical slots in a fixed order, starting from the
 * clay accent, validated for colour-blind separation between neighbours (stacks, bars, lines,
 * adjacent slices) in light and dark; the values live in index.css (--chart-1…6), so dark mode
 * swaps them. Not validated for "every colour against every other" (scatter plots): such a chart
 * should show at most three series.
 *
 * Status colours (danger, success, warning) are never series colours. A magnitude in a single
 * series (spending by category) uses the primary colour alone.
 */
export const SERIES = [
  "var(--chart-1)",
  "var(--chart-2)",
  "var(--chart-3)",
  "var(--chart-4)",
  "var(--chart-5)",
  "var(--chart-6)",
] as const;

/** Anything past the sixth slot: a neutral, never a seventh hue. */
export const OTHER = "var(--muted-foreground)";

/**
 * Each entity's colour, by its place in the full list of entities (every pillar the config knows,
 * every series a chart can show), not in what is shown now: hiding one never repaints the others.
 */
export function colorsFor(keys: readonly string[]): Record<string, string> {
  return Object.fromEntries(keys.map((key, index) => [key, SERIES[index] ?? OTHER]));
}
