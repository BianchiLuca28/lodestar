import { fireEvent, screen, waitFor, within } from "@testing-library/react";

import { mockApi, renderPage, Reply } from "@/test-utils";

import { PianoPage } from "./PianoPage";

const PROPOSAL = {
  id: 3,
  created_at: "2026-12-11T10:00:00Z",
  proposal: {},
  spending: "1500.00",
  spending_from_ledger: false,
  problems: [],
  files: [
    {
      name: "rules.yaml",
      changed: true,
      diff: "--- rules.yaml (attuale)\n+++ rules.yaml (proposta)\n@@ -1,3 +1,3 @@\n-    limit: 550\n+    limit: 600",
    },
    { name: "settings.yaml", changed: false, diff: "" },
  ],
};

test("a pending proposal shows each changed file as a diff, and nothing is written before Applica", async () => {
  const api = mockApi({ "/api/plan/proposal": PROPOSAL });
  renderPage(<PianoPage />, "/piano");

  const card = await screen.findByRole("region", { name: "Proposta di piano" });
  expect(card).toHaveTextContent(
    "Nulla viene scritto finché non premi «Applica»",
  );
  expect(card).toHaveTextContent("1.500,00 € al mese");
  const files = within(card).getByRole("list", { name: "File della proposta" });
  expect(files).toHaveTextContent("settings.yaml · invariato");
  fireEvent.click(within(files).getByText("rules.yaml"));
  expect(
    within(files).getByText("+    limit: 600", { normalizer: (s) => s }),
  ).toBeInTheDocument();
  expect(api.mock.calls.some(([, init]) => init?.method === "POST")).toBe(
    false,
  );
});

test("Applica writes the files and says which, with the planned expenses added", async () => {
  const api = mockApi({
    "/api/plan/proposal": PROPOSAL,
    "POST /api/plan/proposal/apply": {
      written: ["rules.yaml"],
      planned_added: ["New laptop"],
    },
  });
  renderPage(<PianoPage />, "/piano");

  fireEvent.click(await screen.findByRole("button", { name: "Applica" }));
  expect(await screen.findByRole("status")).toHaveTextContent(
    "Piano applicato. File aggiornati: rules.yaml",
  );
  expect(screen.getByRole("status")).toHaveTextContent(
    "Spese pianificate aggiunte: New laptop.",
  );
  expect(
    api.mock.calls.some(
      ([url, init]) =>
        String(url).endsWith("/api/plan/proposal/apply") &&
        init?.method === "POST",
    ),
  ).toBe(true);
});

test("a proposal with problems lists them and can't be applied, only discarded", async () => {
  const discarded = vi.fn(() => null);
  mockApi({
    "/api/plan/proposal": {
      ...PROPOSAL,
      problems: ["flows.broker_account: unknown account 'Fineco'"],
    },
    "POST /api/plan/proposal/discard": discarded,
  });
  renderPage(<PianoPage />, "/piano");

  const card = await screen.findByRole("region", { name: "Proposta di piano" });
  expect(within(card).getByRole("alert")).toHaveTextContent(
    "unknown account 'Fineco'",
  );
  expect(within(card).getByRole("button", { name: "Applica" })).toBeDisabled();
  fireEvent.click(within(card).getByRole("button", { name: "Scarta" }));
  await waitFor(() => expect(discarded).toHaveBeenCalled());
});

test("an apply the backend refuses shows why", async () => {
  mockApi({
    "/api/plan/proposal": PROPOSAL,
    "POST /api/plan/proposal/apply": new Reply(409, {
      key: "error.planProposalInvalid",
    }),
  });
  renderPage(<PianoPage />, "/piano");
  fireEvent.click(await screen.findByRole("button", { name: "Applica" }));
  expect(await screen.findByText(/non supera i controlli/)).toBeInTheDocument();
});

test("without a pending proposal Piano shows no card", async () => {
  const api = mockApi({});
  renderPage(<PianoPage />, "/piano");
  await waitFor(() =>
    expect(
      api.mock.calls.some(([url]) =>
        String(url).endsWith("/api/plan/proposal"),
      ),
    ).toBe(true),
  );
  expect(
    screen.queryByRole("region", { name: "Proposta di piano" }),
  ).not.toBeInTheDocument();
});
