import { fireEvent, screen, waitFor, within } from "@testing-library/react";

import { mockApi, renderPage, Reply } from "@/test-utils";

import { PortafoglioPage } from "./PortafoglioPage";

const BTP = {
  id: 1,
  ticker: "BTP-15NV32",
  isin: "IT0005494239",
  name: "BTP 15/11/2032",
  asset_class: "govt_bond",
  bucket: "P3",
  price_provider: "borsa_italiana",
  price_symbol: null,
  maturity: "2032-11-15",
  coupon_rate: null,
  coupon_dates: [],
  tax_rate: "0.125",
  last_price: null,
  stale: false,
};
const VWCE = {
  ...BTP,
  id: 2,
  ticker: "VWCE",
  isin: "IE00BK5BQT80",
  name: "Vanguard FTSE All-World",
  asset_class: "equity_etf",
  bucket: "P4",
  maturity: null,
  tax_rate: "0.26",
};

const PREVIEW = {
  value: "9245.00",
  lines: [
    {
      kind: "cash",
      date: "2026-10-29",
      amount: "9280.12",
      from_account: "Broker Orsa",
      to_account: null,
      category: "📊 Investimenti",
      subcategory: "Bond",
      note: "Acquisto BTP 15/11/2032",
      exclude_from_stats: true,
    },
    {
      kind: "fees",
      date: "2026-10-29",
      amount: "2.95",
      from_account: "Broker Orsa",
      to_account: null,
      category: "🏦 Banca",
      subcategory: "Commissioni",
      note: "Commissioni BTP 15/11/2032",
      exclude_from_stats: false,
    },
  ],
};

const TRADE = {
  id: 7,
  date: "2026-10-29",
  instrument_id: 1,
  name: "BTP 15/11/2032",
  asset_class: "govt_bond",
  side: "buy",
  quantity: "10000",
  price: "92.45",
  value: "9245.00",
  accrued_interest: "35.12",
  fees: "2.95",
  taxes: "0.00",
  account: "Broker Orsa",
};

afterEach(() => vi.unstubAllGlobals());

const plain = (s: string | null | undefined) => (s ?? "").replace(/\s/g, " ");

function bodyOf(fetchMock: ReturnType<typeof mockApi>, url: string): Record<string, unknown> {
  const call = fetchMock.mock.calls.findLast(
    ([input, init]) => String(input) === url && init?.method === "POST",
  );
  return JSON.parse(String(call?.[1]?.body)) as Record<string, unknown>;
}

async function openForm() {
  fireEvent.click(await screen.findByRole("button", { name: "Aggiungi operazione" }));
  return screen.findByRole("form", { name: "Operazione" });
}

function type(form: HTMLElement, label: string | RegExp, value: string) {
  fireEvent.change(within(form).getByLabelText(label), { target: { value } });
}

it("is the page's primary action and adapts to bonds, ETFs, buys and sells", async () => {
  mockApi({ "/api/instruments": [BTP, VWCE] });
  renderPage(<PortafoglioPage />, "/portafoglio?sezione=operazioni");
  const form = await openForm();

  expect(within(form).getByLabelText("Conto")).toHaveValue("Broker Orsa");
  expect(within(form).getByLabelText("Nominale (€)")).toBeInTheDocument();
  expect(within(form).getByLabelText("Rateo")).toBeInTheDocument();
  expect(within(form).queryByLabelText("Imposte")).not.toBeInTheDocument();

  fireEvent.click(within(form).getByLabelText("Vendita"));
  expect(within(form).getByLabelText("Imposte")).toBeInTheDocument();

  fireEvent.change(within(form).getByLabelText("Strumento"), { target: { value: "2" } });
  expect(within(form).getByLabelText("Quote")).toBeInTheDocument();
  expect(within(form).queryByLabelText("Rateo")).not.toBeInTheDocument();
});

it("previews the lines computed by the backend, then confirms", async () => {
  const fetchMock = mockApi({
    "/api/instruments": [BTP, VWCE],
    "POST /api/trades/preview": PREVIEW,
    "POST /api/trades": new Reply(201, TRADE),
  });
  renderPage(<PortafoglioPage />, "/portafoglio?sezione=operazioni");
  const form = await openForm();
  type(form, "Data", "29/10/2026");
  type(form, "Nominale (€)", "10.000");
  type(form, "Prezzo", "92,45");
  type(form, "Rateo", "35,12");
  type(form, "Commissioni", "2,95");
  fireEvent.click(within(form).getByRole("button", { name: "Continua" }));

  const preview = await within(form).findByRole("region", { name: "Anteprima" });
  expect(plain(preview.textContent)).toContain("Controvalore: 9.245,00 €");
  expect(plain(preview.textContent)).toContain("9.280,12 € da Broker Orsa");
  expect(plain(preview.textContent)).toContain("📊 Investimenti › Bond");
  expect(preview).toHaveTextContent("escluso dalle statistiche");
  expect(plain(preview.textContent)).toContain("2,95 €");
  expect(bodyOf(fetchMock, "/api/trades/preview")).toEqual({
    date: "2026-10-29",
    instrument_id: 1,
    side: "buy",
    quantity: "10000",
    price: "92.45",
    account: "Broker Orsa",
    accrued_interest: "35.12",
    fees: "2.95",
    taxes: "0.00",
  });

  fireEvent.click(within(form).getByRole("button", { name: "Conferma" }));
  await waitFor(() =>
    expect(screen.queryByRole("form", { name: "Operazione" })).not.toBeInTheDocument(),
  );
  expect(bodyOf(fetchMock, "/api/trades")).toEqual(bodyOf(fetchMock, "/api/trades/preview"));
});

it("shows the backend's error next to its field", async () => {
  mockApi({
    "/api/instruments": [BTP],
    "POST /api/trades/preview": new Reply(422, {
      key: "error.sellMoreThanHeld",
      field: "quantity",
      message: "x",
    }),
  });
  renderPage(<PortafoglioPage />, "/portafoglio?sezione=operazioni");
  const form = await openForm();
  fireEvent.click(within(form).getByLabelText("Vendita"));
  type(form, "Nominale (€)", "5000");
  type(form, "Prezzo", "95");
  fireEvent.click(within(form).getByRole("button", { name: "Continua" }));
  expect(await within(form).findByText(/Vendi più di quanto possiedi/)).toBeInTheDocument();
});

it("checks its own inputs before asking the backend", async () => {
  const fetchMock = mockApi({ "/api/instruments": [BTP] });
  renderPage(<PortafoglioPage />, "/portafoglio?sezione=operazioni");
  const form = await openForm();
  type(form, "Nominale (€)", "abc");
  fireEvent.click(within(form).getByRole("button", { name: "Continua" }));
  expect(await within(form).findByText(/Quantità non valida/)).toBeInTheDocument();
  expect(fetchMock.mock.calls.some(([url]) => String(url).includes("preview"))).toBe(false);
});

it("lists the trades and deletes one after confirming", async () => {
  const fetchMock = mockApi({
    "/api/instruments": [BTP],
    "/api/trades": [TRADE],
    "DELETE /api/trades": new Reply(204),
  });
  renderPage(<PortafoglioPage />, "/portafoglio?sezione=operazioni");

  const table = await screen.findByRole("table", { name: "Operazioni" });
  const [, bond] = within(table).getAllByRole("row");
  expect(plain(bond?.textContent)).toContain("29/10/2026");
  expect(plain(bond?.textContent)).toContain("9.245,00 €");
  expect(bond).toHaveTextContent("Acquisto");

  fireEvent.click(
    within(table).getByRole("button", { name: "Elimina operazione BTP 15/11/2032 del 29/10/2026" }),
  );
  expect(await screen.findByText(/Anche i suoi movimenti/)).toBeInTheDocument();
  fireEvent.click(screen.getByRole("button", { name: "Elimina" }));
  await waitFor(() =>
    expect(
      fetchMock.mock.calls.some(
        ([url, init]) => String(url) === "/api/trades/7" && init?.method === "DELETE",
      ),
    ).toBe(true),
  );
});

it("edits a trade: prefilled, previewed in place of its lines, saved with PUT", async () => {
  const fetchMock = mockApi({
    "/api/instruments": [BTP],
    "/api/trades": [TRADE],
    "POST /api/trades/preview": PREVIEW,
    "PUT /api/trades": TRADE,
  });
  renderPage(<PortafoglioPage />, "/portafoglio?sezione=operazioni");

  const table = await screen.findByRole("table", { name: "Operazioni" });
  fireEvent.click(
    within(table).getByRole("button", {
      name: "Modifica operazione BTP 15/11/2032 del 29/10/2026",
    }),
  );
  const form = await screen.findByRole("form", { name: "Modifica operazione" });
  expect(within(form).getByLabelText("Data")).toHaveValue("29/10/2026");
  expect(within(form).getByLabelText("Nominale (€)")).toHaveValue("10000");
  expect(within(form).getByLabelText("Prezzo")).toHaveValue("92,45");
  expect(within(form).getByLabelText("Rateo")).toHaveValue("35,12");
  expect(within(form).getByLabelText("Commissioni")).toHaveValue("2,95");

  type(form, "Prezzo", "93");
  fireEvent.click(within(form).getByRole("button", { name: "Continua" }));
  const preview = await within(form).findByRole("region", { name: "Anteprima" });
  expect(preview).toHaveTextContent("verranno sostituiti");
  expect(
    fetchMock.mock.calls.some(([url]) => String(url) === "/api/trades/preview?replacing=7"),
  ).toBe(true);

  fireEvent.click(within(form).getByRole("button", { name: "Conferma" }));
  await waitFor(() =>
    expect(
      fetchMock.mock.calls.some(
        ([url, init]) => String(url) === "/api/trades/7" && init?.method === "PUT",
      ),
    ).toBe(true),
  );
  const put = fetchMock.mock.calls.find(([, init]) => init?.method === "PUT");
  expect(JSON.parse(String(put?.[1]?.body))).toMatchObject({ price: "93", quantity: "10000" });
});

it("an unreadable date is caught before the preview", async () => {
  const fetchMock = mockApi({ "/api/instruments": [BTP, VWCE] });
  renderPage(<PortafoglioPage />, "/portafoglio?sezione=operazioni");
  const form = await openForm();
  type(form, "Data", "29/10");
  type(form, "Nominale (€)", "10.000");
  type(form, "Prezzo", "92,45");
  fireEvent.click(within(form).getByRole("button", { name: "Continua" }));
  expect(await within(form).findByText(/Data non valida/)).toBeInTheDocument();
  expect(fetchMock.mock.calls.some(([url]) => String(url).includes("/preview"))).toBe(false);
});
