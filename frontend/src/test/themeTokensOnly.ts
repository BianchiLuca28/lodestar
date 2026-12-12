import { readdirSync, readFileSync, statSync } from "node:fs";
import { join, relative } from "node:path";

// Code styled with the theme tokens only (ADR 0034), so dark mode is a swap of values: no
// Tailwind palette class (gray-*, blue-*, white…) and no hex colour in a string or a [#…] class.
const PALETTE =
  /\b(?:bg|text|border|ring|outline|fill|stroke|divide|from|to|via|accent|shadow|decoration|placeholder)-(?:gray|neutral|slate|zinc|stone|red|orange|amber|yellow|lime|green|emerald|teal|cyan|sky|blue|indigo|violet|purple|fuchsia|pink|rose|white|black)\b/;
const HEX = /["'([]#[0-9a-fA-F]{3,8}\b/;

function sources(dir: string): string[] {
  return readdirSync(dir).flatMap((name) => {
    const path = join(dir, name);
    if (statSync(path).isDirectory()) return sources(path);
    return /\.tsx?$/.test(name) && !name.includes(".test.") ? [path] : [];
  });
}

/** One test per source file under `dir`, at any depth (tests and `allowed` excluded): no raw
 * colour in it. `allowed` are paths relative to `dir`, with forward slashes. */
export function expectThemeTokensOnly(dir: string, allowed: string[] = []) {
  const files = sources(dir)
    .map((path) => relative(dir, path).replaceAll("\\", "/"))
    .filter((path) => !allowed.includes(path));
  it.each(files)("%s uses theme tokens only", (file) => {
    // comments may cite issues ("(#116)"); only code counts
    const source = readFileSync(join(dir, file), "utf-8")
      .replace(/\/\*[\s\S]*?\*\//g, "")
      .replace(/(^|[^:])\/\/.*$/gm, "$1");
    expect(source).not.toMatch(PALETTE);
    expect(source).not.toMatch(HEX);
  });
}
