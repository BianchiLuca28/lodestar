import { existsSync, readdirSync, readFileSync, statSync } from "node:fs";
import { join, resolve } from "node:path";

// The theme (ADR 0034): every token in both themes, readable colours, nothing loaded from
// outside the app (invariant 4).

const root = resolve(__dirname, "..");
const css = readFileSync(resolve(__dirname, "index.css"), "utf-8");

function block(selector: string): Record<string, string> {
  const body = new RegExp(`(?:^|\\n)${selector.replace(".", "\\.")}\\s*\\{([^}]*)\\}`).exec(css)?.[1];
  if (body === undefined) throw new Error(`no ${selector} block`);
  return Object.fromEntries(
    [...body.matchAll(/--([\w-]+):\s*([^;]+);/g)].map((m) => [m[1], (m[2] ?? "").trim()]),
  );
}

function token(theme: Record<string, string>, name: string): string {
  const value = theme[name];
  if (value === undefined) throw new Error(`no --${name}`);
  return value;
}

const light = block(":root");
const dark = block(".dark");

/** Linear sRGB channels of a #rrggbb colour. */
function linear(hex: string): [number, number, number] {
  const [r, g, b] = [1, 3, 5]
    .map((i) => parseInt(hex.slice(i, i + 2), 16) / 255)
    .map((c) => (c <= 0.04045 ? c / 12.92 : ((c + 0.055) / 1.055) ** 2.4));
  return [r ?? 0, g ?? 0, b ?? 0];
}

function luminance(hex: string): number {
  const [r, g, b] = linear(hex);
  return 0.2126 * r + 0.7152 * g + 0.0722 * b;
}

function contrast(a: string, b: string): number {
  const [x, y] = [luminance(a), luminance(b)];
  return (Math.max(x, y) + 0.05) / (Math.min(x, y) + 0.05);
}

/** OKLCH hue in degrees. */
function hue(hex: string): number {
  const [r, g, b] = linear(hex);
  const l = Math.cbrt(0.4122214708 * r + 0.5363325363 * g + 0.0514459929 * b);
  const m = Math.cbrt(0.2119034982 * r + 0.6806995451 * g + 0.1073969566 * b);
  const s = Math.cbrt(0.0883024619 * r + 0.2817188376 * g + 0.6299787005 * b);
  const a = 1.9779984951 * l - 2.428592205 * m + 0.4505937099 * s;
  const bb = 0.0259040371 * l + 0.7827717662 * m - 0.808675766 * s;
  return ((Math.atan2(bb, a) * 180) / Math.PI + 360) % 360;
}

function hueDistance(a: string, b: string): number {
  const d = Math.abs(hue(a) - hue(b));
  return Math.min(d, 360 - d);
}

it("defines every token for both the light and the dark theme", () => {
  expect(Object.keys(dark).sort()).toEqual(Object.keys(light).sort());
});

describe.each([
  ["light", light],
  ["dark", dark],
])("the %s theme", (_name, theme) => {
  it.each(["foreground", "muted-foreground", "primary", "success", "danger", "warning"])(
    "%s text is readable on the page and on a card (WCAG AA, 4.5:1)",
    (name) => {
      expect(contrast(token(theme, name), token(theme, "background"))).toBeGreaterThanOrEqual(4.5);
      expect(contrast(token(theme, name), token(theme, "card"))).toBeGreaterThanOrEqual(4.5);
    },
  );

  it("text on the primary colour is readable (buttons)", () => {
    expect(contrast(token(theme, "primary-foreground"), token(theme, "primary"))).toBeGreaterThanOrEqual(4.5);
  });

  it("danger is a red clearly apart from the clay accent, so a warning never reads as an accent", () => {
    expect(hueDistance(token(theme, "danger"), token(theme, "primary"))).toBeGreaterThanOrEqual(30);
  });
});

function files(dir: string, ext: string): string[] {
  return readdirSync(dir).flatMap((name) => {
    const path = join(dir, name);
    if (statSync(path).isDirectory()) return files(path, ext);
    return path.endsWith(ext) ? [path] : [];
  });
}

it("loads no font or stylesheet from outside the app (invariant 4)", () => {
  for (const path of [resolve(root, "index.html"), ...files(__dirname, ".css")]) {
    const text = readFileSync(path, "utf-8");
    expect(text, path).not.toMatch(/https?:\/\//);
    expect(text, path).not.toMatch(/@import\s+url\(/);
  }
});

it("has the logo as favicon and home-screen icon", () => {
  const html = readFileSync(resolve(root, "index.html"), "utf-8");
  expect(html).toMatch(/<link rel="icon" type="image\/svg\+xml" href="\/favicon\.svg"/);
  expect(html).toMatch(/<link rel="apple-touch-icon" href="\/apple-touch-icon\.png"/);
  expect(html).toMatch(/<meta name="theme-color"/);
  expect(existsSync(resolve(root, "public/favicon.svg"))).toBe(true);
  expect(existsSync(resolve(root, "public/apple-touch-icon.png"))).toBe(true);
});
