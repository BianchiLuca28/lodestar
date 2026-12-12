import { render, screen, within } from "@testing-library/react";

import { Markdown } from "./Markdown";

it("renders lists, nested lists, bold and code as an answer's structure (#239)", () => {
  const { container } = render(
    <Markdown>
      {"La tab **Piano** mostra:\n\n- le regole\n- i tab:\n  - Traiettoria\n  - Spese pianificate\n\nVedi `?sezione=`."}
    </Markdown>,
  );
  expect(screen.getByText("Piano").tagName).toBe("STRONG");
  const lists = container.querySelectorAll("ul");
  expect(lists).toHaveLength(2); // the nested list stays nested
  expect(within(lists[1] as HTMLElement).getAllByRole("listitem").map((li) => li.textContent)).toEqual([
    "Traiettoria",
    "Spese pianificate",
  ]);
  expect(screen.getByText("?sezione=").tagName).toBe("CODE");
});

it("numbered lists, headings and tables render too", () => {
  render(<Markdown>{"## Passi\n\n1. Apri Piano\n2. Guarda le regole\n\n| A | B |\n|---|---|\n| 1 | 2 |"}</Markdown>);
  expect(screen.getByRole("heading", { name: "Passi" })).toBeInTheDocument();
  expect(screen.getByRole("list").tagName).toBe("OL");
  expect(screen.getByRole("table")).toHaveTextContent("AB12");
});

it("never renders raw HTML, and links are plain text", () => {
  const { container } = render(
    <Markdown>{'Ciao <img src=x onerror="alert(1)"> e [un sito](https://example.com).'}</Markdown>,
  );
  expect(container.querySelector("img")).toBeNull();
  expect(container.querySelector("a")).toBeNull();
  expect(container).toHaveTextContent("un sito");
});

it("citation markers keep their text and are styled as badges", () => {
  const { container } = render(<Markdown>{"Hai speso 12,50 € [1]. Il fondo copre sei mesi [2]."}</Markdown>);
  expect(container).toHaveTextContent("Hai speso 12,50 € [1]. Il fondo copre sei mesi [2].");
  const badges = container.querySelectorAll("[data-citation]");
  expect([...badges].map((b) => b.textContent)).toEqual(["[1]", "[2]"]);
});
