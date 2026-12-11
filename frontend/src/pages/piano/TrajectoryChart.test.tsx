import { screen, within } from "@testing-library/react";

import { mockApi, renderPage } from "@/test-utils";

import { PianoPage } from "./PianoPage";

const plain = (text: string | null) => (text ?? "").replace(/\s+/g, " ").trim();

const point = (
  date: string,
  value: string | null,
  projected: string | null,
  floor: string | null,
) => ({
  date,
  value,
  at_cost: false,
  projected,
  floor,
});

it("draws P3 against the plan's projection and the warning band, in Italian", async () => {
  mockApi({
    "/api/rules/status": { date: "2026-11-20", rules: [] },
    "/api/plan/trajectory": {
      bucket: "P3",
      warning_below: "2000.00",
      points: [
        point("2026-05-31", "400.00", null, null), // before the first point: no projection
        point("2026-06-30", "650.00", "1000.00", "-1000.00"),
        point("2026-11-20", "1900.00", "2250.00", "250.00"),
        point("2030-12-31", null, "20500.00", "18500.00"),
      ],
    },
  });
  renderPage(<PianoPage />, "/piano");

  const section = await screen.findByRole("region", {
    name: "P3 è in linea con la traiettoria del piano?",
  });
  const table = await within(section).findByRole("table");
  const rows = within(table)
    .getAllByRole("row")
    .map((r) =>
      Array.from(r.querySelectorAll("th, td"))
        .map((c) => plain(c.textContent))
        .join(" | "),
    );
  expect(rows[0]).toBe(
    "Data | Valore P3 | Traiettoria del piano | Soglia di avviso",
  );
  expect(rows[1]).toBe("31/05/2026 | 400,00 € | — | —");
  expect(rows[2]).toBe("30/06/2026 | 650,00 € | 1.000,00 € | -1.000,00 €");
  expect(rows[3]).toBe("20/11/2026 | 1.900,00 € | 2.250,00 € | 250,00 €");
  expect(rows[4]).toBe("31/12/2030 | — | 20.500,00 € | 18.500,00 €");
  expect(plain(section.textContent)).toContain(
    "Margine prima dell'avviso (2.000,00 €)",
  );
});

it("says so when rules.yaml has no trajectory", async () => {
  mockApi({
    "/api/rules/status": { date: "2026-11-20", rules: [] },
    "/api/plan/trajectory": { bucket: null, warning_below: null, points: [] },
  });
  renderPage(<PianoPage />, "/piano");
  expect(
    await screen.findByText("Nessuna regola di traiettoria in rules.yaml."),
  ).toBeInTheDocument();
});
