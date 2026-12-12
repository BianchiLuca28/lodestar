import { type FormEvent, type ReactNode, useId, useState } from "react";
import { useTranslation } from "react-i18next";

import { DateField } from "@/components/DateField";
import { Alert } from "@/components/ui/alert";
import { Button } from "@/components/ui/button";
import { Checkbox, Input, Label, Select } from "@/components/ui/form";
import { amountForInput, parseAmount } from "@/lib/format";
import { cn } from "@/lib/utils";

import {
  ApiError,
  type AppConfig,
  type Transaction,
  type TransactionInput,
} from "./useTransactions";

type Kind = "expense" | "income" | "transfer";
type FieldName = "date" | "amount" | "from_account" | "to_account" | "category" | "subcategory";
type FormError = { field: FieldName | null; key: string };

const KINDS: Kind[] = ["expense", "income", "transfer"];

function defaultAccount(config: AppConfig): string {
  return (config.accounts.find((a) => a.is_default) ?? config.accounts[0])?.name ?? "";
}

function otherAccount(config: AppConfig, not: string): string {
  return config.accounts.find((a) => a.name !== not)?.name ?? "";
}

export function TransactionForm({
  config,
  initial,
  today,
  onSubmit,
  onCancel,
  framed = true,
}: {
  config: AppConfig;
  initial?: Transaction;
  today: string;
  onSubmit: (input: TransactionInput) => Promise<unknown>;
  onCancel: () => void;
  /** A panel of its own (inline, in an Inbox draft); false inside a dialog (Movimenti). */
  framed?: boolean;
}) {
  const { t } = useTranslation();
  const ids = useId();
  const fallback = defaultAccount(config);

  const [kind, setKind] = useState<Kind>(initial?.direction ?? "expense");
  const [date, setDate] = useState<string | null>(initial?.date ?? today);
  const [amount, setAmount] = useState(initial ? amountForInput(initial.amount) : "");
  const [from, setFrom] = useState(initial?.from_account ?? fallback);
  const [to, setTo] = useState(
    initial?.to_account ?? (initial ? fallback : otherAccount(config, fallback)),
  );
  const [category, setCategory] = useState(initial?.category ?? "");
  const [subcategory, setSubcategory] = useState(initial?.subcategory ?? "");
  const [note, setNote] = useState(initial?.note ?? "");
  const [tag, setTag] = useState(initial?.tag ?? "");
  const [exclude, setExclude] = useState(initial?.exclude_from_stats ?? false);
  const [error, setError] = useState<FormError | null>(null);
  const [saving, setSaving] = useState(false);

  const subcategories = config.categories.find((c) => c.name === category)?.subcategories ?? [];
  const errorId = (field: FieldName) => `${ids}-${field}-error`;

  function chooseKind(next: Kind) {
    setKind(next);
    // Keep the accounts sensible: an income lands on the default account unless one is set.
    if (next === "income" && !to) setTo(fallback);
    if (next === "income" && kind === "expense") setTo(from || fallback);
    if (next === "expense" && kind === "income") setFrom(to || fallback);
    if (next === "transfer" && (!to || to === from)) setTo(otherAccount(config, from));
  }

  async function submit(event: FormEvent) {
    event.preventDefault();
    if (!date) {
      setError({ field: "date", key: "error.invalidDate" });
      return;
    }
    const parsed = parseAmount(amount);
    if (parsed === null) {
      setError({ field: "amount", key: "error.invalidAmount" });
      return;
    }
    setError(null);
    setSaving(true);
    try {
      await onSubmit({
        date,
        amount: parsed,
        from_account: kind === "income" ? null : from || null,
        to_account: kind === "expense" ? null : to || null,
        category,
        subcategory: subcategory || null,
        note: note || null,
        tag: tag || null,
        exclude_from_stats: exclude,
      });
    } catch (err) {
      if (err instanceof ApiError) setError({ field: err.field as FieldName | null, key: err.key });
      else setError({ field: null, key: "movimenti.form.genericError" });
    } finally {
      setSaving(false);
    }
  }

  function Field({
    name,
    label,
    children,
  }: {
    name: FieldName | "note" | "tag";
    label: string;
    children: (props: { id: string; "aria-describedby"?: string }) => ReactNode;
  }) {
    const id = `${ids}-${name}`;
    const hasError = error?.field === name;
    return (
      <div className="flex flex-col gap-1.5">
        <Label htmlFor={id}>{label}</Label>
        {children({ id, "aria-describedby": hasError ? errorId(name as FieldName) : undefined })}
        {hasError && (
          <span id={errorId(name as FieldName)} className="text-xs text-danger">
            {t(error.key)}
          </span>
        )}
      </div>
    );
  }

  const accountOptions = config.accounts.map((a) => (
    <option key={a.name} value={a.name}>
      {a.name}
    </option>
  ));

  return (
    <form
      aria-label={t("movimenti.formLabel")}
      onSubmit={(e) => void submit(e)}
      className={cn(framed && "rounded-card border border-border bg-muted/50 p-4")}
    >
      {error?.field === null && <p className="mb-3 text-sm text-danger">{t(error.key)}</p>}

      <fieldset className="mb-4 flex gap-5 text-sm">
        <legend className="sr-only">{t("movimenti.form.type")}</legend>
        {KINDS.map((k) => (
          <label key={k} className="flex items-center gap-2">
            <input
              type="radio"
              className="size-4 accent-primary"
              name={`${ids}-kind`}
              checked={kind === k}
              onChange={() => chooseKind(k)}
            />
            {t(`movimenti.form.${k}`)}
          </label>
        ))}
      </fieldset>

      <div className={cn("grid grid-cols-2 gap-3", framed && "md:grid-cols-4")}>
        {Field({
          name: "date",
          label: t("movimenti.form.date"),
          children: (p) => (
            <DateField {...p} value={date ?? ""} onChange={setDate} />
          ),
        })}
        {Field({
          name: "amount",
          label: t("movimenti.form.amount"),
          children: (p) => (
            <Input
              {...p}
              inputMode="decimal"
              value={amount}
              onChange={(e) => setAmount(e.target.value)}
            />
          ),
        })}
        {kind !== "income" &&
          Field({
            name: "from_account",
            label: t("movimenti.form.from"),
            children: (p) => (
              <Select {...p} value={from} onChange={(e) => setFrom(e.target.value)}>
                {accountOptions}
              </Select>
            ),
          })}
        {kind !== "expense" &&
          Field({
            name: "to_account",
            label: t("movimenti.form.to"),
            children: (p) => (
              <Select {...p} value={to} onChange={(e) => setTo(e.target.value)}>
                {accountOptions}
              </Select>
            ),
          })}
        {Field({
          name: "category",
          label: t("movimenti.form.category"),
          children: (p) => (
            <Select
              {...p}
              value={category}
              onChange={(e) => {
                setCategory(e.target.value);
                setSubcategory("");
              }}
            >
              <option value="">{t("movimenti.form.choose")}</option>
              {config.categories.map((c) => (
                <option key={c.name} value={c.name}>
                  {c.name}
                </option>
              ))}
            </Select>
          ),
        })}
        {Field({
          name: "subcategory",
          label: t("movimenti.form.subcategory"),
          children: (p) =>
            subcategories.length > 0 ? (
              <Select
                {...p}
                value={subcategory}
                onChange={(e) => setSubcategory(e.target.value)}
              >
                <option value="">{t("movimenti.form.none")}</option>
                {subcategories.map((s) => (
                  <option key={s} value={s}>
                    {s}
                  </option>
                ))}
              </Select>
            ) : (
              <Input
                {...p}
                value={subcategory}
                onChange={(e) => setSubcategory(e.target.value)}
              />
            ),
        })}
        {Field({
          name: "note",
          label: t("movimenti.form.note"),
          children: (p) => (
            <Input {...p} value={note} onChange={(e) => setNote(e.target.value)} />
          ),
        })}
        {Field({
          name: "tag",
          label: t("movimenti.form.tag"),
          children: (p) => (
            <Input {...p} value={tag} onChange={(e) => setTag(e.target.value)} />
          ),
        })}
      </div>

      {category !== "" && category === config.trade_category && (
        // A purchase or sale written here would leave Portafoglio unaware of it (ADR 0023).
        <Alert tone="warning" role="note" className="mt-4">
          {t("movimenti.form.tradeHint")}
        </Alert>
      )}
      <div className="mt-4 flex flex-wrap items-center justify-between gap-3">
        <label className="flex items-center gap-2 text-sm">
          <Checkbox checked={exclude} onChange={(e) => setExclude(e.target.checked)} />
          {t("movimenti.form.exclude")}
        </label>
        <div className="flex gap-2">
          <Button variant="secondary" onClick={onCancel}>
            {t("movimenti.cancel")}
          </Button>
          <Button type="submit" disabled={saving}>
            {t("movimenti.save")}
          </Button>
        </div>
      </div>
    </form>
  );
}
