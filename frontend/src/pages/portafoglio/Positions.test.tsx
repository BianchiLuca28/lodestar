import { fireEvent, screen, within } from "@testing-library/react";

import { mockApi, renderPage } from "@/test-utils";

import { Positions } from "./Positions";

const BOND = {
  instrument_id: 1,
  name: "BTP 15/11/2032",
  asset_class: "govt_bond",
  bucket: "P3",
  quantity: "10000",
  average_price: "92.5000",
  cost: "9250.00",
  last_price: null,
  value: "9250.00",
  pnl: null,
  pnl_pct: null,
};

const ETF = {
  instrument_id: 2,
  name: "Vanguard FTSE All-World",
  asset_class: "equity_etf",
  bucket: "P4",
  quantity: "20",
  average_price: "115.0000",
  cost: "2300.00",
  last_price: { date: "2026-11-27", price: "130", stale: true },
  value: "2600.00",
  pnl: "300.00",
  pnl_pct: "0.1304",
};

const POSITIONS = {
  positions: [BOND, ETF],
  buckets: [
    { bucket: "P3", cost: "9250.00", value: "9250.00", pnl: "0.00", pnl_pct: "0.0000" },
    { bucket: "P4", cost: "2300.00", value: "2600.00", pnl: "300.00", pnl_pct: "0.1304" },
  ],
  total: { cost: "11550.00", value: "11850.00", pnl: "300.00", pnl_pct: "0.0260" },
};

const plain = (s: string | null | undefined) => (s ?? "").replace(/\s/g, " ");

beforeEach(() => {
  try {
    localStorage.clear();
  } catch {
    // no storage in this environment: nothing to clear
  }
});
afterEach(() => vi.unstubAllGlobals());

async function rows() {
  const table = await screen.findByRole("table", { name: "Posizioni" });
  await within(table).findByText("BTP 15/11/2032");
  const [, bond, etf] = within(table).getAllByRole("row");
  return { bond, etf };
}

function totalsRows() {
  const table = screen.getByRole("table", { name: "Totali per pilastro" });
  const [, p3, p4, total] = within(table).getAllByRole("row");
  return { p3, p4, total };
}

it("shows quantity, average cost, last price, value and P/L", async () => {
  mockApi({ "/api/positions": POSITIONS });
  renderPage(<Positions />, "/portafoglio");

  const { bond, etf } = await rows();
  expect(plain(bond?.textContent)).toContain("10.000"); // nominal
  expect(plain(bond?.textContent)).toContain("92,50"); // % of nominal
  expect(bond).toHaveTextContent("al costo"); // no price yet
  expect(plain(bond?.textContent)).toContain("9.250,00 €");
  expect(plain(etf?.textContent)).toContain("115,00");
  expect(plain(etf?.textContent)).toContain("27/11/2026");
  expect(etf).toHaveTextContent("non aggiornato");
  expect(plain(etf?.textContent)).toContain("2.600,00 €");
  expect(plain(etf?.textContent)).toContain("+300,00 €");
  expect(plain(etf?.textContent)).toContain("+13,0%");
  expect(screen.getByText(/commissioni escluse/)).toBeInTheDocument();
});

it("totals per bucket and overall", async () => {
  mockApi({ "/api/positions": POSITIONS });
  renderPage(<Positions />, "/portafoglio");
  await rows();

  const { p3, p4, total } = totalsRows();
  expect(p3).toHaveTextContent("P3 · Casa");
  expect(plain(p4?.textContent)).toContain("2.600,00 €");
  expect(plain(total?.textContent)).toContain("11.850,00 €");
  expect(plain(total?.textContent)).toContain("+2,6%");
});

it("hides P4 value and P/L, and the overall total, and remembers it", async () => {
  mockApi({ "/api/positions": POSITIONS });
  const { unmount } = renderPage(<Positions />, "/portafoglio");
  await rows();

  const toggle = screen.getByRole("checkbox", { name: "Mostra valore e P/L di P4" });
  expect(toggle).toBeChecked();
  fireEvent.click(toggle);

  const { bond, etf } = await rows();
  expect(plain(etf?.textContent)).not.toContain("2.600,00 €");
  expect(plain(etf?.textContent)).not.toContain("+300,00 €");
  expect(plain(bond?.textContent)).toContain("9.250,00 €"); // P3 stays visible
  const { p3, p4, total } = totalsRows();
  expect(plain(p3?.textContent)).toContain("9.250,00 €");
  expect(plain(p4?.textContent)).not.toContain("2.600,00 €");
  expect(plain(total?.textContent)).not.toContain("11.850,00 €");
  expect(total).toHaveTextContent("Nascosto");

  unmount();
  renderPage(<Positions />, "/portafoglio");
  await rows();
  expect(screen.getByRole("checkbox", { name: "Mostra valore e P/L di P4" })).not.toBeChecked();
});

it("says so when nothing is held", async () => {
  mockApi({});
  renderPage(<Positions />, "/portafoglio");
  expect(await screen.findByText(/Nessuna posizione aperta/)).toBeInTheDocument();
});
