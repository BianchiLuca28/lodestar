import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";

import { Checkbox, Input, Label, Select, Textarea } from "./form";

it("links a label to its input and takes typing", async () => {
  render(
    <>
      <Label htmlFor="nota">Nota</Label>
      <Input id="nota" />
    </>,
  );
  await userEvent.type(screen.getByLabelText("Nota"), "Coop");
  expect(screen.getByLabelText("Nota")).toHaveValue("Coop");
});

it("marks an invalid input for screen readers", () => {
  render(<Input aria-label="Importo" aria-invalid />);
  expect(screen.getByLabelText("Importo")).toHaveAttribute("aria-invalid", "true");
});

it("has a textarea", async () => {
  render(<Textarea aria-label="Messaggio" />);
  await userEvent.type(screen.getByLabelText("Messaggio"), "ciao");
  expect(screen.getByLabelText("Messaggio")).toHaveValue("ciao");
});

it("keeps a native select, so options are chosen the usual way", async () => {
  const onChange = vi.fn();
  render(
    <Select aria-label="Conto" defaultValue="a" onChange={(e) => onChange(e.target.value)}>
      <option value="a">Banca Aurora</option>
      <option value="b">Contanti</option>
    </Select>,
  );
  await userEvent.selectOptions(screen.getByRole("combobox", { name: "Conto" }), "b");
  expect(onChange).toHaveBeenCalledWith("b");
});

it("keeps a native checkbox", async () => {
  render(<Checkbox aria-label="Mostra P4" />);
  await userEvent.click(screen.getByRole("checkbox", { name: "Mostra P4" }));
  expect(screen.getByRole("checkbox")).toBeChecked();
});
