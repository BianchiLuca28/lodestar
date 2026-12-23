import { fireEvent, screen, waitFor, within } from "@testing-library/react";

import { Nav } from "@/components/Nav";
import { mockApi, renderPage, Reply, sent } from "@/test-utils";

import { InboxPage } from "./InboxPage";

const nbsp = (s: string | null) => (s ?? "").replace(/\s/g, " ");

function line(over: Record<string, unknown> = {}) {
  return {
    date: "2026-03-14",
    amount: "50.00",
    from_account: "Banca Aurora",
    to_account: null,
    category: "🍝 Ristoranti",
    subcategory: "Pizzeria",
    note: "Cena",
    tag: null,
    exclude_from_stats: false,
    possible_duplicates: [],
    ...over,
  };
}

function draft(id: number, lines = [line()], over: Record<string, unknown> = {}) {
  return {
    id,
    status: "pending",
    version: 1,
    source: "telegram",
    origin_text: `Messaggio ${id}`,
    confidence: null,
    review_notes: [],
    created_at: "2026-03-14T19:30:00Z",
    decided_at: null,
    lines,
    ...over,
  };
}

const TWO = [
  draft(1, [line(), line({ amount: "25.00", from_account: null, to_account: "Banca Aurora", note: "Rimborso" })]),
  draft(2, [line({ amount: "12.00", possible_duplicates: [7] })]),
];

afterEach(() => vi.unstubAllGlobals());

function cards() {
  return screen.getAllByRole("article");
}

it("shows each draft with its message, Italian amounts and the duplicate badge", async () => {
  mockApi({ "/api/drafts": TWO });
  renderPage(<InboxPage />, "/inbox");

  await waitFor(() => expect(cards()).toHaveLength(2));
  const [first, second] = cards() as [HTMLElement, HTMLElement];
  expect(first.textContent).toContain("Messaggio 1");
  expect(nbsp(first.textContent)).toContain("−50,00 €");
  expect(nbsp(first.textContent)).toContain("+25,00 €");
  expect(within(first).queryByText("Possibile duplicato")).toBeNull();
  expect(within(second).getByText("Possibile duplicato")).toBeInTheDocument();
});

it("approves and rejects a draft", async () => {
  const api = mockApi({ "/api/drafts": TWO, "POST /api/drafts": draft(1, [line()], { status: "approved" }) });
  renderPage(<InboxPage />, "/inbox");

  await waitFor(() => expect(cards()).toHaveLength(2));
  const [first, second] = cards() as [HTMLElement, HTMLElement];
  fireEvent.click(within(first).getByRole("button", { name: "Approva" }));
  await waitFor(() => expect(sent(api, "POST", "/api/drafts")).toHaveLength(1));
  // The buttons wait while a decision is saving.
  await waitFor(() => expect(within(second).getByRole("button", { name: "Rifiuta" })).toBeEnabled());
  fireEvent.click(within(second).getByRole("button", { name: "Rifiuta" }));
  await waitFor(() => expect(sent(api, "POST", "/api/drafts")).toHaveLength(2));
  const paths = sent(api, "POST", "/api/drafts").map(([url]) => url.pathname);
  expect(paths).toEqual(["/api/drafts/1/approve", "/api/drafts/2/reject"]);
});

it("editing one line sends every line with that one replaced", async () => {
  const api = mockApi({ "/api/drafts": TWO, "PUT /api/drafts": draft(1) });
  renderPage(<InboxPage />, "/inbox");

  await waitFor(() => expect(cards()).toHaveLength(2));
  const first = cards()[0] as HTMLElement;
  fireEvent.click(within(first).getAllByRole("button", { name: "Modifica riga" })[0] as HTMLElement);
  const amount = within(first).getByLabelText("Importo");
  fireEvent.change(amount, { target: { value: "48,00" } });
  fireEvent.click(within(first).getByRole("button", { name: "Salva" }));

  await waitFor(() => expect(sent(api, "PUT", "/api/drafts/1/lines")).toHaveLength(1));
  const body = sent(api, "PUT", "/api/drafts/1/lines")[0]?.[1] as { lines: { amount: string; note: string }[] };
  expect(body.lines.map((l) => l.amount)).toEqual(["48.00", "25.00"]);
  expect(body.lines[1]?.note).toBe("Rimborso");
});

it("approve all skips what the import's approve all skips, and says why per reason", async () => {
  const drafts = [
    ...TWO,
    draft(3, [line()], { review_notes: [{ code: "coupon_not_in_calendar", params: {} }] }),
    draft(4, [line({ category: "" })]),
  ];
  const api = mockApi({ "/api/drafts": drafts, "POST /api/drafts": { approved: [1], failed: [] } });
  renderPage(<InboxPage />, "/inbox");

  fireEvent.click(await screen.findByRole("button", { name: "Approva tutte (1)" }));
  await waitFor(() => expect(sent(api, "POST", "/api/drafts")).toHaveLength(1));
  // One request: the server approves them all, even if the page is closed (#261).
  const [url, body] = sent(api, "POST", "/api/drafts")[0] ?? [];
  expect(url?.pathname).toBe("/api/drafts/approve");
  expect(body).toEqual({ ids: [1] });
  const result = await screen.findByRole("status", { name: "Esito approvazione" });
  expect(result.textContent).toBe(
    "1 approvata · 3 restano: 1 senza categoria, 1 possibile duplicato, 1 da controllare",
  );
});

it("shows why a draft needs review, in Italian, with its values formatted", async () => {
  const notes = [
    { code: "receipt_lines_total", params: { drafted: "12.5", total: "15.00" } },
    { code: "invalid_line", params: { line: "1", error: "error.unknownCategory", detail: "x" } },
  ];
  mockApi({ "/api/drafts": [draft(3, [line()], { review_notes: notes })] });
  renderPage(<InboxPage />, "/inbox");
  const alert = await screen.findByRole("alert");
  expect(alert.textContent?.replace(/\s/g, " ")).toContain("Da controllare");
  const items = within(alert).getAllByRole("listitem").map((li) => li.textContent?.replace(/\s/g, " "));
  expect(items).toEqual([
    "Le righe sommano 12,50 €, il documento dice 15,00 €.",
    "Riga 1: Categoria sconosciuta.",
  ]);
});

it("a note from before codes is shown as it was written", async () => {
  const notes = [{ code: "text", params: { text: "line 1: unknown category 'Pizza'" } }];
  mockApi({ "/api/drafts": [draft(3, [line()], { review_notes: notes })] });
  renderPage(<InboxPage />, "/inbox");
  expect((await screen.findByRole("alert")).textContent).toContain("line 1: unknown category 'Pizza'");
});

it("shows the photo a receipt draft was read from", async () => {
  mockApi({
    "/api/drafts": [
      draft(4, [line()], { source: "receipt", has_photo: true, photo_text: "SPACE-ARENA · TOTALE 26,50" }),
      draft(5),
    ],
  });
  renderPage(<InboxPage />, "/inbox");
  const photo = await screen.findByAltText("Foto dello scontrino");
  expect(photo.getAttribute("src")).toBe("/api/drafts/4/photo");
  expect(screen.getAllByAltText("Foto dello scontrino")).toHaveLength(1);
  expect(screen.getByText("Testo letto dalla foto")).toBeTruthy();
  expect(screen.getByText(/TOTALE 26,50/)).toBeTruthy();
});

it("shows the empty state", async () => {
  mockApi({ "/api/drafts": [] });
  renderPage(<InboxPage />, "/inbox");
  const empty = await screen.findByText("Nessuna bozza da controllare.");
  // space below, so an "Approva tutte" result under it doesn't touch it (#266)
  expect(empty.closest(".mb-4")).not.toBeNull();
});

it("shows the pending count in the nav", async () => {
  mockApi({ "/api/drafts": TWO });
  renderPage(<Nav />, "/");
  const link = await screen.findByRole("link", { name: /Inbox/ });
  await waitFor(() => expect(link.textContent).toContain("2"));
});

// Bank statements (issue #134)

const REPORT = {
  id: 1,
  account: "Banca Aurora",
  format: "Intesa Sanpaolo",
  file_name: "lista_operazioni.xlsx",
  created_at: "2026-12-03T10:00:00Z",
  rows_read: 15,
  drafts_created: 14,
  to_check: 0,
  skipped: [{ row: 20, reason: "notBooked", ref: null }],
};

async function openImport() {
  fireEvent.click(await screen.findByRole("button", { name: "Importa estratto conto" }));
  return within(await screen.findByRole("dialog", { name: "Importa estratto conto" }));
}

function chooseFile(dialog: ReturnType<typeof within>, name = "lista_operazioni.xlsx") {
  const file = new File(["fake xlsx"], name, {
    type: "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
  });
  fireEvent.change(dialog.getByLabelText("File (XLSX)"), { target: { files: [file] } });
  return file;
}

it("imports a statement into the chosen account and shows the report", async () => {
  const fetchMock = mockApi({ "/api/drafts": [], "POST /api/bank-imports": REPORT });
  renderPage(<InboxPage />, "/inbox");
  const dialog = await openImport();
  expect(dialog.getByLabelText("Conto")).toHaveValue("Banca Aurora"); // the default account
  const file = chooseFile(dialog);
  fireEvent.click(dialog.getByRole("button", { name: "Importa" }));

  const report = await screen.findByRole("status", { name: "Esito importazione" });
  expect(nbsp(report.textContent)).toContain("Intesa Sanpaolo");
  expect(nbsp(report.textContent)).toContain("15 movimenti letti · 14 bozze nuove");
  expect(nbsp(report.textContent)).toContain("Riga 20: non ancora contabilizzato");
  const call = fetchMock.mock.calls.find(([, init]) => init?.method === "POST");
  const url = new URL(String(call?.[0]), "http://localhost");
  expect(url.pathname).toBe("/api/bank-imports");
  expect(url.searchParams.get("account")).toBe("Banca Aurora");
  expect(url.searchParams.get("file_name")).toBe("lista_operazioni.xlsx");
  expect(call?.[1]?.body).toBe(file);
});

it("uploads receipt photos one at a time; one failing doesn't stop the others", async () => {
  const names: string[] = [];
  const fetchMock = mockApi({
    "/api/drafts": [],
    "POST /api/receipts": (url: URL) => {
      const name = url.searchParams.get("file_name") ?? "";
      names.push(name);
      return name === "buio.jpg"
        ? new Reply(422, { key: "error.receiptUnreadable", field: "file", message: "x" })
        : draft(9, [line()], { source: "receipt", has_photo: true });
    },
  });
  renderPage(<InboxPage />, "/inbox");
  const input = await screen.findByLabelText("Carica scontrino o fattura", { selector: "input" });
  expect(input.getAttribute("accept")).toContain("application/pdf"); // invoices and bills (#157)
  const photos = ["pub.jpg", "buio.jpg", "IMG_0001.HEIC", "bolletta.pdf"].map(
    (name) => new File(["x"], name, { type: name.endsWith(".pdf") ? "application/pdf" : "image/jpeg" }),
  );
  fireEvent.change(input, { target: { files: photos } });

  const progress = await screen.findByRole("complementary", { name: "Lettura dei documenti" });
  await waitFor(() => expect(within(progress).getAllByText("bozza creata")).toHaveLength(3));
  expect(within(progress).getByText("non letto")).toBeTruthy();
  expect(within(progress).getByText(/Non riesco a leggere il totale/)).toBeTruthy();
  expect(names).toEqual(["pub.jpg", "buio.jpg", "IMG_0001.HEIC", "bolletta.pdf"]); // in order, each one sent
  const posts = fetchMock.mock.calls.filter(([, init]) => init?.method === "POST");
  expect(posts[0]?.[1]?.body).toBe(photos[0]);
  fireEvent.click(within(progress).getByRole("button", { name: "Chiudi" }));
  expect(screen.queryByRole("complementary", { name: "Lettura dei documenti" })).toBeNull();
});

const GUESS = {
  date: "Started Date",
  note: "Description",
  amount: "Amount",
  money_in: null,
  money_out: null,
  details: null,
  hint: null,
  status: "State",
  skip: ["PENDING"],
  date_format: "ymd",
  decimal: ".",
};
const TABLE = {
  sheet: "Statement",
  header_row: 4,
  columns: ["Started Date", "Description", "Amount", "State"].map((name) => ({ name, kind: "testo" })),
  rows: [["2026-11-18 14:02:11", "Libreria Rossi", "-12.50", "COMPLETED"]],
  data_rows: 6,
  values: { State: ["COMPLETED", "PENDING"] },
  known: null,
  guess: GUESS,
  model_down: false,
};
const PREVIEW = {
  lines: [{ row: 6, date: "2026-11-18", amount: "12.50", direction: "out", note: "Libreria Rossi" }],
  movements: 4,
  skipped: [{ row: 5, reason: "notBooked" }],
};
const SAVED = { name: "saved-1", label: "Revolut", id: 1, header: [], columns: GUESS };

it("a file in an unknown format opens Nuovo formato: guess, preview, save, import", async () => {
  let imports = 0;
  const api = mockApi({
    "/api/drafts": [],
    "POST /api/bank-imports": (url: URL) => {
      imports += 1;
      return url.searchParams.get("format") === "saved-1"
        ? { ...REPORT, format: "Revolut" }
        : new Reply(422, { key: "error.unknownBankFormat", field: "file", message: "x" });
    },
    "POST /api/bank-formats/detect": TABLE,
    "POST /api/bank-formats/preview": PREVIEW,
    "POST /api/bank-formats": SAVED,
  });
  renderPage(<InboxPage />, "/inbox");
  const dialog = await openImport();
  const file = chooseFile(dialog, "statement.xlsx");
  fireEvent.click(dialog.getByRole("button", { name: "Importa" }));

  const mapping = within(await screen.findByRole("dialog", { name: "Nuovo formato" }));
  expect(await mapping.findByText(/Proposta del modello locale/)).toBeInTheDocument();
  expect(mapping.getByText("Libreria Rossi")).toBeInTheDocument(); // the file's own rows
  expect(mapping.getByLabelText("Data")).toHaveValue("Started Date"); // pre-filled
  expect(mapping.getByLabelText("Importo")).toHaveValue("Amount");
  expect(mapping.getByLabelText("Formato delle date scritte come testo")).toHaveValue("ymd");
  expect(mapping.getByRole("checkbox", { name: "PENDING" })).toBeChecked();
  expect(mapping.getByRole("button", { name: "Salva e importa" })).toBeDisabled(); // preview first

  fireEvent.click(mapping.getByRole("button", { name: "Anteprima" }));
  const preview = await mapping.findByRole("region", { name: "Anteprima" });
  expect(nbsp(preview.textContent)).toContain("4 movimenti da importare");
  expect(nbsp(preview.textContent)).toContain("18/11/2026−12,50 €uscitaLibreria Rossi");
  const [previewCall] = sent(api, "POST", "/api/bank-formats/preview");
  expect(JSON.parse(previewCall?.[0].searchParams.get("columns") ?? "{}")).toMatchObject({
    date: "Started Date",
    amount: "Amount",
    skip: ["PENDING"],
  });

  fireEvent.change(mapping.getByLabelText("Nome del formato"), { target: { value: "Revolut" } });
  fireEvent.click(mapping.getByRole("button", { name: "Salva e importa" }));
  const report = await screen.findByRole("status", { name: "Esito importazione" });
  expect(report.textContent).toContain("Revolut");
  const [saveCall] = sent(api, "POST", "/api/bank-formats").filter(
    ([url]) => url.pathname === "/api/bank-formats",
  );
  expect(saveCall?.[1]).toMatchObject({
    label: "Revolut",
    header: ["Started Date", "Description", "Amount", "State"],
  });
  const last = sent(api, "POST", "/api/bank-imports").at(-1);
  expect(last?.[0].searchParams.get("format")).toBe("saved-1");
  expect(imports).toBe(2);
  expect(screen.queryByRole("dialog", { name: "Nuovo formato" })).toBeNull();
  expect(sent(api, "POST", "/api/bank-formats/detect")).toHaveLength(1); // one model call
  expect(api.mock.calls.find(([u]) => String(u).includes("/detect"))?.[1]?.body).toBe(file);
});

it("with the model down the new format's form starts empty and says so", async () => {
  mockApi({
    "/api/drafts": [],
    "POST /api/bank-imports": new Reply(422, { key: "error.unknownBankFormat", field: "file", message: "x" }),
    "POST /api/bank-formats/detect": { ...TABLE, guess: null, model_down: true },
  });
  renderPage(<InboxPage />, "/inbox");
  const dialog = await openImport();
  chooseFile(dialog, "statement.xlsx");
  fireEvent.click(dialog.getByRole("button", { name: "Importa" }));
  const mapping = within(await screen.findByRole("dialog", { name: "Nuovo formato" }));
  expect(await mapping.findByText(/Il modello non risponde/)).toBeInTheDocument();
  expect(mapping.getByLabelText("Data")).toHaveValue("");
  expect(mapping.getByRole("button", { name: "Anteprima" })).toBeDisabled();
});

it("a saved format can be chosen at upload, renamed and deleted", async () => {
  const api = mockApi({
    "/api/drafts": [],
    "/api/bank-formats": [
      { name: "intesa", label: "Intesa Sanpaolo", id: null, header: [], columns: null },
      SAVED,
    ],
    "PATCH /api/bank-formats": { ...SAVED, label: "Revolut EUR" },
    "DELETE /api/bank-formats": new Reply(204, null),
    "POST /api/bank-imports": { ...REPORT, format: "Revolut" },
  });
  renderPage(<InboxPage />, "/inbox");
  const dialog = await openImport();
  const format = dialog.getByLabelText("Formato");
  await waitFor(() => expect(within(format).getByRole("option", { name: "Revolut" })).toBeTruthy());
  fireEvent.change(format, { target: { value: "saved-1" } });

  fireEvent.click(dialog.getByText("Formati salvati"));
  fireEvent.click(dialog.getByRole("button", { name: "Rinomina" }));
  fireEvent.change(dialog.getByRole("textbox", { name: "Rinomina" }), { target: { value: "Revolut EUR" } });
  fireEvent.click(dialog.getByRole("button", { name: "Salva" }));
  await waitFor(() => expect(sent(api, "PATCH", "/api/bank-formats/1")).toHaveLength(1));
  expect(sent(api, "PATCH", "/api/bank-formats/1")[0]?.[1]).toEqual({ label: "Revolut EUR" });
  fireEvent.click(dialog.getByRole("button", { name: "Elimina" }));
  fireEvent.click(dialog.getByRole("button", { name: "Conferma eliminazione" }));
  await waitFor(() => expect(sent(api, "DELETE", "/api/bank-formats/1")).toHaveLength(1));

  chooseFile(dialog, "statement.xlsx");
  fireEvent.click(dialog.getByRole("button", { name: "Importa" }));
  await screen.findByRole("status", { name: "Esito importazione" });
  expect(sent(api, "POST", "/api/bank-imports")[0]?.[0].searchParams.get("format")).toBe("saved-1");
});

it("a line without a category asks for one and is left out of Approva tutte", async () => {
  const toCategorise = draft(5, [line({ category: "", subcategory: null, note: "Coop" })], {
    source: "bank_xlsx",
    bank_import_id: 1,
  });
  mockApi({ "/api/drafts": [draft(1), toCategorise] });
  renderPage(<InboxPage />, "/inbox");
  await waitFor(() => expect(cards()).toHaveLength(2));
  expect(within(cards()[1] as HTMLElement).getByText("Scegli la categoria")).toBeInTheDocument();
  expect(screen.getByRole("button", { name: "Approva tutte (1)" })).toBeInTheDocument();
});

it("the report says what was already recorded and what to check", async () => {
  const report = {
    ...REPORT,
    drafts_created: 10,
    to_check: 1,
    skipped: [
      { row: 20, reason: "notBooked", ref: null },
      { row: 31, reason: "inLedger", ref: 12 },
      { row: 32, reason: "inLedger", ref: 13 },
      { row: 22, reason: "inInbox", ref: 4 },
    ],
  };
  mockApi({ "/api/drafts": [], "POST /api/bank-imports": report });
  renderPage(<InboxPage />, "/inbox");
  const dialog = await openImport();
  chooseFile(dialog);
  fireEvent.click(dialog.getByRole("button", { name: "Importa" }));
  const status = await screen.findByRole("status", { name: "Esito importazione" });
  const text = nbsp(status.textContent);
  expect(text).toContain("2 già nel registro");
  expect(text).toContain("1 già in Inbox");
  expect(text).toContain("10 bozze nuove, 1 da verificare");
  expect(text).toContain("Riga 20: non ancora contabilizzato");
  expect(text).not.toContain("Riga 31"); // recorded rows are counted, not listed
});


// Bulk approval of an import (issue #136)

const IMPORT = {
  id: 1,
  account: "Banca Aurora",
  format: "Intesa Sanpaolo",
  file_name: "lista_operazioni.xlsx",
  created_at: "2026-12-03T10:00:00Z",
  pending: 2,
};

const imported = (id: number, category: string) =>
  draft(id, [line({ category, subcategory: null, note: `Movimento ${id}` })], {
    source: "bank_xlsx",
    bank_import_id: 1,
  });

it("an import's drafts are grouped under it, with its own Approva tutte and what stays", async () => {
  mockApi({
    "/api/drafts": [draft(1), imported(5, "🥦 Spesa"), imported(6, "")],
    "/api/bank-imports": [IMPORT],
  });
  renderPage(<InboxPage />, "/inbox");
  const group = await screen.findByRole("region", { name: /lista_operazioni\.xlsx/ });
  expect(nbsp(group.textContent)).toContain("Banca Aurora");
  expect(nbsp(group.textContent)).toContain("03/12/2026");
  expect(nbsp(group.textContent)).toContain("2 in attesa");
  expect(within(group).getAllByRole("article")).toHaveLength(2);
  expect(within(group).getByRole("button", { name: "Approva tutte (1)" })).toBeInTheDocument();
  expect(nbsp(group.textContent)).toContain("1 resta da completare");
  // the general button covers only the drafts outside imports
  const general = screen.getAllByRole("button", { name: /Approva tutte/ });
  expect(general).toHaveLength(2);
});

it("approving an import shows what was approved and what stays", async () => {
  const fetchMock = mockApi({
    "/api/drafts": [imported(5, "🥦 Spesa"), imported(6, "")],
    "/api/bank-imports": [IMPORT],
    "POST /api/bank-imports/1/approve": {
      approved: [5],
      left: [{ draft_id: 6, reason: "noCategory" }],
    },
  });
  renderPage(<InboxPage />, "/inbox");
  const group = await screen.findByRole("region", { name: /lista_operazioni\.xlsx/ });
  fireEvent.click(within(group).getByRole("button", { name: "Approva tutte (1)" }));
  const status = await screen.findByRole("status", { name: "Esito approvazione" });
  expect(nbsp(status.textContent)).toContain("1 approvata");
  expect(nbsp(status.textContent)).toContain("1 resta: 1 senza categoria");
  expect(
    fetchMock.mock.calls.some(
      ([url, init]) => String(url) === "/api/bank-imports/1/approve" && init?.method === "POST",
    ),
  ).toBe(true);
});

// Category suggestions (issue #137)

it("a line still being categorised says so, and its import counts it", async () => {
  mockApi({
    "/api/drafts": [
      imported(5, "🥦 Spesa"),
      { ...imported(6, ""), categorising: true },
      { ...imported(7, ""), categorising: true },
    ],
    "/api/bank-imports": [{ ...IMPORT, pending: 3 }],
  });
  renderPage(<InboxPage />, "/inbox");
  const group = await screen.findByRole("region", { name: /lista_operazioni\.xlsx/ });
  expect(nbsp(group.textContent)).toContain("2 in categorizzazione");
  const [, waiting] = within(group).getAllByRole("article") as [HTMLElement, HTMLElement];
  expect(waiting.textContent).toContain("Categoria in arrivo…");
  expect(waiting.textContent).not.toContain("Scegli la categoria");
});

// Fineco (issue #138)

it("a Fineco report counts the trades already recorded and offers its final balance as a check", async () => {
  mockApi({
    "/api/drafts": [],
    "POST /api/bank-imports": {
      ...REPORT,
      account: "Broker Orsa",
      format: "Fineco",
      rows_read: 12,
      drafts_created: 9,
      skipped: [
        { row: 14, reason: "inNet", ref: null },
        { row: 20, reason: "inTrades", ref: 4 },
      ],
      final_balance: { date: "2026-11-20", amount: "2346.80" },
    },
  });
  renderPage(<InboxPage />, "/inbox");
  const dialog = await openImport();
  chooseFile(dialog, "movimenti.xlsx");
  fireEvent.click(dialog.getByRole("button", { name: "Importa" }));

  const report = await screen.findByRole("status", { name: "Esito importazione" });
  const text = nbsp(report.textContent);
  expect(text).toContain("12 movimenti letti · 1 operazione già registrata · 1 ritenuta inclusa nell'importo netto · 9 bozze nuove");
  expect(text).not.toContain("Riga 20"); // counted, not listed
  expect(text).toContain("Saldo finale secondo Fineco al 20/11/2026: 2.346,80 €");
  const link = within(report).getByRole("link", { name: "Verifica saldo" });
  const href = new URL(link.getAttribute("href") ?? "", "http://localhost");
  expect(href.pathname).toBe("/movimenti");
  expect(href.searchParams.get("verifica")).toBe("Broker Orsa");
  expect(href.searchParams.get("data")).toBe("2026-11-20");
  expect(href.searchParams.get("saldo")).toBe("2346.80");
});

// Fineco's investment movements (issue #139)

const PROPOSAL = imported(7, "📊 Investimenti");
Object.assign(PROPOSAL, {
  origin_text: "Compravendita Titoli VANGUARD FTSE ALL-WORLD UCITS ETF Qta/Val.nom. 3,000000",
  proposal: { kind: "trade", side: "buy", instrument_id: 9, quantity: "3", price: null },
  lines: [line({ date: "2026-10-09", amount: "362.40", from_account: "Broker Orsa", category: "📊 Investimenti", subcategory: null, exclude_from_stats: true })],
});

const VWCE = {
  id: 9,
  ticker: "VWCE",
  isin: "IE00BK5BQT80",
  name: "Vanguard FTSE All-World",
  asset_class: "equity_etf",
  bucket: "P4",
};

it("a trade proposal is recorded with the trade form, prefilled, not approved", async () => {
  const api = mockApi({
    "/api/drafts": [PROPOSAL],
    "/api/instruments": [VWCE],
    "POST /api/trades/preview": { value: "362.40", lines: [] },
    "POST /api/trades": { id: 4 },
  });
  renderPage(<InboxPage />, "/inbox");
  const [card] = (await screen.findAllByRole("article")) as [HTMLElement];
  expect(within(card).queryByRole("button", { name: "Approva" })).toBeNull();
  expect(card.textContent).toContain("registrala come operazione");
  fireEvent.click(within(card).getByRole("button", { name: "Registra l'operazione" }));

  const form = await screen.findByRole("form", { name: "Operazione" });
  expect(nbsp(form.textContent)).toContain("Dall'estratto conto: 362,40 € il 09/10/2026");
  expect(within(form).getByLabelText("Strumento")).toHaveValue("9");
  expect(within(form).getByLabelText("Conto")).toHaveValue("Broker Orsa");
  fireEvent.change(within(form).getByLabelText("Prezzo"), { target: { value: "120,80" } });
  fireEvent.click(within(form).getByRole("button", { name: "Continua" }));
  fireEvent.click(await within(form).findByRole("button", { name: "Conferma" }));

  const recorded = () => sent(api, "POST", "/api/trades").filter(([u]) => u.pathname === "/api/trades");
  await waitFor(() => expect(recorded()).toHaveLength(1));
  const [[url, body]] = recorded() as [[URL, unknown]];
  expect(url.searchParams.get("draft_id")).toBe("7");
  expect(body).toMatchObject({
    instrument_id: 9,
    side: "buy",
    quantity: "3",
    price: "120.8",
    account: "Broker Orsa",
    date: "2026-10-09",
  });
});

it("approving an import says which trades and notes are left to the user", async () => {
  mockApi({
    "/api/drafts": [imported(5, "🥦 Spesa"), PROPOSAL],
    "/api/bank-imports": [IMPORT],
    "POST /api/bank-imports/1/approve": {
      approved: [5],
      left: [
        { draft_id: 7, reason: "tradeProposal" },
        { draft_id: 8, reason: "reviewNote" },
      ],
    },
  });
  renderPage(<InboxPage />, "/inbox");
  const group = await screen.findByRole("region", { name: /lista_operazioni\.xlsx/ });
  fireEvent.click(within(group).getByRole("button", { name: "Approva tutte (1)" }));
  const status = await screen.findByRole("status", { name: "Esito approvazione" });
  expect(nbsp(status.textContent)).toContain(
    "2 restano: 1 operazione da registrare, 1 da controllare",
  );
});

it("rejects the possible duplicates outside imports after a confirmation, and nothing else", async () => {
  const api = mockApi({ "/api/drafts": TWO, "POST /api/drafts": draft(2, [line()], { status: "rejected" }) });
  renderPage(<InboxPage />, "/inbox");

  fireEvent.click(await screen.findByRole("button", { name: "Rifiuta i duplicati (1)" }));
  expect(sent(api, "POST", "/api/drafts")).toHaveLength(0); // a first click only asks
  fireEvent.click(screen.getByRole("button", { name: "Annulla" }));
  expect(screen.getByRole("button", { name: "Rifiuta i duplicati (1)" })).toBeInTheDocument();

  fireEvent.click(screen.getByRole("button", { name: "Rifiuta i duplicati (1)" }));
  fireEvent.click(screen.getByRole("button", { name: "Conferma: rifiuta 1 bozza" }));
  await waitFor(() => expect(sent(api, "POST", "/api/drafts")).toHaveLength(1));
  expect(sent(api, "POST", "/api/drafts")[0]?.[0].pathname).toBe("/api/drafts/2/reject");
});

it("an import's possible duplicates are rejected from its group, even when none is ready", async () => {
  const dup = (id: number) =>
    draft(id, [line({ possible_duplicates: [7], note: `Movimento ${id}` })], {
      source: "bank_xlsx",
      bank_import_id: 1,
    });
  const api = mockApi({
    "/api/drafts": [draft(1), dup(5), dup(6)],
    "/api/bank-imports": [IMPORT],
    "POST /api/drafts": draft(5, [line()], { status: "rejected" }),
  });
  renderPage(<InboxPage />, "/inbox");
  const group = await screen.findByRole("region", { name: /lista_operazioni\.xlsx/ });
  expect(within(group).queryByRole("button", { name: /Approva tutte/ })).toBeNull();
  // the general one counts only the drafts outside imports: none is a duplicate there
  expect(screen.queryAllByRole("button", { name: /Rifiuta i duplicati/ })).toHaveLength(1);

  fireEvent.click(within(group).getByRole("button", { name: "Rifiuta i duplicati (2)" }));
  // the confirmation is a dialog now (#221), outside the group
  fireEvent.click(screen.getByRole("button", { name: "Conferma: rifiuta 2 bozze" }));
  await waitFor(() => expect(sent(api, "POST", "/api/drafts")).toHaveLength(2));
  expect(sent(api, "POST", "/api/drafts").map((c) => c[0].pathname)).toEqual([
    "/api/drafts/5/reject",
    "/api/drafts/6/reject",
  ]);
});

const FAILED = [
  {
    id: 7,
    kind: "photo",
    text: null,
    sent_at: "2026-03-14T19:30:00Z",
    failed_at: "2026-03-14T19:31:30Z",
    error: "ValueError: cannot render",
  },
  {
    id: 6,
    kind: "text",
    text: "BOOM 12",
    sent_at: "2026-03-14T18:00:00Z",
    failed_at: "2026-03-14T18:01:30Z",
    error: "ValueError: the model choked",
  },
];

it("lists the Telegram messages it gave up on, with Riprova and Ignora (#252)", async () => {
  const fetchMock = mockApi({
    "/api/drafts": [],
    "/api/inbound/failed": FAILED,
    "POST /api/inbound": new Reply(204),
  });
  renderPage(<InboxPage />, "/inbox");
  const section = await screen.findByRole("region", { name: "Messaggi non letti" });
  expect(within(section).getByText("📷 Foto")).toBeInTheDocument();
  expect(within(section).getByText("BOOM 12")).toBeInTheDocument();
  expect(within(section).getByText("14/03/2026, 20:30")).toBeInTheDocument(); // Rome time

  const [, retryText] = within(section).getAllByRole("button", { name: "Riprova" });
  fireEvent.click(retryText as HTMLElement);
  await waitFor(() => {
    const posts = fetchMock.mock.calls.filter(([, init]) => init?.method === "POST");
    expect(posts.map(([url]) => String(url))).toEqual(["/api/inbound/6/retry"]);
  });
  const [dismissPhoto] = within(section).getAllByRole("button", { name: "Ignora" });
  fireEvent.click(dismissPhoto as HTMLElement);
  await waitFor(() => {
    const posts = fetchMock.mock.calls.filter(([, init]) => init?.method === "POST");
    expect(posts.map(([url]) => String(url))).toContain("/api/inbound/7/dismiss");
  });
});

it("shows no unread-messages section when nothing failed", async () => {
  mockApi({ "/api/drafts": [] });
  renderPage(<InboxPage />, "/inbox");
  await screen.findByText("Nessuna bozza da controllare.");
  expect(screen.queryByRole("region", { name: "Messaggi non letti" })).not.toBeInTheDocument();
});

it("a draft the server refused in approve all is counted with the ones that stayed (#261)", async () => {
  mockApi({
    "/api/drafts": TWO.slice(0, 1).concat([draft(5, [line()])]),
    "POST /api/drafts": { approved: [1], failed: [{ draft_id: 5, key: "error.unknownCategory" }] },
  });
  renderPage(<InboxPage />, "/inbox");

  fireEvent.click(await screen.findByRole("button", { name: /Approva tutte/ }));
  const result = await screen.findByRole("status", { name: "Esito approvazione" });
  expect(result.textContent).toContain("1 approvata · 1 resta");
});

it("an approval that fails says why and Riprova sends it again (#261)", async () => {
  let fail = true;
  const api = mockApi({
    "/api/drafts": TWO,
    "POST /api/drafts": () =>
      fail
        ? new Response(JSON.stringify({ key: "error.restarting" }), { status: 503 })
        : new Response(JSON.stringify(draft(1, [line()], { status: "approved" }))),
  });
  renderPage(<InboxPage />, "/inbox");

  await waitFor(() => expect(cards()).toHaveLength(2));
  fireEvent.click(within(cards()[0] as HTMLElement).getByRole("button", { name: "Approva" }));
  const alert = await screen.findByRole("alert");
  expect(alert).toHaveTextContent("Decisione non salvata: Il backend si sta riavviando");

  fail = false;
  fireEvent.click(within(alert).getByRole("button", { name: "Riprova" }));
  await waitFor(() => expect(sent(api, "POST", "/api/drafts/1/approve")).toHaveLength(2));
  await waitFor(() => expect(screen.queryByText(/Decisione non salvata/)).not.toBeInTheDocument());
});
