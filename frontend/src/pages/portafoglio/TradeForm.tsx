import { type FormEvent, type ReactNode, useId, useState } from "react";
import { useTranslation } from "react-i18next";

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
import { type TradeInput, type TradePreview, useLinkable } from "./useTrades";

type FieldName =
  | "date"
  | "instrument_id"
  | "side"
  | "quantity"
  | "price"
  | "accrued_interest"
  | "fees"
  | "taxes"
  | "account"
  | "linked_transaction_id";
type FormError = { field: FieldName | null; key: string };

const control = "rounded border border-gray-300 px-2 py-1 text-sm disabled:bg-gray-100";
const PLACES = 4; // quantities like 12,5 units; bond prices like 98,4512

/** An optional euro amount: empty is zero. */
function money(input: string): string | null {
  return input.trim() === "" ? "0.00" : parseAmount(input);
}

/**
 * Record a buy or sell (issue #102). "Continua" asks the backend for the lines the trade
 * writes; nothing is saved until "Conferma". A trade whose cash is already in the ledger is
 * linked to that line instead and writes none.
 */
export function TradeForm({
  config,
  instruments,
  onPreview,
  onSubmit,
  onCancel,
}: {
  config: AppConfig;
  instruments: Instrument[];
  onPreview: (input: TradeInput) => Promise<TradePreview>;
  onSubmit: (input: TradeInput) => Promise<unknown>;
  onCancel: () => void;
}) {
  const { t } = useTranslation();
  const ids = useId();

  const [date, setDate] = useState(todayRome());
  const [instrumentId, setInstrumentId] = useState(String(instruments[0]?.id ?? ""));
  const [side, setSide] = useState<"buy" | "sell">("buy");
  const [quantity, setQuantity] = useState("");
  const [price, setPrice] = useState("");
  const [accrued, setAccrued] = useState("");
  const [fees, setFees] = useState("");
  const [taxes, setTaxes] = useState("");
  const [account, setAccount] = useState(config.trade_account);
  const [alreadyInLedger, setAlreadyInLedger] = useState(false);
  const [linkedId, setLinkedId] = useState("");
  const [error, setError] = useState<FormError | null>(null);
  const [busy, setBusy] = useState(false);
  const [preview, setPreview] = useState<{ input: TradeInput; result: TradePreview } | null>(
    null,
  );

  const instrument = instruments.find((i) => String(i.id) === instrumentId);
  const bond = instrument?.asset_class === "govt_bond";
  const linkable = useLinkable(date, side, account, alreadyInLedger);
  const errorId = (field: FieldName) => `${ids}-${field}-error`;

  /** Any change sends the user back to editing: the preview no longer matches. */
  function edit<T>(set: (value: T) => void) {
    return (value: T) => {
      set(value);
      setPreview(null);
    };
  }

  function read(): TradeInput | FormError {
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
    if (alreadyInLedger && linkedId === "") {
      return { field: "linked_transaction_id", key: "error.chooseLinkedLine" };
    }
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
      linked_transaction_id: alreadyInLedger ? Number(linkedId) : null,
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
      <div className="flex flex-col gap-1 text-xs text-gray-600">
        <label htmlFor={id}>{label}</label>
        {children({ id, "aria-describedby": hasError ? errorId(field) : undefined })}
        {hasError ? (
          <span id={errorId(field)} className="text-red-700">
            {t(error.key)}
          </span>
        ) : (
          hint && <span className="text-gray-500">{hint}</span>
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
      aria-label={t("portafoglio.trades.formLabel")}
      onSubmit={(e) => void submit(e)}
      className="mb-4 rounded border border-gray-200 bg-gray-50 p-4"
    >
      <p className="mb-3 text-sm font-semibold">{t("portafoglio.trades.formLabel")}</p>
      {error?.field === null && <p className="mb-3 text-sm text-red-700">{t(error.key)}</p>}
      <div className="grid grid-cols-2 gap-3 md:grid-cols-4">
        {Field({
          name: "date",
          label: t("portafoglio.trades.date"),
          children: (p) => (
            <input
              {...p}
              type="date"
              className={control}
              value={date}
              onChange={(e) => edit(setDate)(e.target.value)}
            />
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
        <fieldset className="flex flex-col gap-1 text-xs text-gray-600">
          <legend className="mb-1">{t("portafoglio.trades.side")}</legend>
          <div className="flex gap-3 text-sm text-gray-900">
            {(["buy", "sell"] as const).map((value) => (
              <label key={value} className="flex items-center gap-1">
                <input
                  type="radio"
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

      <div className="mt-3 flex flex-col gap-2 text-sm">
        <label className="flex items-center gap-2">
          <input
            type="checkbox"
            checked={alreadyInLedger}
            onChange={(e) => edit(setAlreadyInLedger)(e.target.checked)}
          />
          {t("portafoglio.trades.alreadyInLedger")}
        </label>
        {alreadyInLedger &&
          Field({
            name: "linked_transaction_id",
            label: t("portafoglio.trades.linkedLine"),
            hint: t("portafoglio.trades.linkedHint"),
            children: (p) =>
              linkable.data && linkable.data.length === 0 ? (
                <span className="text-gray-500">{t("portafoglio.trades.noLinkable")}</span>
              ) : (
                <select
                  {...p}
                  className={control}
                  value={linkedId}
                  onChange={(e) => edit(setLinkedId)(e.target.value)}
                >
                  <option value="">{t("portafoglio.trades.chooseLine")}</option>
                  {linkable.data?.map((line) => (
                    <option key={line.id} value={String(line.id)}>
                      {describeLine(line)}
                    </option>
                  ))}
                </select>
              ),
          })}
      </div>

      {preview && (
        <section
          aria-label={t("portafoglio.trades.preview")}
          className="mt-4 rounded border border-blue-200 bg-white p-3 text-sm"
        >
          <p className="font-semibold">
            {t("portafoglio.trades.value", { amount: formatMoney(preview.result.value) })}
          </p>
          {preview.result.linked ? (
            <p className="mt-1 text-gray-700">
              {t("portafoglio.trades.willLink")} {describeLine(preview.result.linked)}
            </p>
          ) : (
            <>
              <p className="mt-1 text-gray-700">{t("portafoglio.trades.willWrite")}</p>
              <ul className="mt-1 list-disc pl-5">
                {preview.result.lines.map((line) => (
                  <li key={line.kind}>
                    {t(`portafoglio.trades.kind.${line.kind}`)}: {describeLine(line)}
                    {line.exclude_from_stats && (
                      <span className="ml-1 text-xs text-gray-500">
                        ({t("portafoglio.trades.notInStats")})
                      </span>
                    )}
                  </li>
                ))}
              </ul>
            </>
          )}
        </section>
      )}

      <div className="mt-4 flex justify-end gap-2">
        <button
          type="button"
          onClick={preview ? () => setPreview(null) : onCancel}
          className="rounded border border-gray-300 px-3 py-1 text-sm"
        >
          {t(preview ? "portafoglio.trades.back" : "portafoglio.cancel")}
        </button>
        <button
          type="submit"
          disabled={busy || instruments.length === 0}
          className="rounded bg-blue-600 px-3 py-1 text-sm text-white disabled:opacity-50"
        >
          {t(preview ? "portafoglio.trades.confirm" : "portafoglio.trades.continue")}
        </button>
      </div>
    </form>
  );
}
