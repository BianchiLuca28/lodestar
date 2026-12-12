import { screen } from "@testing-library/react";

import { mockApi, renderPage } from "@/test-utils";

import { PianoPage } from "./PianoPage";

const TEXT = "📊 Riepilogo di febbraio 2027\n\nI cinque numeri\n3. Patrimonio netto: € 15.234,50";

test("Piano shows the latest monthly digest as it was sent", async () => {
  mockApi({
    "/api/plan/digest": {
      month: "2027-02",
      text: TEXT,
      built_at: "2027-02-01T08:00:00Z",
      sent_at: "2027-02-01T08:01:00Z",
    },
  });
  renderPage(<PianoPage />, "/piano?sezione=riepilogo");

  await screen.findByText("Inviato su Telegram il 01/02/2027");
  const card = screen.getByRole("region", { name: "Ultimo riepilogo mensile" });
  expect(card).toHaveTextContent("3. Patrimonio netto: € 15.234,50");
});

test("a digest not sent says so", async () => {
  mockApi({
    "/api/plan/digest": {
      month: "2027-02",
      text: TEXT,
      built_at: "2027-02-01T08:00:00Z",
      sent_at: null,
    },
  });
  renderPage(<PianoPage />, "/piano?sezione=riepilogo");
  expect(await screen.findByText(/Non inviato su Telegram/)).toBeInTheDocument();
});

test("before the first digest Piano says when it comes", async () => {
  mockApi({ "/api/plan/digest": null });
  renderPage(<PianoPage />, "/piano?sezione=riepilogo");
  expect(await screen.findByText(/Il primo riepilogo arriva il 1° del mese/)).toBeInTheDocument();
});
