import { useId, useState } from "react";
import { useTranslation } from "react-i18next";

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

const action =
  "rounded border border-gray-300 px-2 py-0.5 text-xs hover:bg-gray-50";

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
    <section className="mb-8" aria-labelledby={titleId}>
      <div className="mb-2 flex items-center justify-between gap-2">
        <h2 id={titleId} className="text-lg font-semibold">
          {t("piano.planned.title")}
        </h2>
        {editing === null && (
          <button
            type="button"
            onClick={() => setEditing("new")}
            className="rounded border border-blue-600 px-3 py-1 text-sm text-blue-700"
          >
            {t("piano.planned.add")}
          </button>
        )}
      </div>
      {editing !== null && (
        <PlannedForm
          key={editing === "new" ? "new" : editing.id}
          expense={editing === "new" ? null : editing}
          onSubmit={save}
          onCancel={() => setEditing(null)}
        />
      )}
      {planned.isError && (
        <p className="text-red-700">{t("piano.planned.error")}</p>
      )}
      {planned.isPending && (
        <p className="text-gray-500">{t("piano.loading")}</p>
      )}
      {planned.data?.length === 0 && (
        <p className="text-sm text-gray-500">{t("piano.planned.empty")}</p>
      )}
      {planned.data && planned.data.length > 0 && (
        <table className="w-full text-sm">
          <thead className="text-left text-xs text-gray-500">
            <tr>
              <th className="py-1 pr-3 font-normal">
                {t("piano.planned.name")}
              </th>
              <th className="py-1 pr-3 text-right font-normal">
                {t("piano.planned.amount")}
              </th>
              <th className="py-1 pr-3 font-normal">
                {t("piano.planned.date")}
              </th>
              <th className="py-1 pr-3 font-normal">
                {t("piano.planned.status")}
              </th>
              <th className="py-1 pr-3 font-normal">
                {t("piano.planned.note")}
              </th>
              <th className="py-1 font-normal">
                <span className="sr-only">{t("piano.planned.actions")}</span>
              </th>
            </tr>
          </thead>
          <tbody>
            {planned.data.map((p) => {
              const closed = p.status !== "planned";
              const overdue =
                p.due_soon &&
                p.expected_date !== null &&
                p.expected_date < today;
              return (
                <tr
                  key={p.id}
                  aria-label={p.name}
                  className={cn(
                    "border-t border-gray-100",
                    p.due_soon && "bg-amber-50",
                    closed && "text-gray-400",
                  )}
                >
                  <td className="py-1 pr-3">
                    {p.name}
                    {p.due_soon && (
                      <span className="ml-2 rounded bg-amber-100 px-1.5 text-xs text-amber-800">
                        {t(
                          overdue
                            ? "piano.planned.overdue"
                            : "piano.planned.dueSoon",
                        )}
                      </span>
                    )}
                  </td>
                  <td className="py-1 pr-3 text-right tabular-nums">
                    {formatMoney(p.amount)}
                  </td>
                  <td className="py-1 pr-3 tabular-nums">
                    {p.expected_date
                      ? formatDate(p.expected_date)
                      : t("piano.planned.undated")}
                  </td>
                  <td className="py-1 pr-3">
                    {t(`piano.planned.statusLabel.${p.status}`)}
                  </td>
                  <td className="py-1 pr-3">{p.note ?? ""}</td>
                  <td className="py-1 whitespace-nowrap text-right">
                    <span className="inline-flex gap-1">
                      <button
                        type="button"
                        className={action}
                        onClick={() => setEditing(p)}
                      >
                        {t("piano.planned.edit")}
                      </button>
                      {closed ? (
                        <button
                          type="button"
                          className={action}
                          onClick={() => move(p, "planned")}
                        >
                          {t("piano.planned.reopen")}
                        </button>
                      ) : (
                        <>
                          <button
                            type="button"
                            className={action}
                            onClick={() => move(p, "done")}
                          >
                            {t("piano.planned.markDone")}
                          </button>
                          <button
                            type="button"
                            className={action}
                            onClick={() => move(p, "cancelled")}
                          >
                            {t("piano.planned.markCancelled")}
                          </button>
                        </>
                      )}
                    </span>
                  </td>
                </tr>
              );
            })}
          </tbody>
        </table>
      )}
    </section>
  );
}
