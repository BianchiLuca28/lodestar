import { digestMarkdown } from "./digestMarkdown";

const DIGEST = [
  "📊 Riepilogo di dicembre 2026",
  "",
  "I cinque numeri",
  "1. Liquidità: € 2.541,71 ✅ in regola",
  "2. Versamenti di novembre: bonifico ❌ non fatto",
  "",
  "Regole da guardare",
  "- Tasso di risparmio ⚠️ attenzione",
  "",
  "💬 Prima riga della spiegazione.",
  "Seconda riga.",
  "",
  "Queste indicazioni applicano il tuo piano.",
].join("\n");

it("turns the digest's plain text into Markdown: heading, bold section titles, lists, kept line breaks (#245)", () => {
  expect(digestMarkdown(DIGEST)).toBe(
    [
      "### 📊 Riepilogo di dicembre 2026",
      "",
      "**I cinque numeri**",
      "",
      "1. Liquidità: € 2.541,71 ✅ in regola",
      "2. Versamenti di novembre: bonifico ❌ non fatto",
      "",
      "**Regole da guardare**",
      "",
      "- Tasso di risparmio ⚠️ attenzione",
      "",
      "💬 Prima riga della spiegazione.  ",
      "Seconda riga.",
      "",
      "Queste indicazioni applicano il tuo piano.",
    ].join("\n"),
  );
});

it("a block without a list stays a paragraph, and an empty text stays empty", () => {
  expect(digestMarkdown("Tutte le regole sono in regola ✅")).toBe("### Tutte le regole sono in regola ✅");
  expect(digestMarkdown("")).toBe("");
});
