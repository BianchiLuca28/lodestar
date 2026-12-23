import { fireEvent, screen, waitFor, within } from "@testing-library/react";

import { mockApi, renderPage, sent, Stream } from "@/test-utils";

import { PianoPage } from "./PianoPage";

const STATUS = {
  date: "2026-11-20",
  rules: [
    {
      kind: "p1_range",
      status: "ok",
      plan_section: ["5.2"],
      figures: { balance: "2800.00", min: "1500.00", max: "3500.00" },
      subject: "Banca Aurora",
      period: null,
      reason: null,
      notes: [],
      dates: {},
    },
  ],
};

async function askDefault() {
  renderPage(<PianoPage />, "/piano?sezione=domande");
  const section = await screen.findByRole("region", {
    name: "Chiedi al piano",
  });
  expect(
    within(section).getByLabelText("La tua domanda sul piano"),
  ).toHaveValue("Cosa devo fare questo mese?");
  fireEvent.click(within(section).getByRole("button", { name: "Chiedi" }));
  return section;
}

it("sends the question and shows the answer with the rules and sections it cites", async () => {
  const fetchMock = mockApi({
    "/api/rules/status": STATUS,
    "POST /api/plan/ask": new Stream([
      { type: "progress", tool: "get_rule_status" },
      { type: "progress", tool: "get_next_p3_order" },
      {
        type: "answer",
        text: "Il conto è nel range (§5.2).\n\nNon è una consulenza.",
        verified: true,
        rules: ["p1_range"],
        sections: ["5.2"],
        tools: ["get_rule_status", "get_next_p3_order"],
      },
    ]),
  });
  const section = await askDefault();

  const answer = await within(section).findByRole("article", {
    name: "Risposta del piano",
  });
  expect(answer).toHaveTextContent("Il conto è nel range (§5.2).");
  expect(answer).toHaveTextContent("Non è una consulenza.");
  expect(answer).toHaveTextContent("Regole: Liquidità su Banca Aurora");
  expect(answer).toHaveTextContent("Piano §5.2");
  expect(
    sent(fetchMock, "POST", "/api/plan/ask").map(([, body]) => body),
  ).toEqual([{ question: "Cosa devo fare questo mese?" }]);
});

it("says what it is reading while the agent works", async () => {
  let finish: () => void = () => undefined;
  mockApi({
    "/api/rules/status": STATUS,
    "POST /api/plan/ask": () => {
      const encoder = new TextEncoder();
      const body = new ReadableStream<Uint8Array>({
        start(controller) {
          controller.enqueue(
            encoder.encode(
              JSON.stringify({ type: "progress", tool: "get_rule_status" }) +
                "\n",
            ),
          );
          finish = () => {
            controller.enqueue(
              encoder.encode(
                JSON.stringify({
                  type: "answer",
                  text: "Fatto.",
                  verified: true,
                }) + "\n",
              ),
            );
            controller.close();
          };
        },
      });
      return new Response(body);
    },
  });
  const section = await askDefault();

  expect(
    await within(section).findByText("Sto leggendo lo stato delle regole…"),
  ).toBeInTheDocument();
  finish();
  expect(await within(section).findByText("Fatto.")).toBeInTheDocument();
  await waitFor(() =>
    expect(
      within(section).queryByText("Sto leggendo lo stato delle regole…"),
    ).toBeNull(),
  );
});

it("withholds an answer that failed the checks", async () => {
  mockApi({
    "/api/rules/status": STATUS,
    "POST /api/plan/ask": new Stream([
      {
        type: "answer",
        text: "",
        verified: false,
        problem: "ungrounded",
        rules: [],
        sections: [],
      },
    ]),
  });
  const section = await askDefault();
  expect(
    await within(section).findByText(
      /Non sono riuscito a dare una risposta con cifre verificate/,
    ),
  ).toBeInTheDocument();
});

it("says clearly when the model is down", async () => {
  mockApi({
    "/api/rules/status": STATUS,
    "POST /api/plan/ask": new Stream([
      { type: "error", key: "error.modelUnavailable" },
    ]),
  });
  const section = await askDefault();
  expect(await within(section).findByRole("alert")).toHaveTextContent(
    "Il modello non risponde: riprova più tardi.",
  );
});

it("Stop ends the request and says the answer was interrupted (#256)", async () => {
  let signal: AbortSignal | undefined;
  mockApi({
    "/api/rules/status": STATUS,
    "POST /api/plan/ask": (_url: URL, init?: RequestInit) => {
      signal = init?.signal ?? undefined;
      const encoder = new TextEncoder();
      return new Response(
        new ReadableStream({
          start(controller) {
            controller.enqueue(
              encoder.encode(JSON.stringify({ type: "progress", tool: "get_rule_status" }) + "\n"),
            );
          },
        }),
      );
    },
  });
  const section = await askDefault();
  const stop = await within(section).findByRole("button", { name: "Interrompi" });

  fireEvent.click(stop);

  expect(await within(section).findByText("Risposta interrotta")).toBeInTheDocument();
  expect(signal?.aborted).toBe(true);
  expect(within(section).getByRole("button", { name: "Chiedi" })).toBeInTheDocument();
});

it("a stream cut short says the connection was lost (#256)", async () => {
  mockApi({
    "/api/rules/status": STATUS,
    "POST /api/plan/ask": new Stream([{ type: "progress", tool: "get_rule_status" }]),
  });
  const section = await askDefault();

  expect(await within(section).findByRole("alert")).toHaveTextContent("Connessione persa");
});
