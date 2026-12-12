import { readFileSync } from "node:fs";
import { resolve } from "node:path";

import { colorsFor, OTHER, SERIES } from "./chartTheme";

it("has six series slots in a fixed order, from the theme", () => {
  expect(SERIES).toEqual([1, 2, 3, 4, 5, 6].map((n) => `var(--chart-${String(n)})`));
});

it("defines every slot, the grid and the axis for light and dark", () => {
  const css = readFileSync(resolve(__dirname, "../index.css"), "utf-8");
  const root = /:root\s*\{([^}]*)\}/.exec(css)?.[1] ?? "";
  const dark = /\n\.dark\s*\{([^}]*)\}/.exec(css)?.[1] ?? "";
  for (const name of [...SERIES.map((s) => s.slice(6, -1)), "--chart-grid", "--chart-axis"]) {
    expect(root, name).toContain(`${name}:`);
    expect(dark, name).toContain(`${name}:`);
  }
});

it("gives an entity the same colour whatever else is shown, so a filter never repaints", () => {
  const pillars = ["P1", "P2", "P3", "P4"];
  const colors = colorsFor(pillars); // every pillar the config knows, shown or not
  const shown = ["P1", "P3", "P4"]; // P2 worth nothing this month: no slice
  expect(shown.map((p) => colors[p])).toEqual([SERIES[0], SERIES[2], SERIES[3]]);
});

it("folds a seventh entity into the neutral 'other' colour instead of inventing a hue", () => {
  const colors = colorsFor(["a", "b", "c", "d", "e", "f", "g"]);
  expect(colors.f).toBe(SERIES[5]);
  expect(colors.g).toBe(OTHER);
});
