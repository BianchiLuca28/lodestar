import { fireEvent, screen, waitFor, within } from "@testing-library/react";

import { mockApi, renderPage, sent } from "@/test-utils";

import { PianoPage } from "./PianoPage";

const nbsp = (text: string | null) => (text ?? "").replace(/\u00a0/g, " ");

const item = (id: number, name: string, extra = {}) => ({
  id,
  name,
  amount: "300.00",
  expected_date: null,
  status: "planned",
  note: null,
  due_soon: false,
  ...extra,
});

const LIST = [
  item(1, "Assicurazione", {
    expected_date: "2099-01-20",
    due_soon: true,
    amount: "640.00",
  }),
  item(2, "Bollo auto", { expected_date: "2020-03-01", due_soon: true }),
  item(3, "Auto nuova", { expected_date: "2099-09-30", amount: "9500.00" }),
  item(4, "Telefono", { note: "quando si rompe" }),
  item(5, "Divano", { status: "done", expected_date: "2026-01-10" }),
];

function api() {
  return mockApi({
    "/api/rules/status": { date: "2026-12-08", rules: [] },
    "GET /api/planned-expenses": LIST,
    "POST /api/planned-expenses": item(9, "Bici"),
    "PUT /api/planned-expenses": item(4, "Telefono"),
    "PATCH /api/planned-expenses": item(3, "Auto nuova", { status: "done" }),
  });
}

it("lists planned expenses and highlights those due within 60 days or overdue", async () => {
  api();
  renderPage(<PianoPage />, "/piano?sezione=spese");

  const soon = await screen.findByRole("row", { name: "Assicurazione" });
  expect(soon).toHaveAttribute("data-due-soon");
  expect(within(soon).getByText("entro 60 giorni")).toBeInTheDocument();
  expect(nbsp(soon.textContent)).toContain("640,00 €");
  expect(nbsp(soon.textContent)).toContain("20/01/2099");

  const late = screen.getByRole("row", { name: "Bollo auto" });
  expect(within(late).getByText("in ritardo")).toBeInTheDocument();

  const car = screen.getByRole("row", { name: "Auto nuova" });
  expect(car).not.toHaveAttribute("data-due-soon");
  expect(within(car).queryByText("entro 60 giorni")).toBeNull();

  const phone = screen.getByRole("row", { name: "Telefono" });
  expect(phone.textContent).toContain("da definire");
  expect(phone.textContent).toContain("quando si rompe");

  const sofa = screen.getByRole("row", { name: "Divano" });
  expect(sofa.textContent).toContain("Fatta");
  expect(
    within(sofa).getByRole("button", { name: "Ripianifica" }),
  ).toBeInTheDocument();
});

it("adds a planned expense with an Italian amount and date", async () => {
  const fetchMock = api();
  renderPage(<PianoPage />, "/piano?sezione=spese");

  fireEvent.click(await screen.findByRole("button", { name: "Nuova spesa" }));
  const form = screen.getByRole("form", { name: "Nuova spesa pianificata" });
  fireEvent.change(within(form).getByLabelText("Nome"), {
    target: { value: "Bici" },
  });
  fireEvent.change(within(form).getByLabelText("Importo"), {
    target: { value: "1.250,50" },
  });
  fireEvent.change(within(form).getByLabelText("Data prevista"), {
    target: { value: "15/03/2027" },
  });
  fireEvent.click(within(form).getByRole("button", { name: "Salva" }));

  await waitFor(() =>
    expect(sent(fetchMock, "POST", "/api/planned-expenses")).toHaveLength(1),
  );
  expect(sent(fetchMock, "POST", "/api/planned-expenses")[0]?.[1]).toEqual({
    name: "Bici",
    amount: "1250.50",
    expected_date: "2027-03-15",
    note: null,
  });
  await waitFor(() => expect(screen.queryByRole("form")).toBeNull());
});

it("edits an expense, keeping its date empty, and marks another done", async () => {
  const fetchMock = api();
  renderPage(<PianoPage />, "/piano?sezione=spese");

  const phone = await screen.findByRole("row", { name: "Telefono" });
  fireEvent.click(within(phone).getByRole("button", { name: "Modifica" }));
  const form = screen.getByRole("form", { name: "Modifica spesa pianificata" });
  expect(within(form).getByLabelText("Importo")).toHaveValue("300,00");
  fireEvent.change(within(form).getByLabelText("Importo"), {
    target: { value: "350" },
  });
  fireEvent.click(within(form).getByRole("button", { name: "Salva" }));

  await waitFor(() =>
    expect(sent(fetchMock, "PUT", "/api/planned-expenses/4")).toHaveLength(1),
  );
  expect(sent(fetchMock, "PUT", "/api/planned-expenses/4")[0]?.[1]).toEqual({
    name: "Telefono",
    amount: "350.00",
    expected_date: null,
    note: "quando si rompe",
  });

  const car = screen.getByRole("row", { name: "Auto nuova" });
  fireEvent.click(within(car).getByRole("button", { name: "Fatta" }));
  await waitFor(() =>
    expect(
      sent(fetchMock, "PATCH", "/api/planned-expenses/3/status"),
    ).toHaveLength(1),
  );
  expect(
    sent(fetchMock, "PATCH", "/api/planned-expenses/3/status")[0]?.[1],
  ).toEqual({
    status: "done",
  });
});

it("refuses an amount that isn't a positive number of euros", async () => {
  const fetchMock = api();
  renderPage(<PianoPage />, "/piano?sezione=spese");

  fireEvent.click(await screen.findByRole("button", { name: "Nuova spesa" }));
  const form = screen.getByRole("form", { name: "Nuova spesa pianificata" });
  fireEvent.change(within(form).getByLabelText("Nome"), {
    target: { value: "Bici" },
  });
  fireEvent.change(within(form).getByLabelText("Importo"), {
    target: { value: "0" },
  });
  fireEvent.click(within(form).getByRole("button", { name: "Salva" }));

  expect(await within(form).findByText(/Importo non valido/)).toBeInTheDocument();
  expect(sent(fetchMock, "POST", "/api/planned-expenses")).toHaveLength(0);
});
