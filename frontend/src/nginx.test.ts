import { readFileSync } from "node:fs";
import { resolve } from "node:path";

import { ApiError, request } from "@/pages/movimenti/useTransactions";

// The app is served by nginx in Docker (`make dev`), in front of the backend: its limits must
// let through what the backend accepts, or uploads fail before reaching it.
const conf = readFileSync(resolve(__dirname, "../nginx.conf"), "utf-8");

it("nginx lets a full-size phone photo through (the backend takes up to 25 MB)", () => {
  const size = /client_max_body_size\s+(\d+)m;/.exec(conf)?.[1];
  expect(Number(size)).toBeGreaterThanOrEqual(25);
});

it("nginx waits longer than the worst receipt read, so a slow one isn't an error (#257)", () => {
  // 300 s for the vision model, then parsing (two tries) and a cold model load
  const read = /proxy_read_timeout\s+(\d+)s;/.exec(conf)?.[1];
  const send = /proxy_send_timeout\s+(\d+)s;/.exec(conf)?.[1];
  expect(Number(read)).toBeGreaterThanOrEqual(900);
  expect(Number(send)).toBeGreaterThanOrEqual(900);
});

it.each([
  [413, "error.tooLarge"],
  [504, "error.timeout"],
  [500, "error.domain"],
])("a %i without the backend's JSON gets a key the UI can explain", async (status, key) => {
  vi.stubGlobal("fetch", () => Promise.resolve(new Response("<html>nginx</html>", { status })));
  const failure = await request("/api/receipts", { method: "POST" }).catch((e: unknown) => e);
  expect(failure).toBeInstanceOf(ApiError);
  expect((failure as ApiError).key).toBe(key);
  vi.unstubAllGlobals();
});
