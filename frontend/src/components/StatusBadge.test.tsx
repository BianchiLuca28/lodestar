import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { render, screen } from "@testing-library/react";

import "@/i18n";

import { StatusBadge } from "./StatusBadge";

function renderBadge() {
  const client = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  render(
    <QueryClientProvider client={client}>
      <StatusBadge />
    </QueryClientProvider>,
  );
}

function stubHealth(llmReachable: boolean) {
  const body = {
    status: "ok",
    version: "0.0.1",
    llm: { reachable: llmReachable, base_url: "http://127.0.0.1:11434" },
  };
  vi.stubGlobal("fetch", vi.fn().mockResolvedValue(new Response(JSON.stringify(body))));
}

afterEach(() => vi.unstubAllGlobals());

it("shows backend and LLM online", async () => {
  stubHealth(true);

  renderBadge();

  expect(await screen.findByText("Backend attivo · v0.0.1")).toBeInTheDocument();
  expect(screen.getByText("LLM attivo")).toBeInTheDocument();
});

it("shows the LLM as unreachable while the backend is up", async () => {
  stubHealth(false);

  renderBadge();

  expect(await screen.findByText("Backend attivo · v0.0.1")).toBeInTheDocument();
  expect(screen.getByText("LLM non raggiungibile")).toBeInTheDocument();
});

it("names the model server that is down and the models on it (#273)", async () => {
  const body = {
    status: "ok",
    version: "0.0.1",
    llm: {
      reachable: false,
      base_url: "http://127.0.0.1:11434",
      endpoints: [
        { base_url: "http://127.0.0.1:8081", reachable: false, models: ["parse", "chat"] },
        { base_url: "http://127.0.0.1:11434", reachable: true, models: ["vision", "embed"] },
      ],
    },
  };
  vi.stubGlobal("fetch", vi.fn().mockResolvedValue(new Response(JSON.stringify(body))));

  renderBadge();

  expect(
    await screen.findByText("LLM non raggiungibile: http://127.0.0.1:8081 (parse, chat)"),
  ).toBeInTheDocument();
  expect(screen.queryByText(/11434/)).not.toBeInTheDocument();
});

it("shows the backend as offline when /api/health fails", async () => {
  vi.stubGlobal("fetch", vi.fn().mockRejectedValue(new TypeError("Failed to fetch")));

  renderBadge();

  expect(await screen.findByText("Backend non raggiungibile")).toBeInTheDocument();
  expect(screen.queryByText(/LLM/)).not.toBeInTheDocument();
});

function stubTelegram(telegram: Record<string, unknown>) {
  const body = {
    status: "ok",
    version: "0.0.1",
    llm: { reachable: true, base_url: "http://127.0.0.1:11434" },
    telegram,
  };
  vi.stubGlobal("fetch", vi.fn().mockResolvedValue(new Response(JSON.stringify(body))));
}

it("shows nothing about Telegram while it is off", async () => {
  stubTelegram({ enabled: false, source: "polling" });
  renderBadge();
  expect(await screen.findByText("LLM attivo")).toBeInTheDocument();
  expect(screen.queryByText(/Telegram|Relay/)).not.toBeInTheDocument();
});

it("shows Telegram read directly when polling", async () => {
  stubTelegram({ enabled: true, source: "polling" });
  renderBadge();
  expect(await screen.findByText("Telegram attivo")).toBeInTheDocument();
});

it("shows the relay connected, or unreachable with its error", async () => {
  stubTelegram({ enabled: true, source: "relay", relay_reachable: true, relay_error: null });
  renderBadge();
  expect(await screen.findByText("Relay collegato")).toBeInTheDocument();
});

it("shows the relay's error when it can't be read", async () => {
  stubTelegram({
    enabled: true,
    source: "relay",
    relay_reachable: false,
    relay_error: "ConnectError: relay unreachable",
  });
  renderBadge();
  const pill = await screen.findByText("Relay non raggiungibile");
  expect(pill).toHaveAttribute("title", "ConnectError: relay unreachable");
});

it("shows a pill for each failing job and for paused backups (#261)", async () => {
  const body = {
    status: "ok",
    version: "0.0.1",
    llm: { reachable: true, base_url: "x" },
    backup: { enabled: true, last_backup: null, folder: "E:/Lodestar", error: "E: is missing" },
    jobs: [
      {
        name: "telegram_api",
        last_run: null,
        last_ok: null,
        last_error: "ConnectError",
        last_error_at: "2026-12-23T10:00:00Z",
        failing_since: "2026-12-23T10:00:00Z",
      },
      {
        name: "prices",
        last_run: null,
        last_ok: "2026-12-23T10:00:00Z",
        last_error: null,
        last_error_at: null,
        failing_since: null,
      },
    ],
  };
  vi.stubGlobal("fetch", vi.fn().mockResolvedValue(new Response(JSON.stringify(body))));

  renderBadge();

  const pill = await screen.findByText("⚠ Telegram: errore");
  expect(pill.closest("[title]")).toHaveAttribute("title", "ConnectError");
  expect(screen.queryByText(/Prezzi: errore/)).not.toBeInTheDocument();
  const paused = screen.getByText("⚠ Backup in pausa: unità non trovata");
  expect(paused.closest("[title]")).toHaveAttribute("title", "E: is missing");
});
