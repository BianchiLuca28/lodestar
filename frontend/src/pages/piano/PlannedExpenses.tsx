import { useId, useState } from "react";
import { Plus } from "lucide-react";
import { useTranslation } from "react-i18next";

import { Alert } from "@/components/ui/alert";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Card } from "@/components/ui/card";
import { Dialog, DialogContent } from "@/components/ui/dialog";
import { EmptyState } from "@/components/ui/empty-state";
import { Skeleton } from "@/components/ui/skeleton";
import { Table, TBody, TCell, THead, THeadCell, TRow } from "@/components/ui/table";

import { formatDate, formatMoney, todayRome } from "@/lib/format";
import { cn } from "@/lib/utils";

import { PlannedForm } from "./PlannedForm";
import {
  type Planned,
  type PlannedInput,
  type PlannedStatus,
  usePlannedExpenses,
  usePlannedMutations,
} from "./usePlannedExpenses";

/** Piano's planned expenses (F16, #167): the ones due within 60 days, or overdue, stand out. */
export function PlannedExpenses() {
  const { t } = useTranslation();
  const titleId = useId();
  const planned = usePlannedExpenses();
  const { create, update, setStatus } = usePlannedMutations();
  const [editing, setEditing] = useState<Planned | "new" | null>(null);
  const today = todayRome();

  async function save(input: PlannedInput) {
    if (editing === "new") await create.mutateAsync(input);
    else if (editing) await update.mutateAsync({ id: editing.id, input });
    setEditing(null);
  }

  const move = (p: Planned, status: PlannedStatus) =>
    setStatus.mutate({ id: p.id, status });

  return (
    <section aria-labelledby={titleId}>
      <h2 id={titleId} className="sr-only">
        {t("piano.planned.title")}
      </h2>
      <div className="mb-3 flex justify-end">
        <Button variant="secondary" size="sm" onClick={() => setEditing("new")}>
          <Plus size={14} aria-hidden="true" />
          {t("piano.planned.add")}
        </Button>
      </div>
      <Dialog open={editing !== null} onOpenChange={(open) => !open && setEditing(null)}>
        <DialogContent
          title={t(editing === "new" ? "piano.planned.newTitle" : "piano.planned.editTitle")}
        >
          {editing !== null && (
            <PlannedForm
              key={editing === "new" ? "new" : editing.id}
              expense={editing === "new" ? null : editing}
              onSubmit={save}
              onCancel={() => setEditing(null)}
            />
          )}
        </DialogContent>
      </Dialog>
      {planned.isError && <Alert tone="danger" className="mb-3">{t("piano.planned.error")}</Alert>}
      {planned.isPending && <Skeleton className="h-40" />}
      {planned.data?.length === 0 && <EmptyState title={t("piano.planned.empty")} />}
      {planned.data && planned.data.length > 0 && (
        <Card className="overflow-x-auto px-2 py-1">
          <Table aria-labelledby={titleId}>
            <THead>
              <TRow>
                <THeadCell>{t("piano.planned.name")}</THeadCell>
                <THeadCell numeric>{t("piano.planned.amount")}</THeadCell>
                <THeadCell>{t("piano.planned.date")}</THeadCell>
                <THeadCell>{t("piano.planned.status")}</THeadCell>
                <THeadCell>{t("piano.planned.note")}</THeadCell>
                <THeadCell>
                  <span className="sr-only">{t("piano.planned.actions")}</span>
                </THeadCell>
              </TRow>
            </THead>
            <TBody>
              {planned.data.map((p) => {
                const closed = p.status !== "planned";
                const overdue =
                  p.due_soon && p.expected_date !== null && p.expected_date < today;
                return (
                  <TRow
                    key={p.id}
                    aria-label={p.name}
                    data-due-soon={p.due_soon || undefined}
                    className={cn(p.due_soon && "bg-warning/10", closed && "text-muted-foreground")}
                  >
                    <TCell className="font-medium">
                      {p.name}
                      {p.due_soon && (
                        <Badge tone={overdue ? "breach" : "warning"} className="ml-2">
                          {t(overdue ? "piano.planned.overdue" : "piano.planned.dueSoon")}
                        </Badge>
                      )}
                    </TCell>
                    <TCell numeric>{formatMoney(p.amount)}</TCell>
                    <TCell className="tabular-nums">
                      {p.expected_date ? formatDate(p.expected_date) : t("piano.planned.undated")}
                    </TCell>
                    <TCell>
                      <Badge tone={p.status === "done" ? "ok" : "neutral"}>
                        {t(`piano.planned.statusLabel.${p.status}`)}
                      </Badge>
                    </TCell>
                    <TCell className="text-muted-foreground">{p.note ?? ""}</TCell>
                    <TCell>
                      <span className="flex justify-end gap-1 whitespace-nowrap">
                        <Button variant="ghost" size="sm" onClick={() => setEditing(p)}>
                          {t("piano.planned.edit")}
                        </Button>
                        {closed ? (
                          <Button variant="ghost" size="sm" onClick={() => move(p, "planned")}>
                            {t("piano.planned.reopen")}
                          </Button>
                        ) : (
                          <>
                            <Button variant="ghost" size="sm" onClick={() => move(p, "done")}>
                              {t("piano.planned.markDone")}
                            </Button>
                            <Button variant="ghost" size="sm" onClick={() => move(p, "cancelled")}>
                              {t("piano.planned.markCancelled")}
                            </Button>
                          </>
                        )}
                      </span>
                    </TCell>
                  </TRow>
                );
              })}
            </TBody>
          </Table>
        </Card>
      )}
    </section>
  );
}
