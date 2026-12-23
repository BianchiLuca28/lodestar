import { fireEvent, screen, waitFor, within } from "@testing-library/react";

import { CONFIG, mockApi, renderPage, Reply } from "@/test-utils";

import { PianoPage } from "./PianoPage";

const NONE = {
  status: "none",
  question: null,
  answered: 0,
  total: 30,
  transcript: [],
  proposal_id: null,
  example_plan: false,
};

const ASKING = {
  ...NONE,
  status: "asking",
  answered: 6,
  transcript: [
    {
      question: "name",
      answer: "Marta",
      outcome: "answered",
      reason: null,
      value: [{ name: "name", kind: "text", value: "Marta" }],
    },
  ],
  question: {
    id: "essential_spending",
    section: "flows",
    optional: false,
    items: false,
    slots: [{ name: "amount", kind: "amount", many: false, required: true, options: [] }],
    suggestion: [{ name: "amount", kind: "amount", value: "1490.00" }],
    why: "ledger",
    why_params: [{ name: "amount", kind: "amount", value: "1493.12" }],
    retry: null,
  },
};

function openInterview() {
  fireEvent.click(screen.getByRole("button", { name: "Costruisci il piano" }));
}

test("a question shows code's suggestion and why; the button accepts it without words", async () => {
  const accepted = vi.fn(() => ({ ...ASKING, answered: 7 }));
  mockApi({ "/api/plan/interview": ASKING, "POST /api/plan/interview/accept": accepted });
  renderPage(<PianoPage />, "/piano");
  openInterview();

  const panel = await screen.findByRole("region", { name: "Costruisci il piano" });
  await within(panel).findByText(/Quanto spendi in un mese/);
  expect(panel).toHaveTextContent("Flussi mensili · domanda 7 di 30");
  expect(panel).toHaveTextContent("Quanto spendi in un mese per vivere");
  expect(panel).toHaveTextContent("Suggerimento: 1.490,00 €");
  expect(panel).toHaveTextContent("Il registro mostra in media 1.493,12 € di spese al mese.");
  expect(within(panel).getByRole("list", { name: "Risposte date" })).toHaveTextContent(
    "Nome: Marta",
  );
  expect(panel).toHaveTextContent("non è una consulenza finanziaria personalizzata");
  fireEvent.click(within(panel).getByRole("button", { name: "Usa il suggerimento" }));
  await waitFor(() => expect(accepted).toHaveBeenCalled());
});

test("an answer in words is sent as typed", async () => {
  let sent: unknown = null;
  mockApi({
    "/api/plan/interview": ASKING,
    "POST /api/plan/interview/answer": (_url: URL, init?: RequestInit) => {
      sent = JSON.parse(String(init?.body));
      return ASKING;
    },
  });
  renderPage(<PianoPage />, "/piano");
  openInterview();
  fireEvent.change(await screen.findByLabelText("La tua risposta"), {
    target: { value: "circa 1.600" },
  });
  fireEvent.click(screen.getByRole("button", { name: "Invia" }));
  // with the question it answers (#257)
  await waitFor(() =>
    expect(sent).toEqual({ question_id: "essential_spending", text: "circa 1.600" }),
  );
});

test("an answer that can't be read is asked again with the reason", async () => {
  mockApi({
    "/api/plan/interview": {
      ...ASKING,
      question: {
        ...ASKING.question,
        retry: { reason: "no_amount", params: [{ name: "words", kind: "text", value: "tanti" }] },
      },
    },
  });
  renderPage(<PianoPage />, "/piano");
  openInterview();
  // other sections' load errors are alerts too now (#224): look inside the interview
  const region = screen.getByRole("region", { name: "Costruisci il piano" });
  expect(await within(region).findByRole("alert")).toHaveTextContent(
    "Non riesco a leggere un importo in «tanti»",
  );
});

test("on the example plan Piano says so and opens the interview at once", async () => {
  const started = vi.fn(() => ASKING);
  mockApi({
    "/api/config": { ...CONFIG, example_plan: true },
    "/api/plan/interview": { ...NONE, example_plan: true },
    "POST /api/plan/interview/start": started,
  });
  renderPage(<PianoPage />, "/piano");
  expect(await screen.findByRole("note")).toHaveTextContent("Stai usando il piano di esempio");
  const panel = await screen.findByRole("region", { name: "Costruisci il piano" });
  fireEvent.click(within(panel).getByRole("button", { name: "Inizia" }));
  await waitFor(() => expect(started).toHaveBeenCalled());
});

test("the last answer points to the proposal below", async () => {
  mockApi({ "/api/plan/interview": { ...NONE, status: "done", answered: 30, proposal_id: 4 } });
  renderPage(<PianoPage />, "/piano");
  openInterview();
  expect(await screen.findByRole("status")).toHaveTextContent("la proposta di piano è qui sotto");
});

test("an answer to a question no longer current reloads the current one and says so (#257)", async () => {
  let current = ASKING;
  const moved = { ...ASKING, answered: 7, question: { ...ASKING.question, id: "emergency_months" } };
  mockApi({
    "/api/plan/interview": () => current,
    "POST /api/plan/interview/accept": () => {
      current = moved; // a second tab answered meanwhile
      return new Reply(409, { key: "error.interviewMoved" });
    },
  });
  renderPage(<PianoPage />, "/piano");
  openInterview();
  const panel = await screen.findByRole("region", { name: "Costruisci il piano" });
  await within(panel).findByText(/Quanto spendi in un mese/);

  fireEvent.click(within(panel).getByRole("button", { name: "Usa il suggerimento" }));

  expect(await within(panel).findByText("La domanda è cambiata: ecco quella attuale.")).toBeInTheDocument();
  await waitFor(() => expect(panel).toHaveTextContent("domanda 8 di 30"));
});
