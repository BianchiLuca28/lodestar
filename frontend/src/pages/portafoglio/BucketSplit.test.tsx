import { screen, within } from "@testing-library/react";

import { mockApi, renderPage } from "@/test-utils";

import { BucketSplit } from "./BucketSplit";

const bucket = (id: string, name: string, value: string, share: string | null) => ({
  id,
  name,
  monthly_contribution: "0.00",
  cash: value,
  investments: "0.00",
  value,
  share,
  target: null,
  status: null,
  monthly_spending: null,
  months_covered: null,
  needed: null,
  progress: null,
  projected: null,
  warning_below: null,
  next_point: null,
});

const BUCKETS = {
  date: "2026-12-02",
  buckets: [
    bucket("P1", "Liquidità", "1800.00", "0.2894"),
    bucket("P2", "Fondo emergenza", "2500.00", "0.4019"),
    bucket("P3", "Casa", "1920.00", "0.3087"),
    bucket("P4", "Lungo termine", "0.00", null),
  ],
};

const plain = (s: string | null | undefined) => (s ?? "").replace(/\s/g, " ");

function split() {
  return screen.findByRole("region", { name: "Come sono divisi i soldi tra i pilastri?" });
}

it("labels one slice per pillar with its name and share", async () => {
  mockApi({ "/api/buckets": BUCKETS });
  renderPage(<BucketSplit showP4 />, "/portafoglio");
  const region = await split();
  const legend = await within(region).findByRole("list");
  expect(within(legend).getAllByRole("listitem").map((li) => plain(li.textContent))).toEqual([
    "P1 · Liquidità 28,9%",
    "P2 · Fondo emergenza 40,2%",
    "P3 · Casa 30,9%",
  ]); // P4 is worth nothing: no slice
});

it("has a table with the same figures for screen readers", async () => {
  mockApi({ "/api/buckets": BUCKETS });
  renderPage(<BucketSplit showP4 />, "/portafoglio");
  const table = await within(await split()).findByRole("table");
  const rows = within(table).getAllByRole("row").map((r) => plain(r.textContent));
  expect(rows[0]).toMatch(/Pilastro.*Valore.*Quota/);
  expect(rows.slice(1)).toEqual([
    expect.stringMatching(/P1 · Liquidità.*1\.800,00 €.*28,9%/),
    expect.stringMatching(/P2 · Fondo emergenza.*2\.500,00 €.*40,2%/),
    expect.stringMatching(/P3 · Casa.*1\.920,00 €.*30,9%/),
  ]);
});

it("with nothing to split, says so instead of a chart", async () => {
  const empty = {
    ...BUCKETS,
    buckets: BUCKETS.buckets.map((b) => ({ ...b, value: "0.00", share: null })),
  };
  mockApi({ "/api/buckets": empty });
  renderPage(<BucketSplit showP4 />, "/portafoglio");
  const region = await split();
  expect(await within(region).findByText(/Nessun valore da dividere/)).toBeInTheDocument();
  expect(within(region).queryByRole("table")).toBeNull();
});

it("with P4 hidden, a note replaces the chart: P4's share would reveal its value", async () => {
  mockApi({ "/api/buckets": BUCKETS });
  renderPage(<BucketSplit showP4={false} />, "/portafoglio");
  const region = await split();
  expect(await within(region).findByText(/quota di P4 ne rivelerebbe il valore/)).toBeInTheDocument();
  expect(within(region).queryByRole("table")).toBeNull();
  expect(within(region).queryByRole("list")).toBeNull();
});
