import { fireEvent, screen } from "@testing-library/react";

import { mockApi, renderPage } from "@/test-utils";

import { BucketCards } from "./BucketCards";
import { PortafoglioPage } from "./PortafoglioPage";

const none = {
  monthly_spending: null,
  months_covered: null,
  needed: null,
  progress: null,
  projected: null,
  warning_below: null,
  next_point: null,
};

const BUCKETS = {
  date: "2026-11-29",
  buckets: [
    {
      ...none,
      id: "P1",
      monthly_contribution: "0.00",
      name: "Liquidità",
      cash: "3100.00",
      investments: "0.00",
      value: "3100.00",
      target: { kind: "range", min: "1200", max: "2800", aim: "2000", months: null, amount: null },
      status: "above",
    },
    {
      ...none,
      id: "P2",
      monthly_contribution: "0.00",
      name: "Fondo emergenza",
      cash: "1000.00",
      investments: "1500.00",
      value: "2500.00",
      target: { kind: "months_of_spending", min: null, max: null, months: 6, amount: null },
      status: "below",
      monthly_spending: "1200.00",
      months_covered: "2.1",
      needed: "7200.00",
    },
    {
      ...none,
      id: "P3",
      monthly_contribution: "350.00",
      name: "Casa",
      cash: "0.00",
      investments: "1920.00",
      value: "1920.00",
      target: { kind: "goal", min: null, max: null, months: null, amount: "22000" },
      status: "ok",
      progress: "0.0873",
      projected: "2239.13",
      warning_below: "2000",
      next_point: { date: "2026-12-31", value: "2500" },
    },
    {
      ...none,
      id: "P4",
      monthly_contribution: "300.00",
      name: "Lungo termine",
      cash: "0.00",
      investments: "4730.00",
      value: "4730.00",
      target: null,
      status: null,
    },
  ],
};

const plain = (s: string | null | undefined) => (s ?? "").replace(/\s/g, " ");

afterEach(() => vi.unstubAllGlobals());

async function card(name: string) {
  return plain((await screen.findByRole("article", { name })).textContent);
}

it("shows each bucket's value, status and the numbers behind it", async () => {
  mockApi({ "/api/buckets": BUCKETS });
  renderPage(<BucketCards showP4 />, "/portafoglio");

  const p1 = await card("P1 · Liquidità");
  expect(p1).toContain("3.100,00 €");
  expect(p1).toContain("Sopra");
  expect(p1).toContain("Intervallo 1.200,00 € – 2.800,00 €");
  expect(p1).toContain("Livello da mantenere: 2.000,00 €");

  const p2 = await card("P2 · Fondo emergenza");
  expect(p2).toContain("Sotto");
  expect(p2).toContain("Conti 1.000,00 € · Investimenti 1.500,00 €");
  expect(p2).toContain("Copre 2,1 mesi di spesa su 6");
  expect(p2).toContain("1.200,00 € al mese");
  expect(p2).toContain("Servono 7.200,00 €");

  const p3 = await card("P3 · Casa");
  expect(p3).toContain("In linea");
  expect(p3).toContain("Obiettivo 22.000,00 € · 8,7% raggiunto");
  expect(p3).toContain("Traiettoria oggi: 2.239,13 € (margine 2.000,00 €)");
  expect(p3).toContain("Prossimo punto: 2.500,00 € al 31/12/2026");

  const p4 = await card("P4 · Lungo termine");
  expect(p4).toContain("4.730,00 €");
  expect(p4).toContain("Nessun obiettivo");
  expect(p4).not.toMatch(/In linea|Sotto|Sopra/);
});

it("says when the average spending isn't available yet", async () => {
  const [, p2] = BUCKETS.buckets;
  const bare = { ...p2, status: null, monthly_spending: null, months_covered: null, needed: null };
  mockApi({ "/api/buckets": { ...BUCKETS, buckets: [bare] } });
  renderPage(<BucketCards showP4 />, "/portafoglio");
  expect(await card("P2 · Fondo emergenza")).toContain("Spesa media non ancora disponibile");
});

it("shows the planned monthly contribution, only when there is one", async () => {
  mockApi({ "/api/buckets": BUCKETS });
  renderPage(<BucketCards showP4 />, "/portafoglio");
  expect(await card("P3 · Casa")).toContain("Versamento mensile: 350,00 €");
  expect(await card("P4 · Lungo termine")).toContain("Versamento mensile: 300,00 €");
  expect(await card("P1 · Liquidità")).not.toContain("Versamento mensile");
  expect(await card("P2 · Fondo emergenza")).not.toContain("Versamento mensile");
});

it("keeps the contribution with P4's value hidden: it is the plan, not the value", async () => {
  mockApi({ "/api/buckets": BUCKETS });
  renderPage(<BucketCards showP4={false} />, "/portafoglio");
  const p4 = await card("P4 · Lungo termine");
  expect(p4).not.toContain("4.730,00 €");
  expect(p4).toContain("Versamento mensile: 300,00 €");
});

describe("the P4 toggle on Portafoglio", () => {
  beforeEach(() => {
    try {
      localStorage.clear();
    } catch {
      // no storage here: nothing to clear
    }
  });

  it("hides the P4 card's value, is shown by default and is remembered", async () => {
    mockApi({ "/api/instruments": [], "/api/buckets": BUCKETS });
    const { unmount } = renderPage(<PortafoglioPage />, "/portafoglio");

    expect(await card("P4 · Lungo termine")).toContain("4.730,00 €");
    const toggle = screen.getByRole("checkbox", { name: "Mostra valore e P/L di P4" });
    expect(toggle).toBeChecked();
    fireEvent.click(toggle);

    const p4 = await card("P4 · Lungo termine");
    expect(p4).not.toContain("4.730,00 €");
    expect(p4).toContain("Nascosto");
    expect(await card("P3 · Casa")).toContain("1.920,00 €");

    unmount();
    renderPage(<PortafoglioPage />, "/portafoglio");
    expect(await card("P4 · Lungo termine")).not.toContain("4.730,00 €");
    expect(screen.getByRole("checkbox", { name: "Mostra valore e P/L di P4" })).not.toBeChecked();
  });
});
