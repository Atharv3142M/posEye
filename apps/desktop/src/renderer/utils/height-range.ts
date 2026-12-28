/** Colour range for the two surfaces of a comparison. Shared by default, so one colour means one height on both sides. */
export type Range = { low: number; high: number };

export function comparisonRanges(earlier: Range, later: Range, shared: boolean): { earlier: Range; later: Range } {
  if (!shared) return { earlier, later };
  const both = { low: Math.min(earlier.low, later.low), high: Math.max(earlier.high, later.high) };
  return { earlier: both, later: both };
}
