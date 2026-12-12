import { createColumnHelper, flexRender, getCoreRowModel, useReactTable } from "@tanstack/react-table";
import { useMemo } from "react";
import { ArrowDown, ArrowUp, Pencil, Trash2 } from "lucide-react";
import { useTranslation } from "react-i18next";
import { Link } from "react-router";

import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Table, TBody, TCell, THead, THeadCell, TRow } from "@/components/ui/table";

import { formatDate, formatSignedMoney } from "@/lib/format";
import { cn } from "@/lib/utils";

import type { SortKey, SortState, Transaction } from "./useTransactions";

const column = createColumnHelper<Transaction>();

/** Which API sort key each column uses; columns without one cannot be sorted. */
const SORT_KEYS: Partial<Record<string, SortKey>> = {
  date: "date",
  amount: "amount",
  accounts: "account",
  category: "category",
  note: "note",
  tag: "tag",
};

const ARIA_SORT = { asc: "ascending", desc: "descending" } as const;

function SortHeader({
  label,
  sortKey,
  sort,
  onSort,
}: {
  label: string;
  sortKey: SortKey;
  sort: SortState;
  onSort: (key: SortKey) => void;
}) {
  const { t } = useTranslation();
  const active = sort.key === sortKey;
  return (
    <button
      type="button"
      title={t("movimenti.sortBy", { column: label })}
      className="inline-flex items-center gap-1 font-medium hover:text-foreground"
      onClick={() => onSort(sortKey)}
    >
      {label}
      {sort.order === "asc" ? (
        <ArrowUp size={12} aria-hidden="true" className={cn(!active && "invisible")} />
      ) : (
        <ArrowDown size={12} aria-hidden="true" className={cn(!active && "invisible")} />
      )}
    </button>
  );
}

// Red is kept for problems (#220): an expense is the normal text colour, income green.
const AMOUNT_COLOUR = {
  expense: "text-foreground",
  income: "text-success",
  transfer: "text-muted-foreground",
} as const;

function accounts(t: Transaction): string {
  if (t.from_account && t.to_account) return `${t.from_account} → ${t.to_account}`;
  return t.from_account ?? t.to_account ?? "";
}

export function TransactionsTable({
  rows,
  sort,
  onSort,
  editingId,
  onEdit,
  onDelete,
}: {
  rows: Transaction[];
  sort: SortState;
  onSort: (key: SortKey) => void;
  editingId: number | null; // the row being edited in the dialog, highlighted
  onEdit: (tx: Transaction) => void;
  onDelete: (tx: Transaction) => void;
}) {
  const { t } = useTranslation();

  const columns = useMemo(
    () => [
      column.accessor("date", {
        header: t("movimenti.columns.date"),
        cell: (c) => formatDate(c.getValue()),
      }),
      column.accessor("amount", {
        header: t("movimenti.columns.amount"),
        cell: (c) => {
          const tx = c.row.original;
          return (
            <span className={cn("font-medium whitespace-nowrap tabular-nums", AMOUNT_COLOUR[tx.direction])}>
              {formatSignedMoney(tx.amount, tx.direction)}
            </span>
          );
        },
      }),
      column.display({
        id: "accounts",
        header: t("movimenti.columns.accounts"),
        cell: (c) => accounts(c.row.original),
      }),
      column.accessor("category", {
        header: t("movimenti.columns.category"),
        cell: (c) => (
          <div>
            <div>{c.getValue()}</div>
            {c.row.original.subcategory && (
              <div className="text-xs text-muted-foreground">{c.row.original.subcategory}</div>
            )}
          </div>
        ),
      }),
      column.accessor("note", { header: t("movimenti.columns.note") }),
      column.accessor("tag", {
        header: t("movimenti.columns.tag"),
        cell: (c) => (
          <div className="flex flex-wrap gap-1">
            {c.getValue() && <Badge tone="info">{c.getValue()}</Badge>}
            {c.row.original.exclude_from_stats && (
              <Badge tone="neutral" title={t("movimenti.excludedHint")}>
                {t("movimenti.excluded")}
              </Badge>
            )}
          </div>
        ),
      }),
      column.display({
        id: "actions",
        header: () => <span className="sr-only">{t("movimenti.actions")}</span>,
        cell: (c) =>
          // A trade's lines change only through the trade, on Portafoglio (ADR 0023).
          c.row.original.trade_id != null ? (
            <div className="flex justify-end whitespace-nowrap text-xs">
              <Link
                to="/portafoglio"
                className="rounded-full bg-muted px-2 py-0.5 font-medium text-muted-foreground hover:text-foreground hover:underline"
                aria-label={t("movimenti.fromTradeOpen")}
                title={t("movimenti.fromTradeHint")}
              >
                {t("movimenti.fromTrade")}
              </Link>
            </div>
          ) : (
            <div className="flex justify-end gap-0.5 whitespace-nowrap">
              <Button
                variant="ghost"
                size="icon"
                aria-label={t("movimenti.edit")}
                title={t("movimenti.edit")}
                onClick={() => onEdit(c.row.original)}
              >
                <Pencil size={15} aria-hidden="true" />
              </Button>
              <Button
                variant="ghost"
                size="icon"
                aria-label={t("movimenti.delete")}
                title={t("movimenti.delete")}
                className="hover:text-danger"
                onClick={() => onDelete(c.row.original)}
              >
                <Trash2 size={15} aria-hidden="true" />
              </Button>
            </div>
          ),
      }),
    ],
    [t, onEdit, onDelete],
  );

  // TanStack Table v8 returns unmemoizable functions; the React Compiler skips this component.
  // eslint-disable-next-line react-hooks/incompatible-library
  const table = useReactTable({ data: rows, columns, getCoreRowModel: getCoreRowModel() });

  return (
    <Table>
      <THead>
        {table.getHeaderGroups().map((group) => (
          <TRow key={group.id}>
            {group.headers.map((header) => {
              const sortKey = SORT_KEYS[header.column.id];
              const label = flexRender(header.column.columnDef.header, header.getContext());
              return (
                <THeadCell
                  key={header.id}
                  numeric={header.column.id === "amount"}
                  aria-sort={
                    sortKey ? (sort.key === sortKey ? ARIA_SORT[sort.order] : "none") : undefined
                  }
                >
                  {sortKey && typeof header.column.columnDef.header === "string" ? (
                    <SortHeader
                      label={header.column.columnDef.header}
                      sortKey={sortKey}
                      sort={sort}
                      onSort={onSort}
                    />
                  ) : (
                    label
                  )}
                </THeadCell>
              );
            })}
          </TRow>
        ))}
      </THead>
      <TBody>
        {table.getRowModel().rows.map((row) => (
          <TRow key={row.id} className={cn(row.original.id === editingId && "bg-accent")}>
            {row.getVisibleCells().map((cell) => (
              <TCell key={cell.id} numeric={cell.column.id === "amount"}>
                {flexRender(cell.column.columnDef.cell, cell.getContext())}
              </TCell>
            ))}
          </TRow>
        ))}
      </TBody>
    </Table>
  );
}
