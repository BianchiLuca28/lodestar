import { fireEvent, screen, waitFor, within } from "@testing-library/react";

import { mockApi, renderPage, Reply, Stream } from "@/test-utils";

import { ChatPage } from "./ChatPage";

const THREAD = {
  id: "t1",
  title: "Quanto ho speso in pizza?",
  created_at: "2026-12-01T10:00:00Z",
  updated_at: "2026-12-01T10:00:00Z",
};
const OTHER = { ...THREAD, id: "t2", title: "Il fondo emergenza" };

const ANSWER = {
  type: "answer",
  text: "Hai speso 12,50 € [1]. Il fondo copre sei mesi.",
  verified: true,
  sources: [
    {
      n: 1,
      file: "corso/lezione.pdf",
      pages: "12-13",
      section: "2. Il fondo emergenza",
      text: "Il fondo copre da tre a sei mensilità di spese essenziali.",
    },
  ],
  transactions: [{ id: 41, date: "2026-11-08", amount: "12.50", note: "Pizza" }],
  rules: ["p1_range"],
  sections: ["5.2"],
  tools: ["query_ledger", "search_knowledge"],
};

function turn(question: string, answer: Record<string, unknown>) {
  const rest = Object.fromEntries(
    Object.entries(answer).filter(([key]) => key !== "type" && key !== "tools"),
  );
  return { question, asked_at: "2026-12-01T10:00:00Z", ...rest };
}

async function askQuestion(text: string) {
  const box = await screen.findByLabelText("La tua domanda");
  fireEvent.change(box, { target: { value: text } });
  fireEvent.click(screen.getByRole("button", { name: "Invia" }));
}

test("a question opens a thread, shows progress, then the answer with its citations", async () => {
  const turns: unknown[] = [];
  let release: () => void = () => undefined;
  const gate = new Promise<void>((resolve) => {
    release = resolve;
  });
  const encoder = new TextEncoder();
  const line = (e: unknown) => encoder.encode(JSON.stringify(e) + "\n");
  mockApi({
    "/api/chat/threads": () => (turns.length ? [THREAD] : []),
    "/api/chat/threads/t1": () => ({ ...THREAD, turns }),
    "POST /api/chat/ask": () =>
      new Response(
        new ReadableStream({
          async start(controller) {
            controller.enqueue(line({ type: "thread", id: "t1" }));
            controller.enqueue(line({ type: "progress", tool: "query_ledger" }));
            controller.enqueue(line({ type: "progress", tool: "search_knowledge" }));
            controller.enqueue(line({ type: "token", text: "Hai speso " }));
            controller.enqueue(line({ type: "token", text: "12,50 €" }));
            await gate;
            turns.push(turn("Quanto ho speso in pizza?", ANSWER));
            controller.enqueue(line(ANSWER));
            controller.close();
          },
        }),
      ),
  });
  renderPage(<ChatPage />, "/chat");
  expect(await screen.findByText(/Fai una domanda/)).toBeInTheDocument();

  await askQuestion("Quanto ho speso in pizza?");

  expect(await screen.findByText("Sto leggendo il registro…")).toBeInTheDocument();
  expect(screen.getByText("Sto cercando nel materiale del corso…")).toBeInTheDocument();
  const draft = await screen.findByLabelText("Bozza in verifica");
  expect(draft).toHaveTextContent("Sto verificando…");
  expect(draft).toHaveTextContent("Hai speso 12,50 €");
  // the URL follows the stream's thread event, which can render after the draft: wait for it
  await waitFor(() => expect(screen.getByTestId("location")).toHaveTextContent("/chat?thread=t1"));

  release();
  const answer = await screen.findByRole("article", { name: "Risposta" });
  expect(answer).toHaveTextContent("Hai speso 12,50 € [1]. Il fondo copre sei mesi.");
  expect(screen.queryByLabelText("Bozza in verifica")).not.toBeInTheDocument();
  expect(await screen.findByRole("button", { name: THREAD.title })).toHaveAttribute(
    "aria-current",
    "page",
  );

  const row = within(answer).getByRole("link", { name: /08\/11\/2026 · 12,50.€ · Pizza/ });
  expect(row).toHaveAttribute("href", "/movimenti?date_from=2026-11-08&date_to=2026-11-08");
  expect(within(answer).getByRole("link", { name: /Liquidità/ })).toHaveAttribute(
    "href",
    "/piano#rule-p1_range",
  );
});

test("a course citation opens a popover with the passage and a link to the file at its page", async () => {
  mockApi({
    "/api/chat/threads": [THREAD],
    "/api/chat/threads/t1": { ...THREAD, turns: [turn("Il fondo?", ANSWER)] },
  });
  renderPage(<ChatPage />, "/chat?thread=t1");

  const cite = await screen.findByRole("button", {
    name: "[1] corso/lezione.pdf, pp. 12-13 › 2. Il fondo emergenza",
  });
  fireEvent.click(cite);
  const popover = screen.getByRole("dialog", { name: "Passaggio [1]" });
  expect(popover).toHaveTextContent("Il fondo copre da tre a sei mensilità di spese essenziali.");
  const link = within(popover).getByRole("link", { name: "Apri il file a pagina 12" });
  expect(link).toHaveAttribute("href", "/api/knowledge/file?path=corso%2Flezione.pdf#page=12");
  expect(link).toHaveAttribute("target", "_blank");

  fireEvent.keyDown(window, { key: "Escape" });
  expect(screen.queryByRole("dialog", { name: "Passaggio [1]" })).not.toBeInTheDocument();
});

test("a manual citation is listed apart and opens the manual page", async () => {
  const answer = {
    ...ANSWER,
    text: "Usa «Approva tutte» [1]. Il fondo copre sei mesi [2].",
    sources: [
      {
        n: 1,
        file: "pages/inbox.md",
        pages: null,
        section: "Inbox › «Approva tutte»",
        text: "Approva le bozze complete.",
        source: "manual",
      },
      { ...ANSWER.sources[0], n: 2, source: "knowledge" },
    ],
  };
  mockApi({
    "/api/chat/threads": [THREAD],
    "/api/chat/threads/t1": { ...THREAD, turns: [turn("Come approvo?", answer)] },
  });
  renderPage(<ChatPage />, "/chat?thread=t1");

  const manual = await screen.findByRole("list", { name: "Manuale" });
  const course = screen.getByRole("list", { name: "Materiale del corso" });
  expect(within(course).getAllByRole("button")).toHaveLength(1);
  fireEvent.click(within(manual).getByRole("button", { name: "[1] Manuale · Inbox › «Approva tutte»" }));
  const popover = screen.getByRole("dialog", { name: "Passaggio [1]" });
  expect(popover).toHaveTextContent("Approva le bozze complete.");
  const link = within(popover).getByRole("link", { name: "Apri la pagina del manuale" });
  expect(link).toHaveAttribute("href", "/api/manual/file?path=pages%2Finbox.md");
});

test("a plan section citation opens its text in place", async () => {
  mockApi({
    "/api/chat/threads": [THREAD],
    "/api/chat/threads/t1": { ...THREAD, turns: [turn("Il P1?", ANSWER)] },
    "/api/plan/sections/5.2": { section: "5.2", text: "## 5.2 Liquidità\n\nTra 1.500 e 3.500 €." },
  });
  renderPage(<ChatPage />, "/chat?thread=t1");

  fireEvent.click(await screen.findByRole("button", { name: "Piano §5.2" }));

  expect(await screen.findByText(/Tra 1.500 e 3.500 €/)).toBeInTheDocument();
});

test("a withheld answer says why, as on Piano, and cites nothing", async () => {
  mockApi({
    "/api/chat/threads": [THREAD],
    "/api/chat/threads/t1": {
      ...THREAD,
      turns: [turn("Compro ora?", { text: "", verified: false, problem: "market_timing", sources: [] })],
    },
  });
  renderPage(<ChatPage />, "/chat?thread=t1");

  const answer = await screen.findByRole("article", { name: "Risposta" });
  expect(answer).toHaveTextContent("La risposta parlava di andamenti di mercato");
  expect(within(answer).queryByRole("group", { name: "Fonti" })).not.toBeInTheDocument();
});

test("the model down shows error.modelUnavailable", async () => {
  mockApi({
    "/api/chat/threads": [],
    "POST /api/chat/ask": new Stream([
      { type: "thread", id: "t9" },
      { type: "error", key: "error.modelUnavailable" },
    ]),
    "/api/chat/threads/t9": { ...THREAD, id: "t9", title: null, turns: [] },
  });
  renderPage(<ChatPage />, "/chat");

  await askQuestion("Ciao?");

  expect(await screen.findByRole("alert")).toHaveTextContent("Il modello non risponde");
  expect(screen.getByText("Ciao?")).toBeInTheDocument();
});

test("a request that fails without a response says the connection was lost", async () => {
  mockApi({
    "/api/chat/threads": [],
    "POST /api/chat/ask": () => {
      throw new TypeError("network"); // fetch itself fails: the backend is not there
    },
  });
  renderPage(<ChatPage />, "/chat");

  await askQuestion("Ciao?");

  expect(await screen.findByRole("alert")).toHaveTextContent("Connessione persa");
});

test("a follow-up is asked in the open thread", async () => {
  const fetchMock = mockApi({
    "/api/chat/threads": [THREAD],
    "/api/chat/threads/t1": { ...THREAD, turns: [turn("Quanto ho speso in pizza?", ANSWER)] },
    "POST /api/chat/ask": new Stream([{ type: "thread", id: "t1" }, ANSWER]),
  });
  renderPage(<ChatPage />, "/chat?thread=t1");
  await screen.findByRole("article", { name: "Risposta" });

  await askQuestion("E a ottobre?");

  await waitFor(() => {
    const asked = fetchMock.mock.calls.find(([url]) => String(url) === "/api/chat/ask");
    expect(JSON.parse(String(asked?.[1]?.body))).toEqual({ question: "E a ottobre?", thread_id: "t1" });
  });
});

test("threads are opened, renamed and deleted with confirmation; new clears the URL", async () => {
  let threads = [THREAD, OTHER];
  const fetchMock = mockApi({
    "/api/chat/threads": () => threads,
    "/api/chat/threads/t1": { ...THREAD, turns: [] },
    "/api/chat/threads/t2": { ...OTHER, turns: [] },
    "PATCH /api/chat/threads/t2": (_url: URL, init?: RequestInit) => {
      const { title } = JSON.parse(String(init?.body)) as { title: string };
      threads = threads.map((t) => (t.id === "t2" ? { ...t, title } : t));
      return { ...OTHER, title };
    },
    "DELETE /api/chat/threads/t2": () => {
      threads = threads.filter((t) => t.id !== "t2");
      return new Reply(204);
    },
  });
  renderPage(<ChatPage />, "/chat?thread=t1");
  const list = await screen.findByRole("navigation", { name: "Conversazioni" });

  fireEvent.click(await within(list).findByRole("button", { name: "Il fondo emergenza" }));
  // the router updates the URL a tick after the render: wait for it
  await waitFor(() => expect(screen.getByTestId("location")).toHaveTextContent("/chat?thread=t2"));

  fireEvent.click(within(list).getByRole("button", { name: "Rinomina «Il fondo emergenza»" }));
  const input = within(list).getByLabelText("Nuovo titolo");
  fireEvent.change(input, { target: { value: "Fondo" } });
  fireEvent.click(within(list).getByRole("button", { name: "Salva" }));
  expect(await within(list).findByRole("button", { name: "Fondo" })).toBeInTheDocument();

  fireEvent.click(within(list).getByRole("button", { name: "Elimina «Fondo»" }));
  const dialog = screen.getByRole("alertdialog"); // the shared confirmation (#222)
  expect(dialog).toHaveTextContent("Eliminare la conversazione «Fondo»?");
  fireEvent.click(within(dialog).getByRole("button", { name: "Annulla" }));
  expect(fetchMock.mock.calls.some(([, init]) => init?.method === "DELETE")).toBe(false);

  fireEvent.click(within(list).getByRole("button", { name: "Elimina «Fondo»" }));
  fireEvent.click(within(screen.getByRole("alertdialog")).getByRole("button", { name: "Elimina" }));
  await waitFor(() =>
    expect(within(list).queryByRole("button", { name: "Fondo" })).not.toBeInTheDocument(),
  );
  // the URL follows once the confirmation has closed
  await waitFor(() => expect(screen.getByTestId("location")).toHaveTextContent(/^\/chat$/));

  fireEvent.click(within(list).getByRole("button", { name: THREAD.title }));
  // the router updates the URL a tick after the render: wait for it
  await waitFor(() => expect(screen.getByTestId("location")).toHaveTextContent("/chat?thread=t1"));
  fireEvent.click(screen.getByRole("button", { name: "Nuova conversazione" }));
  // the router updates the URL a tick after the render: wait for it
  await waitFor(() => expect(screen.getByTestId("location")).toHaveTextContent(/^\/chat$/));
});

test("a total from the ledger cites the query it came from, linked to Movimenti", async () => {
  mockApi({
    "/api/chat/threads": [THREAD],
    "/api/chat/threads/t1": {
      ...THREAD,
      turns: [
        turn("Quanto ho speso a ottobre?", {
          text: "A ottobre hai speso 1.676,57 €.",
          verified: true,
          ledger: [
            {
              filters: { date_from: "2026-10-01", date_to: "2026-10-31", category: "🍝 Ristoranti" },
              count: 58,
            },
          ],
        }),
      ],
    },
  });
  renderPage(<ChatPage />, "/chat?thread=t1");

  const link = await screen.findByRole("link", {
    name: "Registro · 01/10/2026–31/10/2026 · 🍝 Ristoranti · 58 movimenti",
  });
  const href = new URL(link.getAttribute("href") ?? "", "http://localhost");
  expect(href.pathname).toBe("/movimenti");
  expect(Object.fromEntries(href.searchParams)).toEqual({
    date_from: "2026-10-01",
    date_to: "2026-10-31",
    category: "🍝 Ristoranti",
  });
});

test("an answer's Dettagli lists its steps in order, with the times", async () => {
  const fetchMock = mockApi({
    "/api/chat/threads": [THREAD],
    "/api/chat/threads/t1/steps/q1": [
      { at: "2026-12-01T10:00:00.000Z", step: "question", question: "Ottobre?" },
      {
        at: "2026-12-01T10:00:00.100Z",
        step: "model",
        tool_calls: ["query_ledger"],
        tokens: 845,
        input_tokens: 812,
        output_tokens: 33,
        finish: "tool_calls",
        ms: 1200,
      },
      {
        at: "2026-12-01T10:00:01.300Z",
        step: "tool",
        name: "query_ledger",
        args: { date_from: "2026-10-01" },
        result_chars: 2340,
        ms: 35,
      },
      { at: "2026-12-01T10:00:02.200Z", step: "check", ungrounded: [], market_timing: [] },
      { at: "2026-12-01T10:00:02.300Z", step: "answer", verified: true, ms: 2300 },
    ],
    "/api/chat/threads/t1": {
      ...THREAD,
      turns: [{ ...turn("Ottobre?", ANSWER), question_id: "q1" }],
    },
  });
  renderPage(<ChatPage />, "/chat?thread=t1");

  const answer = await screen.findByRole("article", { name: "Risposta" });
  expect(fetchMock.mock.calls.some(([u]) => String(u).includes("/steps/"))).toBe(false);
  fireEvent.click(within(answer).getByRole("button", { name: "Dettagli" }));

  const steps = await within(answer).findByRole("list", { name: "Passi della risposta" });
  // a timeline (#239): each step says what it did, then its time, then its figures
  const items = within(steps).getAllByRole("listitem").map((li) => li.textContent);
  expect(items).toEqual([
    "Domanda ricevuta+0,0 s",
    "Modello: chiama query_ledger+0,1 s1,2 s · 845 token (812 in, 33 out) · fine: tool_calls",
    "Strumento query_ledger (date_from: 2026-10-01)+1,3 s2340 caratteri · 35 ms",
    "Verifica superata+2,2 s",
    "Risposta mostrata+2,3 s2,3 s in totale",
  ]);
  // above the answer's text, as a chatbot shows its work first
  expect(answer.firstElementChild).toContainElement(steps);
  fireEvent.click(within(answer).getByRole("button", { name: "Nascondi dettagli" }));
  expect(within(answer).queryByRole("list", { name: "Passi della risposta" })).toBeNull();
});

test("Dettagli shows a past deadline the check caught (#264)", async () => {
  mockApi({
    "/api/chat/threads": [THREAD],
    "/api/chat/threads/t1/steps/q1": [
      { at: "2026-12-10T10:00:00.000Z", step: "question", question: "Cosa devo fare?" },
      { at: "2026-12-10T10:00:01.000Z", step: "check", ungrounded: [], stale_dates: ["03/12"], market_timing: [] },
      { at: "2026-12-10T10:00:02.000Z", step: "check", ungrounded: [], stale_dates: [], market_timing: [] },
      { at: "2026-12-10T10:00:02.100Z", step: "answer", verified: true, ms: 2100 },
    ],
    "/api/chat/threads/t1": { ...THREAD, turns: [{ ...turn("Cosa devo fare?", ANSWER), question_id: "q1" }] },
  });
  renderPage(<ChatPage />, "/chat?thread=t1");

  const answer = await screen.findByRole("article", { name: "Risposta" });
  fireEvent.click(within(answer).getByRole("button", { name: "Dettagli" }));
  const steps = await within(answer).findByRole("list", { name: "Passi della risposta" });
  const items = within(steps).getAllByRole("listitem").map((li) => li.textContent);
  expect(items[1]).toContain("Scadenze passate scritte come future: 03/12");
  expect(items[2]).toContain("Verifica superata");
});

// Interruptions (#256)

function heldStream(): { response: Response; cancelled: () => boolean } {
  let cancelled = false;
  const encoder = new TextEncoder();
  const response = new Response(
    new ReadableStream({
      start(controller) {
        controller.enqueue(encoder.encode(JSON.stringify({ type: "thread", id: "t1" }) + "\n"));
        controller.enqueue(encoder.encode(JSON.stringify({ type: "token", text: "Hai " }) + "\n"));
      },
      cancel() {
        cancelled = true;
      },
    }),
  );
  return { response, cancelled: () => cancelled };
}

test("Stop ends the request and leaves the question as interrupted, with Riprova", async () => {
  const held = heldStream();
  let signal: AbortSignal | undefined;
  const fetchMock = mockApi({
    "/api/chat/threads": [THREAD],
    "/api/chat/threads/t1": { ...THREAD, turns: [] },
    "POST /api/chat/ask": (_url: URL, init?: RequestInit) => {
      signal = init?.signal ?? undefined;
      return held.response;
    },
  });
  renderPage(<ChatPage />, "/chat?thread=t1");
  await askQuestion("Quanto ho speso?");
  expect(await screen.findByText("Hai")).toBeInTheDocument();

  fireEvent.click(screen.getByRole("button", { name: "Interrompi" }));

  expect(await screen.findByText("Risposta interrotta")).toBeInTheDocument();
  expect(signal?.aborted).toBe(true);
  expect(screen.queryByText("Hai")).not.toBeInTheDocument();
  expect(screen.getByRole("button", { name: "Invia" })).toBeInTheDocument();

  fireEvent.click(screen.getByRole("button", { name: "Riprova" }));
  await waitFor(() => {
    const asks = fetchMock.mock.calls.filter(([url]) => String(url) === "/api/chat/ask");
    expect(asks).toHaveLength(2);
    expect(JSON.parse(String(asks[1]?.[1]?.body))).toEqual({ question: "Quanto ho speso?", thread_id: "t1" });
  });
});

test("a question left by a restart shows as interrupted and Riprova asks it again", async () => {
  const fetchMock = mockApi({
    "/api/chat/threads": [THREAD],
    "/api/chat/threads/t1": {
      ...THREAD,
      turns: [],
      pending: { question: "Quanto ho speso?", asked_at: "2026-12-01T10:00:00Z", running: false },
    },
    "POST /api/chat/ask": new Stream([{ type: "thread", id: "t1" }, ANSWER]),
  });
  renderPage(<ChatPage />, "/chat?thread=t1");

  expect(await screen.findByText("Risposta interrotta")).toBeInTheDocument();
  expect(screen.getByText("Quanto ho speso?")).toBeInTheDocument();
  fireEvent.click(screen.getByRole("button", { name: "Riprova" }));

  await waitFor(() => {
    const asked = fetchMock.mock.calls.find(([url]) => String(url) === "/api/chat/ask");
    expect(JSON.parse(String(asked?.[1]?.body))).toEqual({ question: "Quanto ho speso?", thread_id: "t1" });
  });
});

test("a question still being answered elsewhere shows as in progress, not interrupted", async () => {
  mockApi({
    "/api/chat/threads": [THREAD],
    "/api/chat/threads/t1": {
      ...THREAD,
      turns: [],
      pending: { question: "Quanto ho speso?", asked_at: "2026-12-01T10:00:00Z", running: true },
    },
  });
  renderPage(<ChatPage />, "/chat?thread=t1");

  expect(await screen.findByText("Risposta in corso…")).toBeInTheDocument();
  expect(screen.queryByText("Risposta interrotta")).not.toBeInTheDocument();
});

test("a second question while the thread answers says to wait", async () => {
  mockApi({
    "/api/chat/threads": [THREAD],
    "/api/chat/threads/t1": { ...THREAD, turns: [] },
    "POST /api/chat/ask": new Reply(409, { key: "error.chatBusy" }),
  });
  renderPage(<ChatPage />, "/chat?thread=t1");

  await askQuestion("E a ottobre?");

  expect(await screen.findByRole("alert")).toHaveTextContent("Attendi la risposta in corso");
  expect(screen.queryByRole("button", { name: "Riprova" })).not.toBeInTheDocument();
});

test("a stream cut short says the connection was lost", async () => {
  mockApi({
    "/api/chat/threads": [],
    "POST /api/chat/ask": new Stream([{ type: "thread", id: "t9" }, { type: "token", text: "Hai " }]),
    "/api/chat/threads/t9": { ...THREAD, id: "t9", title: null, turns: [] },
  });
  renderPage(<ChatPage />, "/chat");

  await askQuestion("Ciao?");

  expect(await screen.findByRole("alert")).toHaveTextContent("Connessione persa");
});
