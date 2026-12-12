import { type FormEvent, type ReactNode, useId, useState } from "react";
import { useTranslation } from "react-i18next";

import { buttonVariants, control as sharedControl } from "@/components/ui/variants";
import { cn } from "@/lib/utils";

import { DateField } from "@/components/DateField";
import {
  formatDate,
  formatMoney,
  parseAmount,
  parseDecimal,
  parseNominal,
  todayRome,
} from "@/lib/format";
import { ApiError, type AppConfig } from "@/pages/movimenti/useTransactions";

import type { Instrument } from "./useInstruments";
import type { Trade, TradeInput, TradePreview } from "./useTrades";

type FieldName =
  | "date"
  | "instrument_id"
  | "side"
  | "quantity"
  | "price"
  | "accrued_interest"
  | "fees"
  | "taxes"
  | "account";
type FormError = { field: FieldName | null; key: string };

/** A new trade filled in ahead, e.g. a bond's redemption: a sale at 100 on its maturity, or a
 * trade a bank import proposes (#139), whose instrument, quantity or price may be unknown. */
export type TradePrefill = Pick<TradeInput, "date" | "side" | "account"> & {
  instrument_id: number | null;
  quantity: string | null; // as the API gives it: "1000"
  price: string | null;
};

const control = cn(sharedControl, "h-9");
const PLACES = 4; // quantities like 12,5 units; bond prices like 98,4512

/** An optional euro amount: empty is zero. */
function money(input: string): string | null {
  return input.trim() === "" ? "0.00" : parseAmount(input);
}

/** An API number as the user would type it ("92.45" → "92,45"); zero amounts as empty. */
function forInput(value: string | null | undefined, emptyWhenZero = false): string {
  if (value == null || (emptyWhenZero && Number(value) === 0)) return "";
  return value.replace(".", ",");
}

/**
 * Record or edit a buy or sell (issues #102, #122). "Continua" asks the backend for the lines
 * the trade writes (for an edit, in place of its current ones); nothing is saved until
 * "Conferma". The trade owns those lines: they change only from here (ADR 0023).
 */
export function TradeForm({
  config,
  instruments,
  initial,
  prefill,
  hint,
  onPreview,
  onSubmit,
  onCancel,
  framed = true,
}: {
  config: AppConfig;
  instruments: Instrument[];
  initial?: Trade;
  prefill?: TradePrefill;
  hint?: ReactNode; // over the fields of a prefilled trade; default: the redemption's
  onPreview: (input: TradeInput) => Promise<TradePreview>;
  onSubmit: (input: TradeInput) => Promise<unknown>;
  onCancel: () => void;
  /** A panel of its own (inline, in the Inbox); false inside a dialog (Portafoglio). */
  framed?: boolean;
}) {
  const { t } = useTranslation();
  const ids = useId();

  const start = initial ?? prefill;
  const [date, setDate] = useState<string | null>(start?.date ?? todayRome());
  const [instrumentId, setInstrumentId] = useState(
    String(start?.instrument_id ?? instruments[0]?.id ?? ""),
  );
  const [side, setSide] = useState<"buy" | "sell">(start?.side ?? "buy");
  const [quantity, setQuantity] = useState(forInput(start?.quantity));
  const [price, setPrice] = useState(forInput(start?.price));
  const [accrued, setAccrued] = useState(forInput(initial?.accrued_interest, true));
  const [fees, setFees] = useState(forInput(initial?.fees, true));
  const [taxes, setTaxes] = useState(forInput(initial?.taxes, true));
  const [account, setAccount] = useState(start?.account ?? config.trade_account);
  const [error, setError] = useState<FormError | null>(null);
  const [busy, setBusy] = useState(false);
  const [preview, setPreview] = useState<{ input: TradeInput; result: TradePreview } | null>(
    null,
  );

  const instrument = instruments.find((i) => String(i.id) === instrumentId);
  const bond = instrument?.asset_class === "govt_bond";
  const errorId = (field: FieldName) => `${ids}-${field}-error`;

  /** Any change sends the user back to editing: the preview no longer matches. */
  function edit<T>(set: (value: T) => void) {
    return (value: T) => {
      set(value);
      setPreview(null);
    };
  }

  function read(): TradeInput | FormError {
    if (!date) return { field: "date", key: "error.invalidDate" };
    const parsedQuantity = bond ? parseNominal(quantity) : parseDecimal(quantity, PLACES);
    if (parsedQuantity === null) return { field: "quantity", key: "error.invalidQuantity" };
    const parsedPrice = parseDecimal(price, PLACES);
    if (parsedPrice === null) return { field: "price", key: "error.invalidPrice" };
    const parsedAccrued = bond ? money(accrued) : "0.00";
    if (parsedAccrued === null) return { field: "accrued_interest", key: "error.invalidAmount" };
    const parsedFees = money(fees);
    if (parsedFees === null) return { field: "fees", key: "error.invalidAmount" };
    const parsedTaxes = side === "sell" ? money(taxes) : "0.00";
    if (parsedTaxes === null) return { field: "taxes", key: "error.invalidAmount" };
    return {
      date,
      instrument_id: Number(instrumentId),
      side,
      quantity: parsedQuantity,
      price: parsedPrice,
      account,
      accrued_interest: parsedAccrued,
      fees: parsedFees,
      taxes: parsedTaxes,
    };
  }

  async function run(action: () => Promise<unknown>) {
    setError(null);
    setBusy(true);
    try {
      await action();
    } catch (err) {
      if (err instanceof ApiError) {
        setError({ field: err.field as FieldName | null, key: err.key });
        setPreview(null);
      } else setError({ field: null, key: "portafoglio.form.genericError" });
    } finally {
      setBusy(false);
    }
  }

  async function submit(event: FormEvent) {
    event.preventDefault();
    if (preview) {
      const confirmed = preview.input;
      await run(() => onSubmit(confirmed));
      return;
    }
    const input = read();
    if ("key" in input) {
      setError(input);
      return;
    }
    await run(async () => setPreview({ input, result: await onPreview(input) }));
  }

  function Field({
    name: field,
    label,
    hint,
    children,
  }: {
    name: FieldName;
    label: string;
    hint?: string;
    children: (props: { id: string; "aria-describedby"?: string }) => ReactNode;
  }) {
    const id = `${ids}-${field}`;
    const hasError = error?.field === field;
    return (
      <div className="flex flex-col gap-1.5 text-sm font-medium text-foreground">
        <label htmlFor={id}>{label}</label>
        {children({ id, "aria-describedby": hasError ? errorId(field) : undefined })}
        {hasError ? (
          <span id={errorId(field)} className="text-xs font-normal text-danger">
            {t(error.key)}
          </span>
        ) : (
          hint && <span className="text-xs font-normal text-muted-foreground">{hint}</span>
        )}
      </div>
    );
  }

  const describeLine = (line: {
    date: string;
    amount: string;
    from_account?: string | null;
    to_account?: string | null;
    category: string;
    subcategory?: string | null;
    note?: string | null;
  }) => {
    const direction = line.from_account
      ? t("portafoglio.trades.out", { account: line.from_account })
      : t("portafoglio.trades.in", { account: line.to_account ?? "" });
    const category = line.subcategory ? `${line.category} › ${line.subcategory}` : line.category;
    return `${formatDate(line.date)} · ${formatMoney(line.amount)} ${direction} · ${category}${line.note ? ` · ${line.note}` : ""}`;
  };

  return (
    <form
      aria-label={t(initial ? "portafoglio.trades.editLabel" : "portafoglio.trades.formLabel")}
      onSubmit={(e) => void submit(e)}
      className={cn(framed && "mb-4 rounded-card border border-border bg-muted/50 p-4")}
    >
      {framed && (
        <p className="mb-3 text-sm font-semibold">
          {t(initial ? "portafoglio.trades.editLabel" : "portafoglio.trades.formLabel")}
        </p>
      )}
      {error?.field === null && <p className="mb-3 text-sm text-danger">{t(error.key)}</p>}
      {prefill && !initial && (
        <p className="mb-3 text-sm text-muted-foreground">
          {hint ?? t("portafoglio.trades.redemptionHint")}
        </p>
      )}
      <div className={cn("grid grid-cols-2 gap-3", framed && "md:grid-cols-4")}>
        {Field({
          name: "date",
          label: t("portafoglio.trades.date"),
          children: (p) => (
            <DateField {...p} value={date ?? ""} onChange={edit(setDate)} />
          ),
        })}
        {Field({
          name: "instrument_id",
          label: t("portafoglio.trades.instrument"),
          children: (p) => (
            <select
              {...p}
              className={control}
              value={instrumentId}
              onChange={(e) => edit(setInstrumentId)(e.target.value)}
            >
              {instruments.map((i) => (
                <option key={i.id} value={String(i.id)}>
                  {i.ticker ? `${i.name} (${i.ticker})` : i.name}
                </option>
              ))}
            </select>
          ),
        })}
        <fieldset className="flex flex-col gap-1.5 text-sm font-medium text-foreground">
          <legend className="mb-1">{t("portafoglio.trades.side")}</legend>
          <div className="flex gap-4 text-sm font-normal text-foreground">
            {(["buy", "sell"] as const).map((value) => (
              <label key={value} className="flex items-center gap-1">
                <input
                  type="radio"
                  className="size-4 accent-primary"
                  name={`${ids}-side`}
                  checked={side === value}
                  onChange={() => edit(setSide)(value)}
                />
                {t(`portafoglio.trades.${value}`)}
              </label>
            ))}
          </div>
        </fieldset>
        {Field({
          name: "account",
          label: t("portafoglio.trades.account"),
          children: (p) => (
            <select
              {...p}
              className={control}
              value={account}
              onChange={(e) => edit(setAccount)(e.target.value)}
            >
              {config.accounts.map((a) => (
                <option key={a.name} value={a.name}>
                  {a.name}
                </option>
              ))}
            </select>
          ),
        })}
        {Field({
          name: "quantity",
          label: t(bond ? "portafoglio.trades.nominal" : "portafoglio.trades.units"),
          hint: t(bond ? "portafoglio.trades.nominalHint" : "portafoglio.trades.unitsHint"),
          children: (p) => (
            <input
              {...p}
              inputMode="decimal"
              className={control}
              value={quantity}
              onChange={(e) => edit(setQuantity)(e.target.value)}
            />
          ),
        })}
        {Field({
          name: "price",
          label: t("portafoglio.trades.price"),
          hint: t(bond ? "portafoglio.price.bondHint" : "portafoglio.price.etfHint"),
          children: (p) => (
            <input
              {...p}
              inputMode="decimal"
              className={control}
              value={price}
              onChange={(e) => edit(setPrice)(e.target.value)}
            />
          ),
        })}
        {bond &&
          Field({
            name: "accrued_interest",
            label: t("portafoglio.trades.accrued"),
            hint: t(
              side === "buy"
                ? "portafoglio.trades.accruedPaidHint"
                : "portafoglio.trades.accruedReceivedHint",
            ),
            children: (p) => (
              <input
                {...p}
                inputMode="decimal"
                className={control}
                value={accrued}
                onChange={(e) => edit(setAccrued)(e.target.value)}
              />
            ),
          })}
        {Field({
          name: "fees",
          label: t("portafoglio.trades.fees"),
          hint: t("portafoglio.trades.feesHint"),
          children: (p) => (
            <input
              {...p}
              inputMode="decimal"
              className={control}
              value={fees}
              onChange={(e) => edit(setFees)(e.target.value)}
            />
          ),
        })}
        {side === "sell" &&
          Field({
            name: "taxes",
            label: t("portafoglio.trades.taxes"),
            hint: t("portafoglio.trades.taxesHint"),
            children: (p) => (
              <input
                {...p}
                inputMode="decimal"
                className={control}
                value={taxes}
                onChange={(e) => edit(setTaxes)(e.target.value)}
              />
            ),
          })}
      </div>

      {preview && (
        <section
          aria-label={t("portafoglio.trades.preview")}
          className="mt-4 rounded-control border border-border bg-muted/50 p-3 text-sm"
        >
          <p className="font-semibold">
            {t("portafoglio.trades.value", { amount: formatMoney(preview.result.value) })}
          </p>
          <p className="mt-1 text-muted-foreground">
            {t(initial ? "portafoglio.trades.willRewrite" : "portafoglio.trades.willWrite")}
          </p>
          <ul className="mt-1 list-disc pl-5">
            {preview.result.lines.map((line) => (
              <li key={line.kind}>
                {t(`portafoglio.trades.kind.${line.kind}`)}: {describeLine(line)}
                {line.exclude_from_stats && (
                  <span className="ml-1 text-xs text-muted-foreground">
                    ({t("portafoglio.trades.notInStats")})
                  </span>
                )}
              </li>
            ))}
          </ul>
        </section>
      )}

      <div className="mt-4 flex justify-end gap-2">
        <button
          type="button"
          onClick={preview ? () => setPreview(null) : onCancel}
          className={buttonVariants({ variant: "secondary" })}
        >
          {t(preview ? "portafoglio.trades.back" : "portafoglio.cancel")}
        </button>
        <button
          type="submit"
          disabled={busy || instruments.length === 0}
          className={buttonVariants()}
        >
          {t(preview ? "portafoglio.trades.confirm" : "portafoglio.trades.continue")}
        </button>
      </div>
    </form>
  );
}
