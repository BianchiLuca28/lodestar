import { type FormEvent, useId, useState } from "react";
import { useTranslation } from "react-i18next";

import { DateField } from "@/components/DateField";
import { amountForInput, parseAmount } from "@/lib/format";
import { ApiError } from "@/pages/movimenti/useTransactions";

import type { Planned, PlannedInput } from "./usePlannedExpenses";

type Field = "name" | "amount" | "expected_date" | "note";
type FormError = { field: Field | null; key: string };

const control = "rounded border border-gray-300 px-2 py-1 text-sm";

/** Add or edit a planned expense (#167); the date may stay empty ("da definire"). */
export function PlannedForm({
  expense,
  onSubmit,
  onCancel,
}: {
  expense: Planned | null; // null: a new one
  onSubmit: (input: PlannedInput) => Promise<unknown>;
  onCancel: () => void;
}) {
  const { t } = useTranslation();
  const ids = useId();
  const [name, setName] = useState(expense?.name ?? "");
  const [amount, setAmount] = useState(
    expense ? amountForInput(expense.amount) : "",
  );
  const [date, setDate] = useState<string | null>(
    expense?.expected_date ?? null,
  );
  const [note, setNote] = useState(expense?.note ?? "");
  const [error, setError] = useState<FormError | null>(null);
  const [saving, setSaving] = useState(false);
  const title = t(
    expense ? "piano.planned.editTitle" : "piano.planned.newTitle",
  );

  async function submit(event: FormEvent) {
    event.preventDefault();
    if (!name.trim()) {
      setError({ field: "name", key: "error.required" });
      return;
    }
    const parsed = parseAmount(amount);
    if (parsed === null || Number(parsed) <= 0) {
      setError({ field: "amount", key: "error.invalidAmount" });
      return;
    }
    setError(null);
    setSaving(true);
    try {
      await onSubmit({
        name,
        amount: parsed,
        expected_date: date,
        note: note || null,
      });
    } catch (err) {
      if (err instanceof ApiError) {
        setError({ field: err.field as Field | null, key: err.key });
      } else setError({ field: null, key: "piano.planned.genericError" });
    } finally {
      setSaving(false);
    }
  }

  const fieldError = (field: Field) =>
    error?.field === field ? (
      <span id={`${ids}-${field}-error`} className="text-red-700">
        {t(error.key)}
      </span>
    ) : null;
  const describe = (field: Field) =>
    error?.field === field ? `${ids}-${field}-error` : undefined;

  return (
    <form
      aria-label={title}
      onSubmit={(e) => void submit(e)}
      className="mb-4 rounded border border-gray-200 bg-gray-50 p-4"
    >
      <p className="mb-3 text-sm font-semibold">{title}</p>
      {error?.field === null && (
        <p className="mb-3 text-sm text-red-700">{t(error.key)}</p>
      )}
      <div className="flex flex-wrap items-start gap-3">
        <div className="flex flex-col gap-1 text-xs text-gray-600">
          <label htmlFor={`${ids}-name`}>{t("piano.planned.name")}</label>
          <input
            id={`${ids}-name`}
            className={control}
            value={name}
            aria-describedby={describe("name")}
            onChange={(e) => setName(e.target.value)}
          />
          {fieldError("name")}
        </div>
        <div className="flex flex-col gap-1 text-xs text-gray-600">
          <label htmlFor={`${ids}-amount`}>{t("piano.planned.amount")}</label>
          <input
            id={`${ids}-amount`}
            inputMode="decimal"
            className={control}
            value={amount}
            aria-describedby={describe("amount")}
            onChange={(e) => setAmount(e.target.value)}
          />
          {fieldError("amount")}
        </div>
        <div className="flex flex-col gap-1 text-xs text-gray-600">
          <label htmlFor={`${ids}-date`}>{t("piano.planned.date")}</label>
          <DateField
            id={`${ids}-date`}
            value={date ?? ""}
            aria-describedby={describe("expected_date")}
            onChange={setDate}
          />
          {fieldError("expected_date") ?? (
            <span className="text-gray-500">{t("piano.planned.dateHint")}</span>
          )}
        </div>
        <div className="flex flex-col gap-1 text-xs text-gray-600">
          <label htmlFor={`${ids}-note`}>{t("piano.planned.note")}</label>
          <input
            id={`${ids}-note`}
            className={control}
            value={note}
            aria-describedby={describe("note")}
            onChange={(e) => setNote(e.target.value)}
          />
          {fieldError("note")}
        </div>
      </div>
      <div className="mt-4 flex justify-end gap-2">
        <button
          type="button"
          onClick={onCancel}
          className="rounded border border-gray-300 px-3 py-1 text-sm"
        >
          {t("piano.planned.cancelForm")}
        </button>
        <button
          type="submit"
          disabled={saving}
          className="rounded bg-blue-600 px-3 py-1 text-sm text-white disabled:opacity-50"
        >
          {t("piano.planned.save")}
        </button>
      </div>
    </form>
  );
}
