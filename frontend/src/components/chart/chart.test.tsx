import { render, screen } from "@testing-library/react";

import { ChartLegend } from "./ChartLegend";
import { ChartTooltip } from "./ChartTooltip";

it("labels a month in Italian and shows each value as money, with its series' name", () => {
  render(
    <ChartTooltip
      active
      label="2026-10"
      names={{ cash: "Liquidità", positions: "Investimenti" }}
      payload={[
        { dataKey: "cash", value: 1226.85, color: "var(--chart-1)" },
        { dataKey: "positions", value: 6500, color: "var(--chart-2)" },
      ]}
    />,
  );
  expect(screen.getByText("ottobre 2026")).toBeInTheDocument();
  expect(screen.getByText("Liquidità")).toBeInTheDocument();
  expect(screen.getByText(/1\.226,85\s€/)).toBeInTheDocument();
  expect(screen.getByText(/6\.500,00\s€/)).toBeInTheDocument();
});

it("labels a day the Italian way", () => {
  render(<ChartTooltip active label="2026-10-27" payload={[{ dataKey: "v", value: 3, color: "x" }]} />);
  expect(screen.getByText("27/10/2026")).toBeInTheDocument();
});

it("takes its own value format (a rate)", () => {
  render(
    <ChartTooltip
      active
      label="2026-10"
      formatValue={(v) => `${String(v)}%`}
      payload={[{ dataKey: "rate", value: 38.9, color: "x" }]}
    />,
  );
  expect(screen.getByText("38.9%")).toBeInTheDocument();
});

it("shows nothing when the pointer is not on the chart", () => {
  const { container } = render(<ChartTooltip active={false} label="2026-10" payload={[]} />);
  expect(container).toBeEmptyDOMElement();
});

it("names each series in the legend, and has none for a single series", () => {
  const { rerender } = render(
    <ChartLegend
      items={[
        { key: "cash", label: "Liquidità", color: "var(--chart-1)" },
        { key: "positions", label: "Investimenti", color: "var(--chart-2)" },
      ]}
    />,
  );
  expect(screen.getAllByRole("listitem").map((li) => li.textContent)).toEqual(["Liquidità", "Investimenti"]);
  rerender(<ChartLegend items={[{ key: "cash", label: "Liquidità", color: "var(--chart-1)" }]} />);
  expect(screen.queryByRole("list")).not.toBeInTheDocument();
});
