import { readdirSync, readFileSync } from "node:fs";
import { join } from "node:path";

// Code styled with the theme tokens only (ADR 0034), so dark mode is a swap of values: no
// Tailwind palette class (gray-*, blue-*, white…) and no hex colour in a string or a [#…] class.
const PALETTE =
  /\b(?:bg|text|border|ring|outline|fill|stroke|divide|from|to|via|accent|shadow|decoration)-(?:gray|neutral|slate|zinc|stone|red|orange|amber|yellow|lime|green|emerald|teal|cyan|sky|blue|indigo|violet|purple|fuchsia|pink|rose|white|black)\b/;
const HEX = /["'([]#[0-9a-fA-F]{3,8}\b/;

/** One test per source file in `dir` (tests excluded): no raw colour in it. */
export function expectThemeTokensOnly(dir: string) {
  const sources = readdirSync(dir).filter((f) => /\.tsx?$/.test(f) && !f.includes(".test."));
  it.each(sources)("%s uses theme tokens only", (file) => {
    // comments may cite issues ("(#116)"); only code counts
    const source = readFileSync(join(dir, file), "utf-8")
      .replace(/\/\*[\s\S]*?\*\//g, "")
      .replace(/(^|[^:])\/\/.*$/gm, "$1");
    expect(source).not.toMatch(PALETTE);
    expect(source).not.toMatch(HEX);
  });
}
