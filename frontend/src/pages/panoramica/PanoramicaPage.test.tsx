import { fireEvent, screen, waitFor, within } from "@testing-library/react";

import { lastCall, mockApi, renderPage } from "@/test-utils";

import { PanoramicaPage } from "./PanoramicaPage";

const plain = (s: string | null) => (s ?? "").replace(/\s/g, " ");

const MARCH = {
  month: "2026-03",
  income: "2000.00",
  expenses: "560.00",
  saved: "1440.00",
  savings_rate: "0.7200",
  savings_rate_12m: "0.4815",
  discretionary: "412.50",
  cap: "550.00",
};

const CATEGORIES = {
  period: "month",
  start: "2026-03-01",
  end: "2026-03-31",
  categories: [
    { category: "🏡 Affitto", spent: "500.00" },
    { category: "🍝 Ristoranti", spent: "40.00" },
  ],
};

const TRIPS = [
  { tag: "Vacanza Zante - 2026", spent: "920.00", first_day: "2026-08-03", last_day: "2026-08-09" },
  { tag: "Vacanza Lisbona - 2025", spent: "345.00", first_day: "2025-05-02", last_day: "2025-05-06" },
];

const ROUTES = {
  "/api/overview/month": MARCH,
  "/api/overview/categories": CATEGORIES,
  "/api/overview/trips": TRIPS,
};

afterEach(() => vi.unstubAllGlobals());

function card(name: string) {
  return screen.getByRole("group", { name });
}

it("shows the month's figures in Italian format", async () => {
  mockApi({ "/api/overview/month": MARCH });
  renderPage(<PanoramicaPage />, "/?month=2026-03");

  await screen.findByRole("group", { name: "Entrate" });
  expect(plain(card("Entrate").textContent)).toContain("2.000,00 €");
  expect(plain(card("Uscite").textContent)).toContain("560,00 €");
  expect(plain(card("Risparmiato").textContent)).toContain("1.440,00 €");
  expect(plain(card("Tasso di risparmio").textContent)).toContain("72,0%");
  expect(plain(card("Tasso di risparmio").textContent)).toContain("48,2%");
});

it("shows discretionary spending against the cap", async () => {
  mockApi({ "/api/overview/month": MARCH });
  renderPage(<PanoramicaPage />, "/?month=2026-03");

  const bar = await screen.findByRole("progressbar", { name: "Spese discrezionali" });
  expect(bar).toHaveAttribute("aria-valuenow", "412.5");
  expect(bar).toHaveAttribute("aria-valuemax", "550");
  const group = card("Spese discrezionali");
  expect(plain(group.textContent)).toContain("412,50 €");
  expect(plain(group.textContent)).toContain("550,00 €");
  expect(plain(group.textContent)).toContain("137,50 €"); // left this month
  expect(bar).toHaveAttribute("data-over", "false"); // clay within the cap
});

it("over the cap says by how much", async () => {
  mockApi({ "/api/overview/month": { ...MARCH, discretionary: "600.00" } });
  renderPage(<PanoramicaPage />, "/?month=2026-03");
  const group = await screen.findByRole("group", { name: "Spese discrezionali" });
  // danger red over the cap, next to the words saying so (#220)
  expect(screen.getByRole("progressbar", { name: "Spese discrezionali" })).toHaveAttribute("data-over", "true");
  await waitFor(() => expect(plain(group.textContent)).toContain("50,00 € oltre il limite"));
});

it("without a cap shows the spending but no bar", async () => {
  mockApi({ "/api/overview/month": { ...MARCH, cap: null } });
  renderPage(<PanoramicaPage />, "/?month=2026-03");
  await screen.findByRole("group", { name: "Spese discrezionali" });
  expect(screen.queryByRole("progressbar")).toBeNull();
});

it("a month without income shows no rate", async () => {
  mockApi({
    "/api/overview/month": { ...MARCH, income: "0.00", savings_rate: null, savings_rate_12m: null },
  });
  renderPage(<PanoramicaPage />, "/?month=2026-03");
  await screen.findByRole("group", { name: "Tasso di risparmio" });
  expect(within(card("Tasso di risparmio")).getAllByText("—")).toHaveLength(2);
});

it("changing the month asks for it and keeps it in the URL", async () => {
  const fetchMock = mockApi({ "/api/overview/month": MARCH });
  renderPage(<PanoramicaPage />, "/?month=2026-03");
  const picker = await screen.findByRole("group", { name: "Mese" });
  const monthName = within(picker).getByLabelText("Nome del mese");
  expect(monthName).toHaveValue("03");
  expect(within(monthName).getByRole("option", { selected: true })).toHaveTextContent("marzo");
  expect(within(picker).getByLabelText("Anno")).toHaveValue("2026");

  fireEvent.change(monthName, { target: { value: "02" } });
  await waitFor(() =>
    expect(lastCall(fetchMock, "/api/overview/month").get("month")).toBe("2026-02"),
  );
  expect(screen.getByTestId("location").textContent).toContain("month=2026-02");
});

it("the arrows step across years, and the year can be picked", async () => {
  mockApi({ "/api/overview/month": MARCH });
  renderPage(<PanoramicaPage />, "/?month=2026-01");
  const picker = await screen.findByRole("group", { name: "Mese" });
  fireEvent.click(within(picker).getByRole("button", { name: "Mese precedente" }));
  await waitFor(() => expect(screen.getByTestId("location").textContent).toContain("month=2025-12"));
  fireEvent.click(within(picker).getByRole("button", { name: "Mese successivo" }));
  await waitFor(() => expect(screen.getByTestId("location").textContent).toContain("month=2026-01"));
  fireEvent.change(within(picker).getByLabelText("Anno"), { target: { value: "2024" } });
  await waitFor(() => expect(screen.getByTestId("location").textContent).toContain("month=2024-01"));
});

it("without a month in the URL it asks for the current one", async () => {
  const fetchMock = mockApi({ "/api/overview/month": MARCH });
  renderPage(<PanoramicaPage />, "/");
  await waitFor(() =>
    expect(lastCall(fetchMock, "/api/overview/month").get("month")).toMatch(/^\d{4}-\d{2}$/),
  );
});


// Spending by category and trips (issue #95)

it("shows spending by category, largest first, under a question", async () => {
  mockApi(ROUTES);
  renderPage(<PanoramicaPage />, "/?month=2026-03");

  const chart = await screen.findByRole("region", {
    name: "Dove sono finiti i soldi a marzo 2026?",
  });
  const rows = await within(chart).findAllByRole("listitem");
  expect(rows.map((r) => plain(r.textContent))).toEqual([
    expect.stringContaining("🏡 Affitto"),
    expect.stringContaining("🍝 Ristoranti"),
  ]);
  expect(plain(rows[0]?.textContent ?? "")).toContain("500,00 €");
  expect(plain(rows[1]?.textContent ?? "")).toContain("40,00 €");
});

it("the year toggle asks for the year of the chosen month and keeps it in the URL", async () => {
  const fetchMock = mockApi({
    ...ROUTES,
    "/api/overview/categories": (url: URL) => ({
      ...CATEGORIES,
      period: url.searchParams.get("period") ?? "month",
    }),
  });
  renderPage(<PanoramicaPage />, "/?month=2026-03");
  await screen.findByRole("region", { name: "Dove sono finiti i soldi a marzo 2026?" });

  fireEvent.click(screen.getByRole("button", { name: "Anno" }));
  await screen.findByRole("region", { name: "Dove sono finiti i soldi nel 2026?" });
  const asked = lastCall(fetchMock, "/api/overview/categories");
  expect(asked.get("period")).toBe("year");
  expect(asked.get("month")).toBe("2026-03");
  expect(screen.getByRole("button", { name: "Anno" })).toHaveAttribute("aria-pressed", "true");
  expect(screen.getByTestId("location").textContent).toContain("period=year");
});

it("a period without spending says so", async () => {
  mockApi({ ...ROUTES, "/api/overview/categories": { ...CATEGORIES, categories: [] } });
  renderPage(<PanoramicaPage />, "/?month=2026-03");
  await screen.findByText("Nessuna spesa in questo periodo.");
});

it("lists every trip, newest first, and filters them by year", async () => {
  mockApi(ROUTES);
  renderPage(<PanoramicaPage />, "/?month=2026-03");

  const table = await screen.findByRole("table", { name: "Quanto è costato ogni viaggio?" });
  await within(table).findByText("Vacanza Zante - 2026");
  const rows = within(table).getAllByRole("row").slice(1);
  expect(rows.map((r) => plain(r.textContent))).toEqual([
    expect.stringContaining("Vacanza Zante - 2026"),
    expect.stringContaining("Vacanza Lisbona - 2025"),
  ]);
  expect(plain(rows[0]?.textContent ?? "")).toContain("03/08/2026");
  expect(plain(rows[0]?.textContent ?? "")).toContain("09/08/2026");
  expect(plain(rows[0]?.textContent ?? "")).toContain("920,00 €");

  fireEvent.change(screen.getByLabelText("Anno dei viaggi"), { target: { value: "2025" } });
  expect(within(table).queryByText("Vacanza Zante - 2026")).toBeNull();
  expect(within(table).getByText("Vacanza Lisbona - 2025")).toBeInTheDocument();
});

it("without trips explains how to get one", async () => {
  mockApi({ ...ROUTES, "/api/overview/trips": [] });
  renderPage(<PanoramicaPage />, "/?month=2026-03");
  await screen.findByText(/Nessun viaggio/);
});

// Balances and cash net worth (issue #96)

const BALANCES = {
  date: "2026-02-28",
  accounts: [
    { account: "Banca Aurora", balance: "1940.00" },
    { account: "Contanti", balance: "0.00" },
    { account: "Broker Orsa", balance: "500.00" },
  ],
  total: "2440.00",
};

const NET_WORTH = [
  { month: "2026-01", cash: "2000.00", positions: [] },
  {
    month: "2026-02",
    cash: "1000.00",
    positions: [{ bucket: "P4", value: "1050.00", at_cost: false }],
  },
  {
    month: "2026-03",
    cash: "510.00",
    positions: [
      { bucket: "P3", value: "490.00", at_cost: true },
      { bucket: "P4", value: "1200.00", at_cost: false },
    ],
  },
];

const SAVINGS = {
  target: "0.3000",
  months: [
    { month: "2026-01", rate: "0.8000", below: false },
    { month: "2026-02", rate: null, below: false },
    { month: "2026-03", rate: "0.1700", below: true },
  ],
};

const ALL_ROUTES = {
  ...ROUTES,
  "/api/overview/balances": BALANCES,
  "/api/overview/net-worth": NET_WORTH,
  "/api/overview/savings-rate": SAVINGS,
};

it("shows every account's balance at the month's end, with the total", async () => {
  const fetchMock = mockApi(ALL_ROUTES);
  renderPage(<PanoramicaPage />, "/?month=2026-02");

  const list = await screen.findByRole("region", { name: "Saldi al 28/02/2026" });
  await within(list).findByText("Banca Aurora");
  expect(lastCall(fetchMock, "/api/overview/balances").get("month")).toBe("2026-02");
  expect(within(list).getByText("Contanti")).toBeInTheDocument(); // zero balances too
  expect(plain(list.textContent)).toContain("1.940,00 €");
  expect(plain(within(list).getByText("Totale").parentElement?.textContent ?? "")).toContain(
    "2.440,00 €",
  );
});

afterEach(() => localStorage.clear());

/** The chart's rows, read from its table for screen readers. */
async function netWorthRows() {
  const chart = await screen.findByRole("region", { name: "Come è cambiato il patrimonio?" });
  const table = await within(chart).findByRole("table");
  return { chart, rows: () => within(table).getAllByRole("row").map((r) => plain(r.textContent)) };
}

it("charts cash and investments month by month up to the chosen month", async () => {
  const fetchMock = mockApi(ALL_ROUTES);
  renderPage(<PanoramicaPage />, "/?month=2026-03");
  const { rows } = await netWorthRows();
  expect(lastCall(fetchMock, "/api/overview/net-worth").get("month")).toBe("2026-03");
  expect(rows()[0]).toMatch(/Mese.*Liquidità.*Investimenti.*Totale/);
  expect(rows().slice(1)).toEqual([
    expect.stringMatching(/gennaio 2026.*2\.000,00 €.*0,00 €.*2\.000,00 €/),
    expect.stringMatching(/febbraio 2026.*1\.000,00 €.*1\.050,00 €.*2\.050,00 €/),
    expect.stringMatching(/marzo 2026.*510,00 €.*1\.690,00 €.*2\.200,00 €/),
  ]);
});

it("says which months value some investments at their purchase price", async () => {
  mockApi(ALL_ROUTES);
  renderPage(<PanoramicaPage />, "/?month=2026-03");
  const { chart } = await netWorthRows();
  expect(plain(within(chart).getByText(/prezzo di acquisto/).textContent)).toContain("mar 26");
});

it("hides P4's investments with the P4 toggle, shared with Portafoglio", async () => {
  mockApi(ALL_ROUTES);
  renderPage(<PanoramicaPage />, "/?month=2026-03");
  const { chart, rows } = await netWorthRows();
  const toggle = within(chart).getByRole("checkbox", { name: "Mostra il valore di P4" });
  expect(toggle).toBeChecked();
  fireEvent.click(toggle);
  expect(rows().slice(1)).toEqual([
    expect.stringMatching(/gennaio 2026.*2\.000,00 €.*0,00 €.*2\.000,00 €/),
    expect.stringMatching(/febbraio 2026.*1\.000,00 €.*0,00 €.*1\.000,00 €/),
    expect.stringMatching(/marzo 2026.*510,00 €.*490,00 €.*1\.000,00 €/),
  ]);
  expect(localStorage.getItem("lodestar.portafoglio.showP4")).toBe("false");
});

it("an empty ledger has no net worth chart yet", async () => {
  mockApi({ ...ALL_ROUTES, "/api/overview/net-worth": [] });
  renderPage(<PanoramicaPage />, "/?month=2026-03");
  await screen.findByText("Ancora nessun movimento da mostrare.");
});

// Savings rate by month against the target (issue #116)

it("switches between net worth and savings rate, keeping the choice in the URL", async () => {
  mockApi(ALL_ROUTES);
  renderPage(<PanoramicaPage />, "/?month=2026-03");
  await screen.findByRole("region", { name: "Come è cambiato il patrimonio?" });
  const chooser = screen.getByRole("group", { name: "Grafico" });
  expect(within(chooser).getByRole("button", { name: "Patrimonio" })).toHaveAttribute(
    "aria-pressed",
    "true",
  );
  fireEvent.click(within(chooser).getByRole("button", { name: "Risparmio" }));
  await screen.findByRole("region", { name: "Quanto ho risparmiato ogni mese?" });
  expect(screen.queryByRole("region", { name: "Come è cambiato il patrimonio?" })).toBeNull();
  expect(screen.getByTestId("location").textContent).toContain("chart=savings");
});

it("charts each month's savings rate with the months below target marked", async () => {
  const fetchMock = mockApi(ALL_ROUTES);
  renderPage(<PanoramicaPage />, "/?month=2026-03&chart=savings");
  const chart = await screen.findByRole("region", { name: "Quanto ho risparmiato ogni mese?" });
  expect(lastCall(fetchMock, "/api/overview/savings-rate").get("month")).toBe("2026-03");
  expect(plain((await within(chart).findByText(/Obiettivo:/)).textContent)).toContain("30,0%");
  const table = await within(chart).findByRole("table");
  const rows = within(table).getAllByRole("row").map((r) => plain(r.textContent));
  expect(rows.slice(1)).toEqual([
    expect.stringMatching(/gennaio 2026.*80,0%/),
    expect.stringMatching(/febbraio 2026.*—/),
    expect.stringMatching(/marzo 2026.*17,0%.*sotto l'obiettivo/),
  ]);
  expect(rows[1]).not.toContain("sotto");
});

it("without a target there is no target line, and the chart says how to set one", async () => {
  mockApi({ ...ALL_ROUTES, "/api/overview/savings-rate": { ...SAVINGS, target: null } });
  renderPage(<PanoramicaPage />, "/?month=2026-03&chart=savings");
  const chart = await screen.findByRole("region", { name: "Quanto ho risparmiato ogni mese?" });
  expect(await within(chart).findByText(/savings_rate/)).toBeInTheDocument();
  expect(within(chart).queryByText(/Obiettivo:/)).toBeNull();
});

