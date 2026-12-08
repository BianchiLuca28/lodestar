import { fireEvent, screen, waitFor, within } from "@testing-library/react";

import { mockApi, renderPage, Reply, sent } from "@/test-utils";

import { PianoPage } from "./PianoPage";

const RULES = {
  rules: [
    { kind: "discretionary_cap", plan_section: ["5.1"], limit: "550.00" },
    {
      kind: "quarterly_order",
      plan_section: ["5.6"],
      bucket: "P3",
      months: [3, 6, 9, 12],
      destination: [{ bucket: "P3" }],
      cash_from: null,
    },
    {
      kind: "trajectory",
      plan_section: ["5.7"],
      bucket: "P3",
      warning_below: "2000.00",
      points: [
        { date: "2026-06-30", value: "1000.00" },
        { date: "2030-12-31", value: "20500.00" },
      ],
    },
  ],
};

async function openForm() {
  renderPage(<PianoPage />, "/piano");
  fireEvent.click(screen.getByRole("button", { name: "Modifica regole" }));
  return screen.findByRole("form", { name: "Modifica regole" });
}

it("edits the cap, the order months and a trajectory point and saves them in one PUT", async () => {
  const fetchMock = mockApi({
    "/api/rules/status": { date: "2026-11-20", rules: [] },
    "/api/rules": RULES,
    "PUT /api/rules": RULES,
  });
  const form = await openForm();

  expect(
    within(form).getByText(/Tetto spese discrezionali/),
  ).toBeInTheDocument();
  expect(within(form).getByText(/Piano §5\.6/)).toBeInTheDocument();
  expect(within(form).getAllByText("P3").length).toBeGreaterThan(0); // shown, not editable

  const cap = within(form).getByLabelText("Tetto mensile");
  expect(cap).toHaveValue("550,00");
  fireEvent.change(cap, { target: { value: "1.234,56" } });
  fireEvent.click(within(form).getByLabelText("giu"));
  fireEvent.click(within(form).getByRole("button", { name: "Aggiungi punto" }));
  const third = within(form).getByRole("group", { name: "Punto 3" });
  fireEvent.change(within(third).getByLabelText("Data"), {
    target: { value: "31/12/2031" },
  });
  fireEvent.change(within(third).getByLabelText("Valore"), {
    target: { value: "25.000,00" },
  });
  fireEvent.click(within(form).getByRole("button", { name: "Salva regole" }));

  await waitFor(() =>
    expect(sent(fetchMock, "PUT", "/api/rules")).toHaveLength(1),
  );
  const body = sent(fetchMock, "PUT", "/api/rules").at(0)?.[1];
  expect(body).toEqual({
    rules: [
      { kind: "discretionary_cap", plan_section: ["5.1"], limit: "1234.56" },
      { ...RULES.rules[1], months: [3, 9, 12] },
      {
        ...RULES.rules[2],
        points: [
          { date: "2026-06-30", value: "1000.00" },
          { date: "2030-12-31", value: "20500.00" },
          { date: "2031-12-31", value: "25000.00" },
        ],
      },
    ],
  });
  await waitFor(() =>
    expect(
      screen.queryByRole("form", { name: "Modifica regole" }),
    ).not.toBeInTheDocument(),
  );
});

it("shows the backend's error on the rule and field it names, and keeps the form open", async () => {
  mockApi({
    "/api/rules/status": { date: "2026-11-20", rules: [] },
    "/api/rules": RULES,
    "PUT /api/rules": new Reply(422, {
      key: "error.invalidRule",
      field: "rules.2.warning_below",
      message: "x",
    }),
  });
  const form = await openForm();
  fireEvent.click(within(form).getByRole("button", { name: "Salva regole" }));

  const warning = within(form).getByLabelText("Avviso sotto");
  await waitFor(() =>
    expect(warning).toHaveAccessibleDescription(
      "Valore non valido per questa regola.",
    ),
  );
  expect(
    screen.getByRole("form", { name: "Modifica regole" }),
  ).toBeInTheDocument();
});

it("refuses an amount it cannot read before sending anything", async () => {
  const fetchMock = mockApi({
    "/api/rules/status": { date: "2026-11-20", rules: [] },
    "/api/rules": RULES,
  });
  const form = await openForm();
  fireEvent.change(within(form).getByLabelText("Tetto mensile"), {
    target: { value: "abc" },
  });
  fireEvent.click(within(form).getByRole("button", { name: "Salva regole" }));

  expect(await within(form).findByText(/importo/i)).toBeInTheDocument();
  expect(sent(fetchMock, "PUT", "/api/rules")).toHaveLength(0);
});

it("removes a trajectory point and keeps the values of the others", async () => {
  const fetchMock = mockApi({
    "/api/rules/status": { date: "2026-11-20", rules: [] },
    "/api/rules": RULES,
    "PUT /api/rules": RULES,
  });
  const form = await openForm();
  const first = within(form).getByRole("group", { name: "Punto 1" });
  fireEvent.click(within(first).getByRole("button", { name: "Rimuovi" }));
  fireEvent.click(within(form).getByRole("button", { name: "Salva regole" }));

  await waitFor(() =>
    expect(sent(fetchMock, "PUT", "/api/rules")).toHaveLength(1),
  );
  const body = sent(fetchMock, "PUT", "/api/rules").at(0)?.[1] as typeof RULES;
  expect(body.rules[2]).toEqual({
    ...RULES.rules[2],
    points: [{ date: "2030-12-31", value: "20500.00" }],
  });
});
