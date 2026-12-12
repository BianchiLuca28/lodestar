import { readdirSync, readFileSync } from "node:fs";
import { join } from "node:path";

// The shared components use only the theme tokens (ADR 0034), so dark mode is a swap of values.
const PALETTE =
  /\b(?:bg|text|border|ring|outline|fill|stroke|divide|from|to|via|accent|shadow)-(?:gray|neutral|slate|zinc|stone|red|orange|amber|yellow|lime|green|emerald|teal|cyan|sky|blue|indigo|violet|purple|fuchsia|pink|rose|white|black)\b/;

it.each(readdirSync(__dirname).filter((f) => /\.tsx?$/.test(f) && !f.includes(".test.")))(
  "%s uses theme tokens only",
  (file) => {
    const source = readFileSync(join(__dirname, file), "utf-8");
    expect(source).not.toMatch(PALETTE);
    expect(source).not.toMatch(/["'([]#[0-9a-fA-F]{3,8}\b/); // a hex colour in a string or a [#…] class
  },
);
