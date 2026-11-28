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
});

it("over the cap says by how much", async () => {
  mockApi({ "/api/overview/month": { ...MARCH, discretionary: "600.00" } });
  renderPage(<PanoramicaPage />, "/?month=2026-03");
  const group = await screen.findByRole("group", { name: "Spese discrezionali" });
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
  const picker = await screen.findByLabelText("Mese");
  expect(picker).toHaveValue("2026-03");

  fireEvent.change(picker, { target: { value: "2026-02" } });
  await waitFor(() =>
    expect(lastCall(fetchMock, "/api/overview/month").get("month")).toBe("2026-02"),
  );
  expect(screen.getByTestId("location").textContent).toContain("month=2026-02");
});

it("without a month in the URL it asks for the current one", async () => {
  const fetchMock = mockApi({ "/api/overview/month": MARCH });
  renderPage(<PanoramicaPage />, "/");
  await waitFor(() =>
    expect(lastCall(fetchMock, "/api/overview/month").get("month")).toMatch(/^\d{4}-\d{2}$/),
  );
});
