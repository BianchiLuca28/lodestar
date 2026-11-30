import { createColumnHelper, flexRender, getCoreRowModel, useReactTable } from "@tanstack/react-table";
import { type ReactNode, useMemo } from "react";
import { useTranslation } from "react-i18next";
import { Link } from "react-router";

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
      className="inline-flex items-center gap-1 font-medium hover:text-gray-900"
      onClick={() => onSort(sortKey)}
    >
      {label}
      <span aria-hidden="true" className={cn("text-[10px]", !active && "invisible")}>
        {sort.order === "asc" ? "▲" : "▼"}
      </span>
    </button>
  );
}

const AMOUNT_COLOUR = {
  expense: "text-red-700",
  income: "text-green-700",
  transfer: "text-gray-500",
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
  renderEditor,
  onEdit,
  onDelete,
}: {
  rows: Transaction[];
  sort: SortState;
  onSort: (key: SortKey) => void;
  editingId: number | null;
  renderEditor: (tx: Transaction) => ReactNode;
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
            <span className={cn("whitespace-nowrap tabular-nums", AMOUNT_COLOUR[tx.direction])}>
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
              <div className="text-xs text-gray-500">{c.row.original.subcategory}</div>
            )}
          </div>
        ),
      }),
      column.accessor("note", { header: t("movimenti.columns.note") }),
      column.accessor("tag", {
        header: t("movimenti.columns.tag"),
        cell: (c) => (
          <div className="flex flex-wrap gap-1">
            {c.getValue() && (
              <span className="rounded bg-blue-50 px-2 text-xs text-blue-800">{c.getValue()}</span>
            )}
            {c.row.original.exclude_from_stats && (
              <span
                title={t("movimenti.excludedHint")}
                className="rounded bg-gray-100 px-2 text-xs text-gray-600"
              >
                {t("movimenti.excluded")}
              </span>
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
                className="rounded bg-gray-100 px-1 text-gray-700 hover:underline"
                aria-label={t("movimenti.fromTradeOpen")}
                title={t("movimenti.fromTradeHint")}
              >
                {t("movimenti.fromTrade")}
              </Link>
            </div>
          ) : (
            <div className="flex justify-end gap-2 whitespace-nowrap text-xs">
              <button
                type="button"
                className="text-blue-700"
                onClick={() => onEdit(c.row.original)}
              >
                {t("movimenti.edit")}
              </button>
              <button
                type="button"
                className="text-red-700"
                onClick={() => onDelete(c.row.original)}
              >
                {t("movimenti.delete")}
              </button>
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
    <table className="w-full border-collapse text-sm">
      <thead>
        {table.getHeaderGroups().map((group) => (
          <tr key={group.id} className="border-b text-left text-xs text-gray-500">
            {group.headers.map((header) => {
              const sortKey = SORT_KEYS[header.column.id];
              const label = flexRender(header.column.columnDef.header, header.getContext());
              return (
                <th
                  key={header.id}
                  className="px-2 py-2 font-medium"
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
                </th>
              );
            })}
          </tr>
        ))}
      </thead>
      <tbody>
        {table.getRowModel().rows.map((row) =>
          row.original.id === editingId ? (
            <tr key={row.id}>
              <td colSpan={row.getVisibleCells().length} className="py-2">
                {renderEditor(row.original)}
              </td>
            </tr>
          ) : (
          <tr key={row.id} className="border-b border-gray-100 align-top">
            {row.getVisibleCells().map((cell) => (
              <td key={cell.id} className="px-2 py-2">
                {flexRender(cell.column.columnDef.cell, cell.getContext())}
              </td>
            ))}
          </tr>
          ),
        )}
      </tbody>
    </table>
  );
}
