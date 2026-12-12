import { useCallback, useState } from "react";
import { useTranslation } from "react-i18next";
import { useSearchParams } from "react-router";
import { Plus } from "lucide-react";

import { Alert } from "@/components/ui/alert";
import { Button } from "@/components/ui/button";
import { Card } from "@/components/ui/card";
import { ConfirmDialog, Dialog, DialogContent } from "@/components/ui/dialog";
import { EmptyState } from "@/components/ui/empty-state";
import { Skeleton } from "@/components/ui/skeleton";
import { todayRome } from "@/lib/format";

import { Balances } from "./Balances";
import { ExportMenu } from "./ExportMenu";
import { type FilterKey, Filters, type FilterValues } from "./Filters";
import { TransactionForm } from "./TransactionForm";
import { TransactionsTable } from "./TransactionsTable";
import {
  ApiError,
  DEFAULT_SORT,
  PAGE_SIZE,
  type SortKey,
  type SortState,
  type Transaction,
  useConfig,
  useTransactionMutations,
  useTransactions,
} from "./useTransactions";

const FILTER_KEYS: FilterKey[] = ["date_from", "date_to", "account", "category", "tag", "q"];
const SORT_KEYS: SortKey[] = ["date", "amount", "account", "category", "note", "tag"];

/** The order chosen in the URL (?sort=amount&order=asc), or null for the default. */
function chosenSort(search: URLSearchParams): SortState | null {
  const key = SORT_KEYS.find((k) => k === search.get("sort"));
  if (!key) return null;
  return { key, order: search.get("order") === "desc" ? "desc" : "asc" };
}

export function MovimentiPage() {
  const { t } = useTranslation();
  const [search, setSearch] = useSearchParams();

  const filters: FilterValues = Object.fromEntries(
    FILTER_KEYS.flatMap((key) => {
      const value = search.get(key);
      return value ? [[key, value]] : [];
    }),
  );
  const offset = Math.max(0, Number(search.get("offset") ?? 0) || 0);
  const chosen = chosenSort(search);
  const sort = chosen ?? DEFAULT_SORT;

  const config = useConfig();
  const page = useTransactions({
    ...filters,
    limit: PAGE_SIZE,
    offset,
    sort: sort.key,
    order: sort.order,
  });
  const { create, update, remove } = useTransactionMutations();

  const [adding, setAdding] = useState(false);
  const [editingId, setEditingId] = useState<number | null>(null);
  const [deleting, setDeleting] = useState<Transaction | null>(null);

  const startEdit = useCallback((tx: Transaction) => {
    setAdding(false);
    setEditingId(tx.id);
  }, []);
  const askDelete = useCallback(
    (tx: Transaction) => {
      remove.reset();
      setDeleting(tx);
    },
    [remove],
  );
  const closeDelete = useCallback(() => setDeleting(null), []);
  const deleteError =
    remove.error instanceof ApiError ? t(remove.error.key) : remove.error ? t("error.domain") : null;

  const setFilter = useCallback(
    (key: FilterKey, value: string) =>
      setSearch((prev) => {
        const next = new URLSearchParams(prev);
        if (value) next.set(key, value);
        else next.delete(key);
        next.delete("offset"); // a new filter starts from the first page
        return next;
      }),
    [setSearch],
  );
  /** The active column reverses its order; another column starts ascending (#87). */
  const sortBy = useCallback(
    (key: SortKey) =>
      setSearch((prev) => {
        const current = chosenSort(prev) ?? DEFAULT_SORT;
        const next = new URLSearchParams(prev);
        next.set("sort", key);
        next.set("order", current.key === key && current.order === "asc" ? "desc" : "asc");
        next.delete("offset"); // a new order starts from the first page
        return next;
      }),
    [setSearch],
  );
  const setOffset = (value: number) =>
    setSearch((prev) => {
      const next = new URLSearchParams(prev);
      if (value > 0) next.set("offset", String(value));
      else next.delete("offset");
      return next;
    });

  const total = page.data?.total ?? 0;
  const items = page.data?.items ?? [];
  const editing = items.find((tx) => tx.id === editingId);

  return (
    <section>
      <div className="mb-5 flex flex-wrap items-center justify-between gap-3">
        <h1 className="text-2xl font-bold">{t("nav.movimenti")}</h1>
        <Button
          onClick={() => {
            setEditingId(null);
            setAdding(true);
          }}
        >
          <Plus size={16} aria-hidden="true" />
          {t("movimenti.add")}
        </Button>
      </div>
      {config.data && (
        <Dialog
          open={adding || editing !== undefined}
          onOpenChange={(open) => {
            if (open) return;
            setAdding(false);
            setEditingId(null);
          }}
        >
          <DialogContent
            title={editing ? t("movimenti.edit") : t("movimenti.add")}
            className="max-w-2xl"
          >
            <TransactionForm
              key={editing?.id ?? "new"}
              framed={false}
              config={config.data}
              initial={editing}
              today={todayRome()}
              onSubmit={async (input) => {
                if (editing) await update.mutateAsync({ id: editing.id, input });
                else await create.mutateAsync(input);
                setAdding(false);
                setEditingId(null);
              }}
              onCancel={() => {
                setAdding(false);
                setEditingId(null);
              }}
            />
          </DialogContent>
        </Dialog>
      )}
      <Balances />
      <Card className="mb-4 p-4">
        <Filters
          values={filters}
          config={config.data}
          onChange={setFilter}
          onClear={() => setSearch(new URLSearchParams())}
        />
        <div className="mt-3 flex justify-end border-t border-border pt-3">
          <ExportMenu filters={filters} sort={chosen} />
        </div>
      </Card>

      {page.isError && <Alert tone="danger" className="mb-3">{t("movimenti.error")}</Alert>}
      {page.isPending && (
        <div className="flex flex-col gap-2">
          {[0, 1, 2, 3, 4].map((i) => (
            <Skeleton key={i} className="h-10" />
          ))}
        </div>
      )}
      {page.isSuccess && items.length === 0 && <EmptyState title={t("movimenti.empty")} />}
      {items.length > 0 && (
        <Card className="overflow-x-auto px-2 py-1">
          <TransactionsTable
            rows={items}
            sort={sort}
            onSort={sortBy}
            editingId={editingId}
            onEdit={startEdit}
            onDelete={askDelete}
          />
        </Card>
      )}
      <ConfirmDialog
        open={deleting !== null}
        onOpenChange={(open) => !open && closeDelete()}
        message={t("movimenti.confirmDelete")}
        confirmLabel={t("movimenti.delete")}
        cancelLabel={t("movimenti.cancel")}
        error={deleteError}
        busy={remove.isPending}
        onConfirm={() => deleting && remove.mutate(deleting.id, { onSuccess: closeDelete })}
      />

      {total > 0 && (
        <div className="mt-4 flex items-center justify-end gap-3 text-sm text-muted-foreground">
          <span className="tabular-nums">
            {t("movimenti.range", {
              from: offset + 1,
              to: Math.min(offset + PAGE_SIZE, total),
              total,
            })}
          </span>
          <Button
            variant="secondary"
            size="sm"
            disabled={offset === 0}
            onClick={() => setOffset(Math.max(0, offset - PAGE_SIZE))}
          >
            {t("movimenti.previous")}
          </Button>
          <Button
            variant="secondary"
            size="sm"
            disabled={offset + PAGE_SIZE >= total}
            onClick={() => setOffset(offset + PAGE_SIZE)}
          >
            {t("movimenti.next")}
          </Button>
        </div>
      )}
    </section>
  );
}
