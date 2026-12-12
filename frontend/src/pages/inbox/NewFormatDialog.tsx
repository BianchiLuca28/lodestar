import { type FormEvent, useEffect, useId, useRef, useState } from "react";
import { useTranslation } from "react-i18next";

import { Alert } from "@/components/ui/alert";
import { Button } from "@/components/ui/button";
import { Dialog, DialogContent, DialogFooter } from "@/components/ui/dialog";
import { Checkbox, Input, Label, Select } from "@/components/ui/form";
import { Skeleton } from "@/components/ui/skeleton";
import { formatDate, formatMoney } from "@/lib/format";
import { ApiError } from "@/pages/movimenti/useTransactions";

import {
  type DetectedTable,
  type FormatColumns,
  type FormatPreview,
  useBankFormatMutations,
} from "./useDrafts";

const field = "flex flex-col gap-1.5";
const radio = "size-4 accent-primary";

type Form = {
  date: string;
  note: string;
  split: boolean; // money in and out in two columns
  amount: string;
  money_in: string;
  money_out: string;
  details: string;
  hint: string;
  status: string;
  skip: string[];
  date_format: "dmy" | "mdy" | "ymd";
  decimal: "," | ".";
};

const EMPTY: Form = {
  date: "",
  note: "",
  split: false,
  amount: "",
  money_in: "",
  money_out: "",
  details: "",
  hint: "",
  status: "",
  skip: [],
  date_format: "dmy",
  decimal: ",",
};

function fromGuess(guess: FormatColumns | null | undefined): Form {
  if (!guess) return EMPTY;
  return {
    date: guess.date,
    note: guess.note,
    split: !guess.amount && Boolean(guess.money_in),
    amount: guess.amount ?? "",
    money_in: guess.money_in ?? "",
    money_out: guess.money_out ?? "",
    details: guess.details ?? "",
    hint: guess.hint ?? "",
    status: guess.status ?? "",
    skip: guess.skip ?? [],
    date_format: guess.date_format ?? "dmy",
    decimal: guess.decimal ?? ",",
  };
}

function toColumns(form: Form): FormatColumns {
  const optional = (value: string) => value || null;
  return {
    date: form.date,
    note: form.note,
    amount: form.split ? null : optional(form.amount),
    money_in: form.split ? optional(form.money_in) : null,
    money_out: form.split ? optional(form.money_out) : null,
    details: optional(form.details),
    hint: optional(form.hint),
    status: optional(form.status),
    skip: form.status ? form.skip : [],
    date_format: form.date_format,
    decimal: form.decimal,
  };
}

function complete(form: Form): boolean {
  const amount = form.split ? form.money_in && form.money_out : form.amount;
  return Boolean(form.date && form.note && amount);
}

/**
 * Map a bank Lodestar doesn't know yet (issue #144): the file's first rows, the local model's
 * guess at which column holds what, for the user to confirm or change; a preview read by the
 * same code as every import; then the format is saved under a name and the file imported.
 */
export function NewFormatDialog({
  file,
  onImport,
  onClose,
}: {
  file: File;
  onImport: (format: string) => Promise<unknown>;
  onClose: () => void;
}) {
  const { t } = useTranslation();
  const ids = useId();
  const { detect, preview, save } = useBankFormatMutations();
  const [table, setTable] = useState<DetectedTable | null>(null);
  const [form, setForm] = useState<Form>(EMPTY);
  const [shown, setShown] = useState<FormatPreview | null>(null);
  const [label, setLabel] = useState("");
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  const started = useRef(false);

  useEffect(() => {
    if (started.current) return; // one model call per file, even in StrictMode
    started.current = true;
    detect
      .mutateAsync(file)
      .then((found) => {
        setTable(found);
        setForm(fromGuess(found.guess));
      })
      .catch((err: unknown) => {
        setError(err instanceof ApiError ? t(err.key) : t("inbox.newFormat.failed"));
      });
  }, [detect, file, t]);

  function change(patch: Partial<Form>) {
    setForm((current) => ({ ...current, ...patch }));
    setShown(null); // a preview holds only for the columns it was read with
    setError(null);
  }

  function fail(err: unknown) {
    setError(err instanceof ApiError ? t(err.key) : t("inbox.newFormat.failed"));
  }

  async function showPreview() {
    setError(null);
    setBusy(true);
    try {
      setShown(await preview.mutateAsync({ file, columns: toColumns(form) }));
    } catch (err) {
      fail(err);
    } finally {
      setBusy(false);
    }
  }

  async function submit(event: FormEvent) {
    event.preventDefault();
    if (!table || !shown || !label.trim()) return;
    setError(null);
    setBusy(true);
    try {
      const saved = await save.mutateAsync({
        label: label.trim(),
        header: table.columns.map((c) => c.name),
        columns: toColumns(form),
      });
      await onImport(saved.name);
    } catch (err) {
      fail(err);
    } finally {
      setBusy(false);
    }
  }

  const names = table?.columns.map((c) => c.name) ?? [];
  const pick = (id: string, key: keyof Form, labelKey: string, optional = false) => (
    <div className={field}>
      <Label htmlFor={`${ids}-${id}`}>{t(labelKey)}</Label>
      <Select
        id={`${ids}-${id}`}
        value={String(form[key])}
        onChange={(e) =>
          change(
            key === "status"
              ? { status: e.target.value, skip: [] }
              : ({ [key]: e.target.value } as Partial<Form>),
          )
        }
      >
        <option value="">{t(optional ? "inbox.newFormat.none" : "inbox.newFormat.choose")}</option>
        {names.map((name) => (
          <option key={name} value={name}>
            {name}
          </option>
        ))}
      </Select>
    </div>
  );
  const values = form.status ? (table?.values[form.status] ?? []) : [];
  const notice = !table
    ? null
    : table.known
      ? t("inbox.newFormat.known", { label: table.known })
      : table.guess
        ? t("inbox.newFormat.guessed")
        : table.model_down
          ? t("inbox.newFormat.modelDown")
          : t("inbox.newFormat.noGuess");

  return (
    <Dialog open onOpenChange={(open) => !open && onClose()}>
      <DialogContent
        title={t("inbox.newFormat.title")}
        description={t("inbox.newFormat.intro")}
        className="max-w-4xl"
      >
        {!table && !error && (
          <div className="flex flex-col gap-2">
            <p className="text-sm text-muted-foreground">{t("inbox.newFormat.reading")}</p>
            <Skeleton className="h-32" />
          </div>
        )}
        {table && (
          <form onSubmit={(e) => void submit(e)} className="flex flex-col gap-4">
            {notice && <Alert tone="info">{notice}</Alert>}
            <div className="overflow-x-auto rounded-control border border-border">
              <table className="min-w-full text-xs">
                <caption className="px-3 py-2 text-left text-muted-foreground">
                  {t("inbox.newFormat.sample", {
                    sheet: table.sheet,
                    row: table.header_row,
                    count: table.data_rows,
                  })}
                </caption>
                <thead className="bg-muted">
                  <tr>
                    {names.map((name) => (
                      <th key={name} className="border-y border-border px-3 py-1.5 text-left font-medium">
                        {name}
                      </th>
                    ))}
                  </tr>
                </thead>
                <tbody>
                  {table.rows.map((row, r) => (
                    <tr key={r}>
                      {row.map((cell, c) => (
                        <td key={c} className="max-w-48 truncate border-b border-border px-3 py-1.5">
                          {cell ?? ""}
                        </td>
                      ))}
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>

            <div className="grid grid-cols-1 gap-4 sm:grid-cols-3">
              {pick("date", "date", "inbox.newFormat.date")}
              {pick("note", "note", "inbox.newFormat.note")}
              <fieldset className="flex flex-col gap-1.5 text-sm">
                <legend className="mb-1.5 font-medium">{t("inbox.newFormat.amountKind")}</legend>
                <label className="flex items-center gap-2">
                  <input
                    type="radio"
                    className={radio}
                    name={`${ids}-split`}
                    checked={!form.split}
                    onChange={() => change({ split: false })}
                  />
                  {t("inbox.newFormat.signed")}
                </label>
                <label className="flex items-center gap-2">
                  <input
                    type="radio"
                    className={radio}
                    name={`${ids}-split`}
                    checked={form.split}
                    onChange={() => change({ split: true })}
                  />
                  {t("inbox.newFormat.split")}
                </label>
              </fieldset>
              {form.split ? (
                <>
                  {pick("in", "money_in", "inbox.newFormat.moneyIn")}
                  {pick("out", "money_out", "inbox.newFormat.moneyOut")}
                </>
              ) : (
                pick("amount", "amount", "inbox.newFormat.amount")
              )}
              {pick("details", "details", "inbox.newFormat.details", true)}
              {pick("hint", "hint", "inbox.newFormat.hint", true)}
              {pick("status", "status", "inbox.newFormat.status", true)}
              <div className={field}>
                <Label htmlFor={`${ids}-dates`}>{t("inbox.newFormat.dateFormat")}</Label>
                <Select
                  id={`${ids}-dates`}
                  value={form.date_format}
                  onChange={(e) => change({ date_format: e.target.value as Form["date_format"] })}
                >
                  {(["dmy", "mdy", "ymd"] as const).map((f) => (
                    <option key={f} value={f}>
                      {t(`inbox.newFormat.${f}`)}
                    </option>
                  ))}
                </Select>
              </div>
              <div className={field}>
                <Label htmlFor={`${ids}-numbers`}>{t("inbox.newFormat.decimal")}</Label>
                <Select
                  id={`${ids}-numbers`}
                  value={form.decimal}
                  onChange={(e) => change({ decimal: e.target.value as Form["decimal"] })}
                >
                  <option value=",">{t("inbox.newFormat.comma")}</option>
                  <option value=".">{t("inbox.newFormat.point")}</option>
                </Select>
              </div>
            </div>
            {values.length > 0 && (
              <fieldset className="flex flex-wrap gap-4 text-sm">
                <legend className="mb-1.5 font-medium">{t("inbox.newFormat.skip")}</legend>
                {values.map((value) => (
                  <label key={value} className="flex items-center gap-2">
                    <Checkbox
                      checked={form.skip.includes(value)}
                      onChange={(e) =>
                        change({
                          skip: e.target.checked
                            ? [...form.skip, value]
                            : form.skip.filter((v) => v !== value),
                        })
                      }
                    />
                    {value}
                  </label>
                ))}
              </fieldset>
            )}

            <div>
              <Button variant="secondary" disabled={busy || !complete(form)} onClick={() => void showPreview()}>
                {t("inbox.newFormat.preview")}
              </Button>
            </div>
            {shown && (
              <section
                aria-label={t("inbox.newFormat.preview")}
                className="rounded-control border border-border bg-muted/50 p-3 text-sm"
              >
                <h3 className="font-semibold">
                  {t("inbox.newFormat.previewTitle", { count: shown.movements })}
                  {shown.skipped.length > 0 &&
                    ` · ${t("inbox.newFormat.skipped", { count: shown.skipped.length })}`}
                </h3>
                <table className="mt-2 text-xs">
                  <tbody>
                    {shown.lines.map((line) => (
                      <tr key={line.row}>
                        <td className="px-2 py-0.5">{formatDate(line.date)}</td>
                        <td className="px-2 py-0.5 text-right tabular-nums">
                          {line.direction === "out" ? "−" : "+"}
                          {formatMoney(line.amount)}
                        </td>
                        <td className="px-2 py-0.5 text-muted-foreground">
                          {t(`inbox.newFormat.${line.direction}`)}
                        </td>
                        <td className="px-2 py-0.5">{line.note}</td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </section>
            )}
            {shown && (
              <div className={field}>
                <Label htmlFor={`${ids}-label`}>{t("inbox.newFormat.name")}</Label>
                <Input
                  id={`${ids}-label`}
                  value={label}
                  maxLength={60}
                  placeholder={t("inbox.newFormat.namePlaceholder")}
                  onChange={(e) => setLabel(e.target.value)}
                />
              </div>
            )}
            {error && (
              <p role="alert" className="text-sm text-danger">
                {error}
              </p>
            )}
            <DialogFooter className="mt-0">
              <Button variant="secondary" onClick={onClose}>
                {t("inbox.newFormat.cancel")}
              </Button>
              <Button type="submit" disabled={busy || !shown || !label.trim()}>
                {t("inbox.newFormat.saveImport")}
              </Button>
            </DialogFooter>
          </form>
        )}
        {!table && error && (
          <>
            <p role="alert" className="text-sm text-danger">
              {error}
            </p>
            <DialogFooter>
              <Button variant="secondary" onClick={onClose}>
                {t("inbox.newFormat.cancel")}
              </Button>
            </DialogFooter>
          </>
        )}
      </DialogContent>
    </Dialog>
  );
}
