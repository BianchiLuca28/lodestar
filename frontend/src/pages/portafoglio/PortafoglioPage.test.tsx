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
  coupon_rate: "0.025",
  coupon_dates: ["05-15", "11-15"],
  tax_rate: "0.125",
};

const VWCE = {
  id: 2,
  ticker: "VWCE",
  isin: "IE00BK5BQT80",
  name: "Vanguard FTSE All-World",
  asset_class: "equity_etf",
  bucket: "P4",
  price_provider: "yfinance",
  price_symbol: "VWCE.DE",
  maturity: null,
  coupon_rate: null,
  coupon_dates: [],
  tax_rate: "0.26",
};

afterEach(() => vi.unstubAllGlobals());

function bodyOf(fetchMock: ReturnType<typeof mockApi>, method: string): Record<string, unknown> {
  const call = fetchMock.mock.calls.find(
    ([url, init]) => String(url).startsWith("/api/instruments") && init?.method === method,
  );
  return JSON.parse(String(call?.[1]?.body)) as Record<string, unknown>;
}

function form() {
  return screen.getByRole("form", { name: "Strumento" });
}

/** The form opens once the config (buckets) has loaded. */
function openForm() {
  return screen.findByRole("form", { name: "Strumento" });
}

it("lists the instruments with their identifiers, bucket and price source", async () => {
  mockApi({ "/api/instruments": [BTP, VWCE] });
  renderPage(<PortafoglioPage />, "/portafoglio");

  const table = await screen.findByRole("table", { name: "Strumenti" });
  await within(table).findByText("BTP 15/11/2032");
  const [, bond, etf] = within(table).getAllByRole("row");
  expect(bond).toHaveTextContent("BTP-15NV32");
  expect(bond).toHaveTextContent("IT0005494239");
  expect(bond).toHaveTextContent("Titolo di Stato");
  expect(bond).toHaveTextContent("P3 · Casa");
  expect(bond).toHaveTextContent("Borsa Italiana");
  expect(etf).toHaveTextContent("yfinance (VWCE.DE)");
});

it("adds an ETF priced by yfinance; bond fields stay hidden", async () => {
  const fetchMock = mockApi({ "/api/instruments": [], "POST /api/instruments": VWCE });
  renderPage(<PortafoglioPage />, "/portafoglio");

  fireEvent.click(await screen.findByRole("button", { name: "Aggiungi strumento" }));
  const f = await openForm();
  expect(within(f).queryByLabelText("Scadenza")).toBeNull();
  expect(within(f).queryByLabelText("Simbolo yfinance")).toBeNull(); // manual by default

  fireEvent.change(within(f).getByLabelText("Nome"), {
    target: { value: "Vanguard FTSE All-World" },
  });
  fireEvent.change(within(f).getByLabelText("Ticker"), { target: { value: "VWCE" } });
  fireEvent.change(within(f).getByLabelText("ISIN"), { target: { value: "IE00BK5BQT80" } });
  fireEvent.change(within(f).getByLabelText("Tipo"), { target: { value: "equity_etf" } });
  fireEvent.change(within(f).getByLabelText("Pilastro"), { target: { value: "P4" } });
  fireEvent.change(within(f).getByLabelText("Fonte del prezzo"), {
    target: { value: "yfinance" },
  });
  fireEvent.change(within(f).getByLabelText("Simbolo yfinance"), {
    target: { value: "VWCE.DE" },
  });
  fireEvent.click(within(f).getByRole("button", { name: "Salva" }));

  await waitFor(() => expect(screen.queryByRole("form", { name: "Strumento" })).toBeNull());
  expect(bodyOf(fetchMock, "POST")).toEqual({
    ticker: "VWCE",
    isin: "IE00BK5BQT80",
    name: "Vanguard FTSE All-World",
    asset_class: "equity_etf",
    bucket: "P4",
    price_provider: "yfinance",
    price_symbol: "VWCE.DE",
    maturity: null,
    coupon_rate: null,
    coupon_dates: [],
  });
});

it("a bond shows maturity and coupon, typed the Italian way", async () => {
  const fetchMock = mockApi({ "/api/instruments": [], "POST /api/instruments": BTP });
  renderPage(<PortafoglioPage />, "/portafoglio");

  fireEvent.click(await screen.findByRole("button", { name: "Aggiungi strumento" }));
  const f = await openForm();
  fireEvent.change(within(f).getByLabelText("Tipo"), { target: { value: "govt_bond" } });
  fireEvent.change(within(f).getByLabelText("Nome"), { target: { value: "BTP 15/11/2032" } });
  fireEvent.change(within(f).getByLabelText("ISIN"), { target: { value: "IT0005494239" } });
  fireEvent.change(within(f).getByLabelText("Pilastro"), { target: { value: "P3" } });
  fireEvent.change(within(f).getByLabelText("Scadenza"), { target: { value: "2032-11-15" } });
  fireEvent.change(within(f).getByLabelText("Cedola annua (%)"), { target: { value: "2,5" } });
  fireEvent.change(within(f).getByLabelText("Date cedola"), {
    target: { value: "15/05, 15/11" },
  });
  fireEvent.click(within(f).getByRole("button", { name: "Salva" }));

  await waitFor(() => expect(screen.queryByRole("form", { name: "Strumento" })).toBeNull());
  expect(bodyOf(fetchMock, "POST")).toMatchObject({
    asset_class: "govt_bond",
    maturity: "2032-11-15",
    coupon_rate: "0.025",
    coupon_dates: ["05-15", "11-15"],
  });
});

it("unreadable coupon dates are caught before sending", async () => {
  const fetchMock = mockApi({ "/api/instruments": [BTP] });
  renderPage(<PortafoglioPage />, "/portafoglio");
  fireEvent.click(await screen.findByRole("button", { name: "Modifica BTP 15/11/2032" }));
  await openForm();
  fireEvent.change(within(form()).getByLabelText("Date cedola"), {
    target: { value: "15 maggio" },
  });
  fireEvent.click(within(form()).getByRole("button", { name: "Salva" }));
  expect(await within(form()).findByText(/giorno\/mese/)).toBeInTheDocument();
  expect(fetchMock.mock.calls.some(([, init]) => init?.method === "PATCH")).toBe(false);
});

it("edits an instrument: ISIN and type are fixed, the rest is sent", async () => {
  const fetchMock = mockApi({
    "/api/instruments": [BTP, VWCE],
    "PATCH /api/instruments": { ...BTP, price_provider: "tradegate" },
  });
  renderPage(<PortafoglioPage />, "/portafoglio");

  fireEvent.click(await screen.findByRole("button", { name: "Modifica BTP 15/11/2032" }));
  const f = await openForm();
  expect(within(f).getByLabelText("ISIN")).toBeDisabled();
  expect(within(f).getByLabelText("Tipo")).toBeDisabled();
  expect(within(f).getByLabelText("Cedola annua (%)")).toHaveValue("2,5");
  expect(within(f).getByLabelText("Date cedola")).toHaveValue("15/05, 15/11");

  fireEvent.change(within(f).getByLabelText("Fonte del prezzo"), {
    target: { value: "tradegate" },
  });
  fireEvent.click(within(f).getByRole("button", { name: "Salva" }));

  await waitFor(() => expect(screen.queryByRole("form", { name: "Strumento" })).toBeNull());
  const call = fetchMock.mock.calls.find(([, init]) => init?.method === "PATCH");
  expect(String(call?.[0])).toBe("/api/instruments/1");
  expect(bodyOf(fetchMock, "PATCH")).toEqual({
    ticker: "BTP-15NV32",
    name: "BTP 15/11/2032",
    bucket: "P3",
    price_provider: "tradegate",
    price_symbol: null,
    maturity: "2032-11-15",
    coupon_rate: "0.025",
    coupon_dates: ["05-15", "11-15"],
  });
});

it("shows the API's error under its field", async () => {
  mockApi({
    "/api/instruments": [],
    "POST /api/instruments": new Reply(422, {
      key: "error.invalidIsin",
      field: "isin",
      message: "bad",
    }),
  });
  renderPage(<PortafoglioPage />, "/portafoglio");
  fireEvent.click(await screen.findByRole("button", { name: "Aggiungi strumento" }));
  await openForm();
  fireEvent.change(within(form()).getByLabelText("Nome"), { target: { value: "X" } });
  fireEvent.change(within(form()).getByLabelText("ISIN"), { target: { value: "IE00BK5BQT81" } });
  fireEvent.click(within(form()).getByRole("button", { name: "Salva" }));

  const isin = within(form()).getByLabelText("ISIN");
  await waitFor(() => expect(isin).toHaveAccessibleDescription(/ISIN non valido/));
});

it("without instruments explains what to do", async () => {
  mockApi({ "/api/instruments": [] });
  renderPage(<PortafoglioPage />, "/portafoglio");
  expect(await screen.findByText(/Nessuno strumento/)).toBeInTheDocument();
});
