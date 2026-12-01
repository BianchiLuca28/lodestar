import { fireEvent, render, screen, within } from "@testing-library/react";
import { readdirSync, readFileSync, statSync } from "node:fs";
import { join } from "node:path";
import { useState } from "react";

import "@/i18n";

import { DateField } from "./DateField";

/** A form-like owner: shows what the field hands back ("" empty, null unreadable). */
function Owner({ initial = "" }: { initial?: string }) {
  const [value, setValue] = useState<string | null>(initial);
  return (
    <>
      <label htmlFor="when">Data</label>
      <DateField id="when" value={value ?? ""} onChange={setValue} />
      <output>{value === null ? "unreadable" : value || "empty"}</output>
    </>
  );
}

const field = () => screen.getByLabelText("Data");
const result = () => screen.getByRole("status");

it("shows an ISO date as dd/mm/yyyy", () => {
  render(<Owner initial="2026-03-14" />);
  expect(field()).toHaveValue("14/03/2026");
});

it("hands back the ISO date of what is typed, and tidies it on leaving", () => {
  render(<Owner />);
  fireEvent.change(field(), { target: { value: "14/3/26" } });
  expect(result()).toHaveTextContent("2026-03-14");
  fireEvent.blur(field());
  expect(field()).toHaveValue("14/03/2026");
});

it("hands back null for an unreadable date and keeps the text as typed", () => {
  render(<Owner initial="2026-03-14" />);
  fireEvent.change(field(), { target: { value: "31/04/2026" } });
  expect(result()).toHaveTextContent("unreadable");
  fireEvent.blur(field());
  expect(field()).toHaveValue("31/04/2026");
});

it("an emptied field is empty, not unreadable", () => {
  render(<Owner initial="2026-03-14" />);
  fireEvent.change(field(), { target: { value: " " } });
  expect(result()).toHaveTextContent("empty");
});

it("picks a day from a calendar in Italian, weeks from Monday", () => {
  render(<Owner initial="2026-03-14" />);
  fireEvent.click(screen.getByRole("button", { name: "Scegli dal calendario" }));
  const calendar = screen.getByRole("dialog", { name: "Calendario" });
  expect(within(calendar).getByText(/marzo 2026/i)).toBeInTheDocument();
  const weekdays = within(calendar).getAllByRole("columnheader", { hidden: true });
  expect(weekdays[0]).toHaveAttribute("aria-label", expect.stringMatching(/lunedì/i));
  fireEvent.click(within(calendar).getByRole("button", { name: /20 marzo 2026/i }));
  expect(result()).toHaveTextContent("2026-03-20");
  expect(field()).toHaveValue("20/03/2026");
  expect(screen.queryByRole("dialog", { name: "Calendario" })).toBeNull();
});

it("Escape closes the calendar", () => {
  render(<Owner />);
  fireEvent.click(screen.getByRole("button", { name: "Scegli dal calendario" }));
  fireEvent.keyDown(screen.getByRole("dialog", { name: "Calendario" }), { key: "Escape" });
  expect(screen.queryByRole("dialog", { name: "Calendario" })).toBeNull();
});

it("no native date or month input is left in src", () => {
  const sources: string[] = [];
  const walk = (dir: string) => {
    for (const name of readdirSync(dir)) {
      const path = join(dir, name);
      if (statSync(path).isDirectory()) walk(path);
      else if (/\.tsx?$/.test(name) && !/\.test\.tsx?$/.test(name)) sources.push(path);
    }
  };
  walk(join(__dirname, ".."));
  const native = sources.filter((path) =>
    /type="(date|month)"/.test(readFileSync(path, "utf-8")),
  );
  expect(native).toEqual([]);
});
