import { render, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { useState } from "react";

import "@/i18n";
import { ConfirmDialog, Dialog, DialogContent, DialogTrigger } from "./dialog";
import { Popover, PopoverContent, PopoverTrigger } from "./popover";
import { Segmented } from "./segmented";
import { Tabs, TabsContent, TabsList, TabsTrigger } from "./tabs";
import { Tooltip } from "./tooltip";

it("a segmented toggle presses one option and reports the change", async () => {
  const onChange = vi.fn();
  render(
    <Segmented
      label="Periodo"
      value="month"
      onChange={onChange}
      options={[
        { value: "month", label: "Mese" },
        { value: "year", label: "Anno" },
      ]}
    />,
  );
  expect(screen.getByRole("group", { name: "Periodo" })).toBeInTheDocument();
  expect(screen.getByRole("button", { name: "Mese" })).toHaveAttribute("aria-pressed", "true");
  await userEvent.click(screen.getByRole("button", { name: "Anno" }));
  expect(onChange).toHaveBeenCalledWith("year");
});

it("tabs switch with a click and with the arrow keys", async () => {
  render(
    <Tabs defaultValue="a">
      <TabsList aria-label="Sezioni">
        <TabsTrigger value="a">Regole</TabsTrigger>
        <TabsTrigger value="b">Spese</TabsTrigger>
      </TabsList>
      <TabsContent value="a">Elenco regole</TabsContent>
      <TabsContent value="b">Elenco spese</TabsContent>
    </Tabs>,
  );
  expect(screen.getByRole("tabpanel")).toHaveTextContent("Elenco regole");
  await userEvent.click(screen.getByRole("tab", { name: "Spese" }));
  expect(screen.getByRole("tabpanel")).toHaveTextContent("Elenco spese");
  await userEvent.keyboard("{ArrowLeft}");
  expect(screen.getByRole("tab", { name: "Regole" })).toHaveAttribute("aria-selected", "true");
});

it("a dialog opens, closes on Escape and gives focus back to its trigger", async () => {
  render(
    <Dialog>
      <DialogTrigger asChild>
        <button>Aggiungi movimento</button>
      </DialogTrigger>
      <DialogContent title="Nuovo movimento">contenuto</DialogContent>
    </Dialog>,
  );
  const trigger = screen.getByRole("button", { name: "Aggiungi movimento" });
  await userEvent.click(trigger);
  expect(screen.getByRole("dialog", { name: "Nuovo movimento" })).toBeInTheDocument();
  await userEvent.keyboard("{Escape}");
  await waitFor(() => expect(screen.queryByRole("dialog")).not.toBeInTheDocument());
  expect(trigger).toHaveFocus();
});

it("a dialog has a close button with an Italian name", async () => {
  render(
    <Dialog defaultOpen>
      <DialogContent title="Dettagli">x</DialogContent>
    </Dialog>,
  );
  await userEvent.click(screen.getByRole("button", { name: "Chiudi" }));
  await waitFor(() => expect(screen.queryByRole("dialog")).not.toBeInTheDocument());
});

function Confirm({ busy = false, onConfirm = vi.fn() }: { busy?: boolean; onConfirm?: () => void }) {
  const [open, setOpen] = useState(true);
  return (
    <ConfirmDialog
      open={open}
      onOpenChange={setOpen}
      message="Eliminare questo movimento?"
      confirmLabel="Elimina"
      busy={busy}
      onConfirm={onConfirm}
    />
  );
}

it("a confirm dialog confirms, and cancelling closes it", async () => {
  const onConfirm = vi.fn();
  render(<Confirm onConfirm={onConfirm} />);
  expect(screen.getByRole("alertdialog", { name: "Eliminare questo movimento?" })).toBeInTheDocument();
  await userEvent.click(screen.getByRole("button", { name: "Elimina" }));
  expect(onConfirm).toHaveBeenCalledOnce();
  await userEvent.click(screen.getByRole("button", { name: "Annulla" }));
  await waitFor(() => expect(screen.queryByRole("alertdialog")).not.toBeInTheDocument());
});

it("a busy confirm dialog can't be confirmed twice", () => {
  render(<Confirm busy />);
  expect(screen.getByRole("button", { name: "Elimina" })).toBeDisabled();
});

it("a popover opens from its trigger and closes on Escape", async () => {
  render(
    <Popover>
      <PopoverTrigger asChild>
        <button>[1]</button>
      </PopoverTrigger>
      <PopoverContent aria-label="Passaggio">testo del corso</PopoverContent>
    </Popover>,
  );
  await userEvent.click(screen.getByRole("button", { name: "[1]" }));
  expect(screen.getByRole("dialog", { name: "Passaggio" })).toHaveTextContent("testo del corso");
  await userEvent.keyboard("{Escape}");
  await waitFor(() => expect(screen.queryByRole("dialog")).not.toBeInTheDocument());
});

it("a tooltip shows its text on keyboard focus", async () => {
  render(
    <Tooltip content="Verifica il saldo con l'estratto conto">
      <button>Verifica saldo</button>
    </Tooltip>,
  );
  await userEvent.tab();
  expect(await screen.findByRole("tooltip")).toHaveTextContent("Verifica il saldo con l'estratto conto");
});
