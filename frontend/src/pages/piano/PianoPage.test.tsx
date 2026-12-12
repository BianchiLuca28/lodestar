import { fireEvent, screen, waitFor, within } from "@testing-library/react";

import { mockApi, renderPage } from "@/test-utils";

import { PianoPage } from "./PianoPage";

const rule = (
  kind: string,
  status: string,
  figures: Record<string, string>,
  extra = {},
) => ({
  kind,
  status,
  plan_section: ["5.6"],
  figures,
  subject: null,
  period: null,
  reason: null,
  notes: [],
  dates: {},
  ...extra,
});

const STATUS = {
  date: "2026-11-20",
  rules: [
    rule("discretionary_cap", "warning", { spent: "520.00", limit: "550.00" }),
    rule(
      "p1_range",
      "breach",
      { balance: "480.00", min: "1200.00", max: "2800.00" },
      { subject: "Banca Aurora", plan_section: ["5.2"] },
    ),
    rule(
      "savings_rate",
      "ok",
      { rate: "0.5000", min: "0.30" },
      { period: "2026-10" },
    ),
    rule("never_touch", "warning", { P2: "40.00", P4: "0.00" }),
    rule("p4_review_threshold", "ok", { above: "8000.00" }, { subject: "P4" }),
    rule("quarterly_order", "not_evaluated", {}, { reason: "notCheckedYet" }),
  ],
};

const nbsp = (text: string | null) => (text ?? "").replace(/\u00a0/g, " ");

it("shows each rule as a traffic light with the numbers behind it and its plan section", async () => {
  mockApi({ "/api/rules/status": STATUS });
  renderPage(<PianoPage />, "/piano");

  const cards = await screen.findAllByRole("article");
  expect(cards).toHaveLength(6); // every rule, in rules.yaml order

  const card = (i: number): HTMLElement => {
    const found = cards[i];
    if (found === undefined) throw new Error(`no card ${String(i)}`);
    return found;
  };
  const [cap, p1, rate, untouched, p4, later] = [0, 1, 2, 3, 4, 5].map(
    card,
  ) as [
    HTMLElement,
    HTMLElement,
    HTMLElement,
    HTMLElement,
    HTMLElement,
    HTMLElement,
  ];
  expect(
    within(cap).getByText("Tetto spese discrezionali"),
  ).toBeInTheDocument();
  expect(within(cap).getByText("Attenzione")).toBeInTheDocument();
  expect(nbsp(cap.textContent)).toContain(
    "Speso questo mese: 520,00 € su 550,00 €",
  );
  expect(nbsp(cap.textContent)).toContain("Piano §5.6");

  expect(within(p1).getByText("Fuori regola")).toBeInTheDocument();
  expect(nbsp(p1.textContent)).toContain("Banca Aurora: 480,00 €");
  expect(nbsp(p1.textContent)).toContain("tra 1.200,00 € e 2.800,00 €");

  expect(within(rate).getByText("In regola")).toBeInTheDocument();
  expect(nbsp(rate.textContent)).toMatch(
    /ottobre 2026: 50,0\s?% · obiettivo 30,0\s?%/,
  );

  expect(nbsp(untouched.textContent)).toContain("P2: 40,00 €");

  // P4's value is never shown, only the threshold (the plan: don't look at it)
  expect(nbsp(p4.textContent)).toContain("Sotto la soglia di 8.000,00 €");

  expect(within(later).getByText("Non verificata")).toBeInTheDocument();
  expect(nbsp(later.textContent)).toContain("Verifica in arrivo");
});

it("explains the monthly calendar: transfer, savings plan, safety valve and surplus", async () => {
  mockApi({
    "/api/rules/status": {
      date: "2026-11-20",
      rules: [
        rule(
          "contributions",
          "breach",
          {
            expected: "650.00",
            paid: "650.00",
            by_day: "3",
            plan_amount: "300.00",
            plan_by_day: "6",
          },
          { notes: ["transferOnTime", "planMissing"], plan_section: ["3"] },
        ),
        rule(
          "safety_valve",
          "warning",
          {
            lowest: "1150.00",
            below: "1200.00",
            "reduced:P3": "175.00",
            "reduced:P4": "150.00",
          },
          { subject: "Banca Aurora", notes: ["valveNextMonth"] },
        ),
        rule(
          "surplus",
          "warning",
          {
            balance: "3000.00",
            above: "2800.00",
            keep: "2400.00",
            surplus: "600.00",
          },
          { subject: "P3", period: "2026-12", notes: ["surplusToMove"] },
        ),
      ],
    },
  });
  renderPage(<PianoPage />, "/piano");

  const pay = await screen.findByRole("article", {
    name: "Versamenti del mese",
  });
  expect(nbsp(pay.textContent)).toContain(
    "Bonifico di 650,00 € fatto entro il giorno 3",
  );
  expect(nbsp(pay.textContent)).toContain(
    "PAC di 300,00 € non trovato: andava eseguito entro il giorno 6",
  );
  expect(within(pay).getByText("Fuori regola")).toBeInTheDocument();

  const valve = screen.getByRole("article", { name: "Valvola di sicurezza" });
  expect(nbsp(valve.textContent)).toContain(
    "Saldo più basso del mese su Banca Aurora: 1.150,00 € · soglia 1.200,00 €",
  );
  expect(nbsp(valve.textContent)).toContain(
    "Il mese prossimo versamenti ridotti: P3 175,00 €, P4 150,00 €",
  );

  const surplus = screen.getByRole("article", {
    name: "Eccedenza di fine trimestre",
  });
  expect(nbsp(surplus.textContent)).toContain(
    "A fine dicembre 2026 il saldo era 3.000,00 €: sposta 600,00 € su P3 (tieni 2.400,00 €)",
  );
});

it("shows the next P3 order, picked by the plan's rule, and the instrument policy", async () => {
  mockApi({
    "/api/rules/status": { date: "2026-11-20", rules: [] },
    "/api/plan/p3-order": {
      date: "2026-11-20",
      status: "ok",
      due: "2027-01-31",
      cash: "2500.00",
      reason: "alternation",
      bond: {
        country: "IT",
        name: "BTP-01GN31",
        isin: "IT0000000AA1",
        maturity: "2031-06-01",
        lot: "1000",
      },
      switch_to: null,
      price: "97.5",
      price_known: true,
      nominal: "2000",
      cost: "1950.00",
      remainder: "550.00",
    },
    "/api/plan/instrument-policy": {
      buckets: [
        {
          bucket: "P2",
          allowed: [{ instrument: "XEON" }],
          under_review: [],
          fallback: null,
        },
        {
          bucket: "P3",
          allowed: [
            {
              instrument: null,
              kind: "govt_bond",
              countries: ["IT", "DE"],
              coupon: "fixed",
              repayment: "single",
              max_price: "100",
              mature_by: "expected_house_date",
            },
          ],
          under_review: [],
          fallback: "XEON",
        },
      ],
      never_buy: ["CCT", "crypto"],
    },
  });
  renderPage(<PianoPage />, "/piano?sezione=strumenti");

  const order = await screen.findByRole("article", {
    name: "Prossimo ordine P3",
  });
  const text = nbsp(order.textContent);
  expect(text).toContain("Entro il 31/01/2027");
  expect(text).toContain("Liquidità P3 sul broker: 2.500,00 €");
  expect(text).toContain("Alterna con l'ultimo ordine: ora Italia");
  expect(text).toContain(
    "BTP-01GN31 · ISIN IT0000000AA1 · scadenza 01/06/2031",
  );
  expect(text).toContain(
    "Da comprare: 2.000,00 € nominali, circa 1.950,00 € (ultimo prezzo 97,5)",
  );
  expect(text).toContain("Resta per il prossimo trimestre: 550,00 €");
  expect(text).toContain("Ordine limite; cerca il titolo per ISIN.");

  const policy = await screen.findByRole("region", {
    name: "Politica degli strumenti",
  });
  const rules = nbsp(policy.textContent);
  expect(rules).toContain("XEON");
  expect(rules).toContain(
    "Titoli di stato IT, DE · cedola fissa · rimborso unico a scadenza · prezzo sotto 100 · " +
      "scadenza entro la data prevista per la casa",
  );
  expect(within(policy).getByText("CCT")).toBeInTheDocument();
});

it("gives each rule kind an anchor a Chat citation links to, and scrolls to it", async () => {
  const scrolled = vi.fn();
  Element.prototype.scrollIntoView = scrolled;
  mockApi({ "/api/rules/status": STATUS });
  renderPage(<PianoPage />, "/piano#rule-p1_range");

  const card = await screen.findByRole("article", { name: /Banca Aurora/ });
  expect(card).toHaveAttribute("id", "rule-p1_range");
  await waitFor(() => expect(scrolled).toHaveBeenCalled());
  expect(scrolled.mock.contexts[0]).toBe(card);
});

it("keeps rules and the next order in view and the detail in tabs kept in the URL (#224)", async () => {
  mockApi({ "/api/rules/status": { date: "2026-11-20", rules: [] } });
  renderPage(<PianoPage />, "/piano");
  const tabs = await screen.findByRole("tablist", { name: "Dettagli del piano" });
  expect(within(tabs).getByRole("tab", { name: "Traiettoria" })).toHaveAttribute("aria-selected", "true");
  expect(screen.getByRole("heading", { name: "Regole del piano" })).toBeInTheDocument();

  const planned = within(tabs).getByRole("tab", { name: "Spese pianificate" });
  fireEvent.mouseDown(planned); // Radix selects a tab on mouse down
  fireEvent.click(planned);
  await waitFor(() => expect(screen.getByTestId("location")).toHaveTextContent("sezione=spese"));
});

it("opens the Regole form in a dialog", async () => {
  mockApi({ "/api/rules/status": { date: "2026-11-20", rules: [] } });
  renderPage(<PianoPage />, "/piano");
  fireEvent.click(await screen.findByRole("button", { name: "Modifica regole" }));
  expect(await screen.findByRole("dialog", { name: "Modifica regole" })).toBeInTheDocument();
});
