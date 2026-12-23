import { fireEvent, render, screen, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";

import { App } from "./App";

const PAGES = [
  { path: "/", title: "Panoramica" },
  { path: "/inbox", title: "Inbox" },
  { path: "/movimenti", title: "Movimenti" },
  { path: "/portafoglio", title: "Portafoglio" },
  { path: "/piano", title: "Piano" },
  { path: "/chat", title: "Chat" },
];

beforeEach(() => {
  vi.stubGlobal(
    "fetch",
    vi.fn().mockResolvedValue(new Response(
        JSON.stringify({
          status: "ok",
          version: "0.0.1",
          llm: { reachable: true, base_url: "http://127.0.0.1:11434" },
        }),
      )),
  );
});

afterEach(() => vi.unstubAllGlobals());

it("shows the six pages in the nav, in Italian", () => {
  render(<App initialPath="/" />);

  const nav = screen.getByRole("navigation");
  const labels = within(nav)
    .getAllByRole("link")
    .map((link) => link.textContent);
  expect(labels).toEqual(PAGES.map((page) => page.title));
});

it.each(PAGES)("renders the $title page at $path", ({ path, title }) => {
  render(<App initialPath={path} />);

  expect(screen.getByRole("heading", { level: 1, name: title })).toBeInTheDocument();
});

describe("the shell (#217)", () => {
  // Drafts and health answer; every other API fails, so the pages show their error state.
  function respond(drafts: unknown[]) {
    vi.stubGlobal(
      "fetch",
      vi.fn((url: string) => {
        if (url.startsWith("/api/drafts")) return Promise.resolve(new Response(JSON.stringify(drafts)));
        if (url === "/api/health")
          return Promise.resolve(
            new Response(JSON.stringify({ status: "ok", version: "0.0.1", llm: { reachable: true } })),
          );
        return Promise.resolve(new Response("{}", { status: 500 }));
      }),
    );
  }

  it("shows the logo and the app's name", () => {
    render(<App initialPath="/" />);
    expect(screen.getByText("Lodestar")).toBeInTheDocument();
  });

  it("names each page link in Italian, with its icon hidden from screen readers", () => {
    render(<App initialPath="/" />);
    const nav = screen.getByRole("navigation", { name: "Menu principale" });
    for (const { title } of PAGES) {
      const link = within(nav).getByRole("link", { name: title });
      expect(link.querySelector("svg")).toHaveAttribute("aria-hidden", "true");
    }
  });

  it("marks the current page", () => {
    render(<App initialPath="/movimenti" />);
    expect(screen.getByRole("link", { name: "Movimenti" })).toHaveAttribute("aria-current", "page");
  });

  it("counts the pending drafts on Inbox", async () => {
    respond([{ id: 1 }, { id: 2 }]);
    render(<App initialPath="/" />);
    expect(await screen.findByTitle("2 bozze in attesa")).toHaveTextContent("2");
  });

  it("on a narrow window, the menu button opens the pages and choosing one closes them", async () => {
    respond([]);
    const user = userEvent.setup();
    render(<App initialPath="/" />);
    const button = screen.getByRole("button", { name: "Apri il menu" });
    expect(button).toHaveAttribute("aria-expanded", "false");
    const menu = document.getElementById(button.getAttribute("aria-controls") ?? "");
    expect(menu).toHaveAttribute("data-open", "false");

    await user.click(button);
    expect(screen.getByRole("button", { name: "Chiudi il menu" })).toHaveAttribute("aria-expanded", "true");
    expect(menu).toHaveAttribute("data-open", "true");

    await user.click(screen.getByRole("link", { name: "Piano" }));
    expect(screen.getByRole("heading", { level: 1, name: "Piano" })).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "Apri il menu" })).toHaveAttribute("aria-expanded", "false");
    expect(menu).toHaveAttribute("data-open", "false");
  });

  describe("hiding the sidebar (#226)", () => {
    afterEach(() => localStorage.clear());

    it("hides it completely, a floating button brings it back, and the choice is kept", async () => {
      respond([]);
      const user = userEvent.setup();
      const { unmount } = render(<App initialPath="/" />);
      await user.click(screen.getByRole("button", { name: "Nascondi menu" }));
      expect(screen.queryByRole("navigation", { name: "Menu principale" })).not.toBeInTheDocument();
      expect(screen.getByRole("heading", { level: 1, name: "Panoramica" })).toBeInTheDocument();
      unmount();

      render(<App initialPath="/" />); // a reload: still hidden
      const show = screen.getByRole("button", { name: "Mostra menu" });
      await user.click(show);
      expect(screen.getByRole("navigation", { name: "Menu principale" })).toBeInTheDocument();
      expect(screen.queryByRole("button", { name: "Mostra menu" })).not.toBeInTheDocument();
    });

    it("on Chat, the conversations sit in the sidebar under Chat while it is shown, else beside the chat", async () => {
      respond([]);
      const user = userEvent.setup();
      render(<App initialPath="/chat" />);
      const sidebar = screen.getByRole("complementary", { name: "" });
      expect(await within(sidebar).findByRole("navigation", { name: "Conversazioni" })).toBeInTheDocument();
      expect(within(screen.getByRole("main")).queryByRole("navigation", { name: "Conversazioni" })).toBeNull();

      await user.click(screen.getByRole("button", { name: "Nascondi menu" }));
      expect(
        await within(screen.getByRole("main")).findByRole("navigation", { name: "Conversazioni" }),
      ).toBeInTheDocument();
    });
  });

  describe("resizing the sidebar (#237)", () => {
    afterEach(() => localStorage.clear());

    it("its edge moves with the arrow keys within bounds, is kept, and a double click resets it", async () => {
      respond([]);
      const user = userEvent.setup();
      const { unmount } = render(<App initialPath="/" />);
      const edge = screen.getByRole("separator", { name: "Ridimensiona il menu" });
      expect(edge).toHaveAttribute("aria-valuenow", "272"); // a little wider than before
      edge.focus();
      await user.keyboard("{ArrowRight}{ArrowRight}");
      expect(edge).toHaveAttribute("aria-valuenow", "304");
      await user.keyboard("{End}");
      expect(edge).toHaveAttribute("aria-valuenow", "420");
      unmount();

      render(<App initialPath="/" />); // a reload keeps it
      const again = screen.getByRole("separator", { name: "Ridimensiona il menu" });
      expect(again).toHaveAttribute("aria-valuenow", "420");
      await user.dblClick(again);
      expect(again).toHaveAttribute("aria-valuenow", "272");
      again.focus();
      await user.keyboard("{Home}{ArrowLeft}");
      expect(again).toHaveAttribute("aria-valuenow", "208");
    });

    it("dragging the edge sets the width", () => {
      respond([]);
      render(<App initialPath="/" />);
      const edge = screen.getByRole("separator", { name: "Ridimensiona il menu" });
      fireEvent.pointerDown(edge, { clientX: 272 });
      fireEvent.pointerMove(window, { clientX: 330 });
      fireEvent.pointerUp(window);
      expect(edge).toHaveAttribute("aria-valuenow", "330");
    });
  });
});

it("in error mode shows what is wrong instead of the pages (#259)", async () => {
  vi.stubGlobal(
    "fetch",
    vi.fn((input: RequestInfo | URL) =>
      Promise.resolve(
        String(input) === "/api/health"
          ? new Response(
              JSON.stringify({
                status: "error",
                version: "0.0.1",
                problems: [
                  {
                    file: "rules.yaml",
                    field: "rules[0].limit",
                    message: "Input should be greater than 0",
                  },
                ],
              }),
            )
          : new Response(JSON.stringify({ key: "error.startupFailed" }), { status: 503 }),
      ),
    ),
  );
  render(<App initialPath="/movimenti" />);

  expect(
    await screen.findByRole("heading", { level: 1, name: "Lodestar non è partito" }),
  ).toBeInTheDocument();
  const list = screen.getByRole("list", { name: "Problemi" });
  expect(list).toHaveTextContent("rules.yaml");
  expect(list).toHaveTextContent("rules[0].limit");
  expect(list).toHaveTextContent("Input should be greater than 0");
  expect(screen.getByText(/riavvia Lodestar/)).toBeInTheDocument();
  expect(screen.queryByRole("heading", { level: 1, name: "Movimenti" })).not.toBeInTheDocument();
  expect(screen.getByText("Errore all'avvio")).toBeInTheDocument();
});

it("says the backend is restarting and refetches everything when it is back (#261)", async () => {
  vi.useFakeTimers({ shouldAdvanceTime: true });
  let down = true;
  const asked: string[] = [];
  vi.stubGlobal(
    "fetch",
    vi.fn((input: RequestInfo | URL) => {
      const url = String(input);
      asked.push(url);
      if (down) return Promise.reject(new TypeError("Failed to fetch"));
      return Promise.resolve(
        new Response(
          JSON.stringify(
            url === "/api/health"
              ? { status: "ok", version: "0.0.1", llm: { reachable: true, base_url: "x" } }
              : {},
          ),
        ),
      );
    }),
  );
  render(<App initialPath="/" />);

  expect(await screen.findByText(/Il backend si sta riavviando/)).toBeInTheDocument();
  const before = asked.filter((u) => u !== "/api/health").length;

  down = false;
  await vi.advanceTimersByTimeAsync(3_100); // the quick poll while it's down
  await vi.waitFor(() => {
    expect(screen.queryByText(/Il backend si sta riavviando/)).not.toBeInTheDocument();
  });
  await vi.waitFor(() => {
    expect(asked.filter((u) => u !== "/api/health").length).toBeGreaterThan(before);
  });
  vi.useRealTimers();
});

