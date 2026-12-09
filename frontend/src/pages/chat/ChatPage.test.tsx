import { screen } from "@testing-library/react";

import { mockApi, renderPage } from "@/test-utils";

import { ChatPage } from "./ChatPage";

const FILE = {
  pages: null,
  unread_pages: 0,
  chunks: 0,
  error: null,
  indexed_at: null,
  pending: false,
};

test("an empty knowledge folder says where to put the course material", async () => {
  mockApi({ "/api/knowledge": { folder_found: true, ocr_available: true, files: [] } });
  renderPage(<ChatPage />, "/chat");

  expect(await screen.findByText(/Nessun file nella cartella knowledge\//)).toBeInTheDocument();
  expect(screen.getByRole("heading", { level: 1, name: "Chat" })).toBeInTheDocument();
});

test("each file shows its pages and passages, what waits and what has no text", async () => {
  mockApi({
    "/api/knowledge": {
      folder_found: true,
      ocr_available: false,
      files: [
        {
          ...FILE,
          path: "corso/lezione1.pdf",
          pages: 12,
          unread_pages: 2,
          chunks: 30,
          indexed_at: "2026-12-09T10:00:00Z",
        },
        { ...FILE, path: "note.md", chunks: 1, indexed_at: "2026-12-09T10:00:00Z" },
        { ...FILE, path: "nuovo.pdf", pending: true },
        { ...FILE, path: "scansione.pdf", error: "no_text", indexed_at: "2026-12-09T10:00:00Z" },
        { ...FILE, path: "rotto.pdf", error: "unreadable", indexed_at: "2026-12-09T10:00:00Z" },
      ],
    },
  });
  renderPage(<ChatPage />, "/chat");

  const list = await screen.findByRole("list", { name: "Materiale del corso" });
  const items = Array.from(list.querySelectorAll("li"));
  expect(items.map((li) => li.querySelector("span")?.textContent)).toEqual([
    "corso/lezione1.pdf",
    "note.md",
    "nuovo.pdf",
    "scansione.pdf",
    "rotto.pdf",
  ]);
  expect(items[0]).toHaveTextContent("12 pagine · 30 passaggi · indicizzato il 09/12/2026");
  expect(items[0]).toHaveTextContent("2 pagine scansionate non lette: serve un modello OCR");
  expect(items[1]).toHaveTextContent("1 passaggio · indicizzato il 09/12/2026");
  expect(items[2]).toHaveTextContent("In attesa: verrà letto entro un'ora");
  expect(items[3]).toHaveTextContent("Nessun testo: serve un modello OCR");
  expect(items[4]).toHaveTextContent("File illeggibile");
});

test("a knowledge list that does not load says so", async () => {
  mockApi({ "/api/knowledge": new Error("boom") });
  renderPage(<ChatPage />, "/chat");
  expect(await screen.findByText("Impossibile caricare il materiale del corso.")).toBeInTheDocument();
});
