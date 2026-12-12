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
  coupon_kind: "fixed",
  coupon_rate: "0.025",
  coupon_dates: ["05-15", "11-15"],
  coupon_steps: [],
  tax_rate: "0.125",
  last_price: { date: "2026-11-27", price: "98.4512", source: "manual" },
  stale: false,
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
  coupon_kind: null,
  coupon_rate: null,
  coupon_dates: [],
  coupon_steps: [],
  tax_rate: "0.26",
  last_price: { date: "2026-11-10", price: "142.35", source: "yfinance" },
  stale: true,
};

afterEach(() => vi.unstubAllGlobals());

const plain = (s: string | null | undefined) => (s ?? "").replace(/\s/g, " ");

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
  renderPage(<PortafoglioPage />, "/portafoglio?sezione=strumenti");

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
  renderPage(<PortafoglioPage />, "/portafoglio?sezione=strumenti");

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
    coupon_kind: null,
    coupon_rate: null,
    coupon_dates: [],
    coupon_steps: [],
  });
});

it("a bond shows maturity and coupon, typed the Italian way", async () => {
  const fetchMock = mockApi({ "/api/instruments": [], "POST /api/instruments": BTP });
  renderPage(<PortafoglioPage />, "/portafoglio?sezione=strumenti");

  fireEvent.click(await screen.findByRole("button", { name: "Aggiungi strumento" }));
  const f = await openForm();
  fireEvent.change(within(f).getByLabelText("Tipo"), { target: { value: "govt_bond" } });
  fireEvent.change(within(f).getByLabelText("Nome"), { target: { value: "BTP 15/11/2032" } });
  fireEvent.change(within(f).getByLabelText("ISIN"), { target: { value: "IT0005494239" } });
  fireEvent.change(within(f).getByLabelText("Pilastro"), { target: { value: "P3" } });
  fireEvent.change(within(f).getByLabelText("Scadenza"), { target: { value: "15/11/2032" } });
  fireEvent.change(within(f).getByLabelText("Tipo di cedola"), { target: { value: "fixed" } });
  fireEvent.change(within(f).getByLabelText("Cedola annua (%)"), { target: { value: "2,5" } });
  fireEvent.change(within(f).getByLabelText("Date cedola"), {
    target: { value: "15/05, 15/11" },
  });
  fireEvent.click(within(f).getByRole("button", { name: "Salva" }));

  await waitFor(() => expect(screen.queryByRole("form", { name: "Strumento" })).toBeNull());
  expect(bodyOf(fetchMock, "POST")).toMatchObject({
    asset_class: "govt_bond",
    maturity: "2032-11-15",
    coupon_kind: "fixed",
    coupon_rate: "0.025",
    coupon_dates: ["05-15", "11-15"],
    coupon_steps: [],
  });
});

/** A new bond, filled in up to its maturity. */
async function newBond() {
  fireEvent.click(await screen.findByRole("button", { name: "Aggiungi strumento" }));
  const f = await openForm();
  fireEvent.change(within(f).getByLabelText("Tipo"), { target: { value: "govt_bond" } });
  fireEvent.change(within(f).getByLabelText("Nome"), { target: { value: "Bund 2032" } });
  fireEvent.change(within(f).getByLabelText("ISIN"), { target: { value: "DE0001102580" } });
  fireEvent.change(within(f).getByLabelText("Scadenza"), { target: { value: "15/02/2032" } });
  return f;
}

function step(f: HTMLElement, n: number, start: string, rate: string) {
  fireEvent.change(within(f).getByLabelText(`Dal (gradino ${n})`), { target: { value: start } });
  fireEvent.change(within(f).getByLabelText(`Cedola annua % (gradino ${n})`), {
    target: { value: rate },
  });
}

it("a bond's coupon starts to complete, with no rate or dates to fill in", async () => {
  const fetchMock = mockApi({ "/api/instruments": [], "POST /api/instruments": BTP });
  renderPage(<PortafoglioPage />, "/portafoglio?sezione=strumenti");
  const f = await newBond();
  expect(within(f).getByLabelText("Tipo di cedola")).toHaveValue("");
  expect(within(f).queryByLabelText("Cedola annua (%)")).toBeNull();
  fireEvent.click(within(f).getByRole("button", { name: "Salva" }));
  await waitFor(() => expect(screen.queryByRole("form", { name: "Strumento" })).toBeNull());
  expect(bodyOf(fetchMock, "POST")).toMatchObject({
    coupon_kind: null,
    coupon_rate: null,
    coupon_dates: [],
    coupon_steps: [],
  });
});

it("a zero-coupon bond has no rate, dates or steps", async () => {
  const fetchMock = mockApi({ "/api/instruments": [], "POST /api/instruments": BTP });
  renderPage(<PortafoglioPage />, "/portafoglio?sezione=strumenti");
  const f = await newBond();
  fireEvent.change(within(f).getByLabelText("Tipo di cedola"), { target: { value: "zero" } });
  expect(within(f).queryByLabelText("Cedola annua (%)")).toBeNull();
  expect(within(f).queryByLabelText("Date cedola")).toBeNull();
  fireEvent.click(within(f).getByRole("button", { name: "Salva" }));
  await waitFor(() => expect(screen.queryByRole("form", { name: "Strumento" })).toBeNull());
  expect(bodyOf(fetchMock, "POST")).toMatchObject({
    coupon_kind: "zero",
    coupon_rate: null,
    coupon_dates: [],
    coupon_steps: [],
  });
});

it("a step-up bond takes its dates and one row per step", async () => {
  const fetchMock = mockApi({ "/api/instruments": [], "POST /api/instruments": BTP });
  renderPage(<PortafoglioPage />, "/portafoglio?sezione=strumenti");
  const f = await newBond();
  fireEvent.change(within(f).getByLabelText("Tipo di cedola"), { target: { value: "step_up" } });
  expect(within(f).queryByLabelText("Cedola annua (%)")).toBeNull();
  fireEvent.change(within(f).getByLabelText("Date cedola"), { target: { value: "15/02, 15/08" } });
  step(f, 1, "15/02/2026", "2");
  step(f, 2, "15/02/2029", "2,75");
  fireEvent.click(within(f).getByRole("button", { name: "Aggiungi gradino" }));
  step(f, 3, "15/02/2031", "3,5");
  fireEvent.click(within(f).getByRole("button", { name: "Salva" }));
  await waitFor(() => expect(screen.queryByRole("form", { name: "Strumento" })).toBeNull());
  expect(bodyOf(fetchMock, "POST")).toMatchObject({
    coupon_kind: "step_up",
    coupon_rate: null,
    coupon_dates: ["02-15", "08-15"],
    coupon_steps: [
      { start: "2026-02-15", rate: "0.02" },
      { start: "2029-02-15", rate: "0.0275" },
      { start: "2031-02-15", rate: "0.035" },
    ],
  });
});

it("an incomplete step is caught before sending, and a step can be removed", async () => {
  const fetchMock = mockApi({ "/api/instruments": [] });
  renderPage(<PortafoglioPage />, "/portafoglio?sezione=strumenti");
  const f = await newBond();
  fireEvent.change(within(f).getByLabelText("Tipo di cedola"), { target: { value: "step_up" } });
  fireEvent.click(within(f).getByRole("button", { name: "Aggiungi gradino" }));
  fireEvent.click(within(f).getByRole("button", { name: "Rimuovi gradino 3" }));
  expect(within(f).queryByLabelText("Dal (gradino 3)")).toBeNull();
  fireEvent.change(within(f).getByLabelText("Dal (gradino 1)"), {
    target: { value: "15/02/2026" },
  });
  fireEvent.click(within(f).getByRole("button", { name: "Salva" }));
  expect(await within(f).findByText(/Ogni gradino/)).toBeInTheDocument();
  expect(fetchMock.mock.calls.some(([, init]) => init?.method === "POST")).toBe(false);
});

it("editing a step-up bond shows its steps", async () => {
  const stepUp = {
    ...BTP,
    coupon_kind: "step_up",
    coupon_rate: null,
    coupon_steps: [
      { start: "2026-11-15", rate: "0.02" },
      { start: "2029-11-15", rate: "0.03" },
    ],
  };
  mockApi({ "/api/instruments": [stepUp] });
  renderPage(<PortafoglioPage />, "/portafoglio?sezione=strumenti");
  fireEvent.click(await screen.findByRole("button", { name: "Modifica BTP 15/11/2032" }));
  const f = await openForm();
  expect(within(f).getByLabelText("Tipo di cedola")).toHaveValue("step_up");
  expect(within(f).getByLabelText("Dal (gradino 2)")).toHaveValue("15/11/2029");
  expect(within(f).getByLabelText("Cedola annua % (gradino 2)")).toHaveValue("3");
});

it("the list shows each bond's coupon kind", async () => {
  const zero = { ...BTP, id: 3, name: "Bund 2032", coupon_kind: "zero", coupon_rate: null };
  mockApi({ "/api/instruments": [BTP, zero, VWCE] });
  renderPage(<PortafoglioPage />, "/portafoglio?sezione=strumenti");
  const cell = await screen.findByText("Fissa 2,5%");
  expect(cell.closest("tr")).toHaveTextContent("BTP 15/11/2032");
  expect(screen.getByText("Zero coupon").closest("tr")).toHaveTextContent("Bund 2032");
});

it("unreadable coupon dates are caught before sending", async () => {
  const fetchMock = mockApi({ "/api/instruments": [BTP] });
  renderPage(<PortafoglioPage />, "/portafoglio?sezione=strumenti");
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
    "PATCH /api/instruments": { ...BTP, price_provider: "manual" },
  });
  renderPage(<PortafoglioPage />, "/portafoglio?sezione=strumenti");

  fireEvent.click(await screen.findByRole("button", { name: "Modifica BTP 15/11/2032" }));
  const f = await openForm();
  expect(within(f).getByLabelText("ISIN")).toBeDisabled();
  expect(within(f).getByLabelText("Tipo")).toBeDisabled();
  expect(within(f).getByLabelText("Cedola annua (%)")).toHaveValue("2,5");
  expect(within(f).getByLabelText("Date cedola")).toHaveValue("15/05, 15/11");

  fireEvent.change(within(f).getByLabelText("Fonte del prezzo"), {
    target: { value: "manual" },
  });
  fireEvent.click(within(f).getByRole("button", { name: "Salva" }));

  await waitFor(() => expect(screen.queryByRole("form", { name: "Strumento" })).toBeNull());
  const call = fetchMock.mock.calls.find(([, init]) => init?.method === "PATCH");
  expect(String(call?.[0])).toBe("/api/instruments/1");
  expect(bodyOf(fetchMock, "PATCH")).toEqual({
    ticker: "BTP-15NV32",
    name: "BTP 15/11/2032",
    bucket: "P3",
    price_provider: "manual",
    price_symbol: null,
    maturity: "2032-11-15",
    coupon_kind: "fixed",
    coupon_rate: "0.025",
    coupon_dates: ["05-15", "11-15"],
    coupon_steps: [],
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
  renderPage(<PortafoglioPage />, "/portafoglio?sezione=strumenti");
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
  renderPage(<PortafoglioPage />, "/portafoglio?sezione=strumenti");
  expect(await screen.findByText(/Nessuno strumento/)).toBeInTheDocument();
});


// Prices (issue #98)

it("shows each instrument's last price and date, marking stale ones", async () => {
  mockApi({ "/api/instruments": [BTP, { ...VWCE, last_price: null, stale: false }] });
  renderPage(<PortafoglioPage />, "/portafoglio?sezione=strumenti");
  const table = await screen.findByRole("table", { name: "Strumenti" });
  await within(table).findByText("BTP 15/11/2032");
  const [, bond, etf] = within(table).getAllByRole("row");
  expect(plain(bond?.textContent)).toContain("98,4512");
  expect(plain(bond?.textContent)).toContain("27/11/2026");
  expect(etf).toHaveTextContent("Nessun prezzo");
});

it("a price older than a week is marked as not up to date", async () => {
  mockApi({ "/api/instruments": [VWCE] });
  renderPage(<PortafoglioPage />, "/portafoglio?sezione=strumenti");
  const table = await screen.findByRole("table", { name: "Strumenti" });
  const row = (await within(table).findByText("Vanguard FTSE All-World")).closest("tr");
  expect(plain(row?.textContent ?? "")).toContain("142,35 €");
  expect(within(row as HTMLElement).getByText("non aggiornato")).toBeInTheDocument();
});

it("enters a bond price by hand, in % of nominal", async () => {
  const fetchMock = mockApi({
    "/api/instruments": [BTP],
    "POST /api/instruments/1/prices": { date: "2026-11-30", price: "98.7", source: "manual" },
  });
  renderPage(<PortafoglioPage />, "/portafoglio?sezione=strumenti");
  fireEvent.click(await screen.findByRole("button", { name: "Inserisci prezzo BTP 15/11/2032" }));
  const f = await screen.findByRole("form", { name: "Prezzo di BTP 15/11/2032" });
  expect(within(f).getByText(/% del nominale/)).toBeInTheDocument();
  fireEvent.change(within(f).getByLabelText("Data"), { target: { value: "30/11/2026" } });
  fireEvent.change(within(f).getByLabelText("Prezzo"), { target: { value: "98,70" } });
  fireEvent.click(within(f).getByRole("button", { name: "Salva" }));

  await waitFor(() => expect(screen.queryByRole("form", { name: /Prezzo di/ })).toBeNull());
  const call = fetchMock.mock.calls.find(([, init]) => init?.method === "POST");
  expect(String(call?.[0])).toBe("/api/instruments/1/prices");
  expect(JSON.parse(String(call?.[1]?.body))).toEqual({ date: "2026-11-30", price: "98.7" });
});

it("an unreadable price is caught before sending", async () => {
  const fetchMock = mockApi({ "/api/instruments": [VWCE] });
  renderPage(<PortafoglioPage />, "/portafoglio?sezione=strumenti");
  fireEvent.click(
    await screen.findByRole("button", { name: "Inserisci prezzo Vanguard FTSE All-World" }),
  );
  const f = await screen.findByRole("form", { name: "Prezzo di Vanguard FTSE All-World" });
  expect(within(f).getByText(/€ per quota/)).toBeInTheDocument();
  fireEvent.change(within(f).getByLabelText("Prezzo"), { target: { value: "12,345678" } });
  fireEvent.click(within(f).getByRole("button", { name: "Salva" }));
  expect(await within(f).findByText(/Prezzo non valido/)).toBeInTheDocument();
  expect(fetchMock.mock.calls.some(([, init]) => init?.method === "POST")).toBe(false);
});

it("an unreadable price date is caught before sending", async () => {
  const fetchMock = mockApi({ "/api/instruments": [BTP] });
  renderPage(<PortafoglioPage />, "/portafoglio?sezione=strumenti");
  fireEvent.click(await screen.findByRole("button", { name: "Inserisci prezzo BTP 15/11/2032" }));
  const f = await screen.findByRole("form", { name: "Prezzo di BTP 15/11/2032" });
  fireEvent.change(within(f).getByLabelText("Data"), { target: { value: "30/13/2026" } });
  fireEvent.change(within(f).getByLabelText("Prezzo"), { target: { value: "98,70" } });
  fireEvent.click(within(f).getByRole("button", { name: "Salva" }));
  expect(await within(f).findByText(/Data non valida/)).toBeInTheDocument();
  expect(fetchMock.mock.calls.some(([, init]) => init?.method === "POST")).toBe(false);
});

it("an unreadable maturity is caught before sending", async () => {
  const fetchMock = mockApi({ "/api/instruments": [] });
  renderPage(<PortafoglioPage />, "/portafoglio?sezione=strumenti");
  const f = await newBond();
  fireEvent.change(within(f).getByLabelText("Scadenza"), { target: { value: "15/02/32x" } });
  fireEvent.click(within(f).getByRole("button", { name: "Salva" }));
  expect(await within(f).findByText(/Data non valida/)).toBeInTheDocument();
  expect(fetchMock.mock.calls.some(([, init]) => init?.method === "POST")).toBe(false);
});

it("shows the detail in tabs, the chosen one kept in the URL (#223)", async () => {
  mockApi({ "/api/instruments": [] });
  renderPage(<PortafoglioPage />, "/portafoglio");
  const tabs = await screen.findByRole("tablist", { name: "Dettagli del portafoglio" });
  expect(within(tabs).getByRole("tab", { name: "Posizioni" })).toHaveAttribute("aria-selected", "true");

  const instruments = within(tabs).getByRole("tab", { name: "Strumenti" });
  fireEvent.mouseDown(instruments); // Radix selects a tab on mouse down
  fireEvent.click(instruments);
  await waitFor(() => expect(screen.getByTestId("location")).toHaveTextContent("sezione=strumenti"));
  expect(await screen.findByText(/Nessuno strumento ancora/)).toBeInTheDocument();
});
