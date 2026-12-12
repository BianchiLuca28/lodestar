import { readdirSync, readFileSync, statSync } from "node:fs";
import { join, resolve } from "node:path";

// A <table> ignores sr-only's 1px height and overflow, so a long hidden table still stretches
// the page (Piano's trajectory scrolled far past its end, #225). Hidden tables sit in a div.
function files(dir: string): string[] {
  return readdirSync(dir).flatMap((name) => {
    const path = join(dir, name);
    if (statSync(path).isDirectory()) return files(path);
    return path.endsWith(".tsx") ? [path] : [];
  });
}

it("no table is made screen-reader only by itself", () => {
  const offenders = files(resolve(__dirname)).filter((path) =>
    /<table[^>]*className="[^"]*\bsr-only\b/.test(readFileSync(path, "utf-8")),
  );
  expect(offenders).toEqual([]);
});
