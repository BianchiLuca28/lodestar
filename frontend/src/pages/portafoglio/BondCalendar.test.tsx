import { fireEvent, screen, within } from "@testing-library/react";

import { mockApi, renderPage } from "@/test-utils";

import { PortafoglioPage } from "./PortafoglioPage";

const BOND = {
  ticker: null,
  asset_class: "govt_bond",
  bucket: "P3",
  price_provider: "manual",
  price_symbol: null,
  coupon_kind: "fixed",
  coupon_rate: "0.0315",
  coupon_dates: ["05-15", "11-15"],
  coupon_steps: [],
  tax_rate: "0.125",
  last_price: null,
  stale: false,
};
const BTP = { ...BOND, id: 1, isin: "IT0005494239", name: "BTP 15/11/2031", maturity: "2031-11-15" };
const OLD = {
  ...BOND,
  id: 3,
  isin: "IT0005436693",
  name: "BTP 01/08/2026",
  maturity: "2026-08-01",
  coupon_kind: null,
  coupon_rate: null,
  coupon_dates: [],
};

const coupon = (date: string) => ({
  date,
  instrument_id: 1,
  name: "BTP 15/11/2031",
  nominal: "10000",
  rate: "0.0315",
  gross: "157.50",
  net: "137.81",
});

const CALENDAR = {
  coupons: [coupon("2027-05-15"), coupon("2027-11-15")],
  maturities: [
    {
      instrument_id: 3,
      name: "BTP 01/08/2026",
      date: "2026-08-01",
      days_left: -122,
      matured: true,
      holdings: [{ account: "Banca Aurora", nominal: "1000" }],
    },
    {
      instrument_id: 1,
      name: "BTP 15/11/2031",
      date: "2031-11-15",
      days_left: 1810,
      matured: false,
      holdings: [{ account: "Banca Aurora", nominal: "10000" }],
    },
  ],
  incomplete: [{ instrument_id: 3, name: "BTP 01/08/2026" }],
  gross_total: "315.00",
  net_total: "275.62",
};

const plain = (s: string | null | undefined) => (s ?? "").replace(/\s/g, " ");

function section() {
  return screen.findByRole("region", { name: "Scadenze e cedole" });
}

it("lists the next coupons gross and net, with the 12-month totals", async () => {
  mockApi({ "/api/instruments": [BTP, OLD], "/api/bonds/calendar": CALENDAR });
  renderPage(<PortafoglioPage />, "/portafoglio?sezione=scadenze");
  const s = await section();
  const table = await within(s).findByRole("table", { name: "Prossime cedole" });
  const rows = within(table).getAllByRole("row");
  expect(plain(rows[1]?.textContent)).toContain("15/05/2027");
  expect(plain(rows[1]?.textContent)).toContain("BTP 15/11/2031");
  expect(plain(rows[1]?.textContent)).toContain("10.000");
  expect(plain(rows[1]?.textContent)).toContain("3,15%");
  expect(plain(rows[1]?.textContent)).toContain("157,50 €");
  expect(plain(rows[1]?.textContent)).toContain("137,81 €");
  expect(plain(within(table).getByText(/Totale 12 mesi/).closest("tr")?.textContent)).toContain(
    "275,62 €",
  );
});

it("lists maturities with the days left", async () => {
  mockApi({ "/api/instruments": [BTP, OLD], "/api/bonds/calendar": CALENDAR });
  renderPage(<PortafoglioPage />, "/portafoglio?sezione=scadenze");
  const s = await section();
  const table = await within(s).findByRole("table", { name: "Scadenze" });
  expect(plain(within(table).getByText("BTP 15/11/2031").closest("tr")?.textContent)).toContain(
    "tra 1810 giorni",
  );
  expect(within(table).getByText("BTP 01/08/2026").closest("tr")).toHaveTextContent("Scaduto");
});

it("a bond to complete has a hint and opens its instrument form", async () => {
  mockApi({ "/api/instruments": [BTP, OLD], "/api/bonds/calendar": CALENDAR });
  renderPage(<PortafoglioPage />, "/portafoglio?sezione=scadenze");
  const s = await section();
  expect(await within(s).findByText(/senza tipo di cedola/)).toBeInTheDocument();
  fireEvent.click(within(s).getByRole("button", { name: "Completa i dati di BTP 01/08/2026" }));
  const f = await screen.findByRole("form", { name: "Strumento" });
  expect(within(f).getByLabelText("Nome")).toHaveValue("BTP 01/08/2026");
});

it("a matured bond opens a sale at 100 of what the account holds, on its maturity", async () => {
  mockApi({ "/api/instruments": [BTP, OLD], "/api/bonds/calendar": CALENDAR });
  renderPage(<PortafoglioPage />, "/portafoglio?sezione=scadenze");
  const s = await section();
  fireEvent.click(
    await within(s).findByRole("button", {
      name: "Registra il rimborso di BTP 01/08/2026 su Banca Aurora",
    }),
  );
  const f = await screen.findByRole("form", { name: "Operazione" });
  expect(within(f).getByLabelText("Data")).toHaveValue("01/08/2026");
  expect(within(f).getByLabelText("Strumento")).toHaveValue("3");
  expect(within(f).getByLabelText("Vendita")).toBeChecked();
  expect(within(f).getByLabelText("Nominale (€)")).toHaveValue("1000");
  expect(within(f).getByLabelText(/^Prezzo/)).toHaveValue("100");
  expect(within(f).getByLabelText("Conto")).toHaveValue("Banca Aurora");
  expect(within(f).getByText(/imposte trattenute/)).toBeInTheDocument();
});

it("without bonds held, says so", async () => {
  mockApi({ "/api/instruments": [] });
  renderPage(<PortafoglioPage />, "/portafoglio?sezione=scadenze");
  const s = await section();
  expect(await within(s).findByText(/Nessun titolo di Stato/)).toBeInTheDocument();
});
