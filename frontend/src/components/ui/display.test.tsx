import { render, screen, within } from "@testing-library/react";

import "@/i18n";
import { Alert } from "./alert";
import { Badge, StatusPill } from "./badge";
import { Card, CardContent, CardHeader, CardTitle } from "./card";
import { EmptyState } from "./empty-state";
import { Skeleton } from "./skeleton";
import { Table, TBody, TCell, THead, THeadCell, TRow } from "./table";

it("titles a card with a heading", () => {
  render(
    <Card>
      <CardHeader>
        <CardTitle>Saldi</CardTitle>
      </CardHeader>
      <CardContent>764,16 €</CardContent>
    </Card>,
  );
  expect(screen.getByRole("heading", { name: "Saldi" })).toBeInTheDocument();
});

it("shows a status with its words and a dot, never colour alone", () => {
  render(<StatusPill tone="breach">Fuori regola</StatusPill>);
  const pill = screen.getByText("Fuori regola").closest("[data-tone]");
  expect(pill).toHaveAttribute("data-tone", "breach");
  expect(pill?.querySelector("[aria-hidden='true']")).not.toBeNull();
});

it("has a plain badge", () => {
  render(<Badge>escluso</Badge>);
  expect(screen.getByText("escluso")).toHaveAttribute("data-tone", "neutral");
});

it("announces a danger alert, and an informational one politely", () => {
  render(
    <>
      <Alert tone="danger">Il modello non risponde</Alert>
      <Alert tone="info">Nessuna bozza</Alert>
    </>,
  );
  expect(screen.getByRole("alert")).toHaveTextContent("Il modello non risponde");
  expect(screen.getByRole("status")).toHaveTextContent("Nessuna bozza");
});

it("says what is empty and offers the action", () => {
  render(<EmptyState title="Nessuna operazione ancora." action={<button>Aggiungi</button>} />);
  expect(screen.getByText("Nessuna operazione ancora.")).toBeInTheDocument();
  expect(screen.getByRole("button", { name: "Aggiungi" })).toBeInTheDocument();
});

it("tells screen readers that a skeleton is loading", () => {
  render(<Skeleton className="h-4 w-24" />);
  expect(screen.getByRole("status", { name: "Caricamento…" })).toBeInTheDocument();
});

it("lays out a table with right-aligned numbers", () => {
  render(
    <Table>
      <THead>
        <TRow>
          <THeadCell>Conto</THeadCell>
          <THeadCell numeric>Saldo</THeadCell>
        </TRow>
      </THead>
      <TBody>
        <TRow>
          <TCell>Contanti</TCell>
          <TCell numeric>225,50 €</TCell>
        </TRow>
      </TBody>
    </Table>,
  );
  const table = screen.getByRole("table");
  expect(within(table).getByRole("columnheader", { name: "Saldo" })).toHaveClass("text-right");
  expect(within(table).getByRole("cell", { name: "225,50 €" })).toHaveClass("text-right", "tabular-nums");
});
