import "@testing-library/jest-dom/vitest";
import { cleanup } from "@testing-library/react";

afterEach(cleanup);

// jsdom has no ResizeObserver; Recharts' ResponsiveContainer needs one (it draws nothing
// at zero size, so tests read the chart's data table instead).
class NoResizeObserver {
  observe() {}
  unobserve() {}
  disconnect() {}
}
globalThis.ResizeObserver ??= NoResizeObserver;
