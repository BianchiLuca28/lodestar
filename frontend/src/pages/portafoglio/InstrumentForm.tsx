import { type FormEvent, type ReactNode, useId, useState } from "react";
import { useTranslation } from "react-i18next";

import { DateField } from "@/components/DateField";
import {
  formatCouponDates,
  fractionToPercent,
  parseCouponDates,
  percentToFraction,
} from "@/lib/format";
import { ApiError, type AppConfig } from "@/pages/movimenti/useTransactions";

import {
  ASSET_CLASSES,
  type AssetClass,
  COUPON_KINDS,
  type CouponKind,
  type Instrument,
  type InstrumentInput,
  PRICE_PROVIDERS,
  type PriceProvider,
} from "./useInstruments";

type FieldName =
  | "ticker"
  | "isin"
  | "name"
  | "asset_class"
  | "bucket"
  | "price_provider"
  | "price_symbol"
  | "maturity"
  | "coupon_kind"
  | "coupon_rate"
  | "coupon_dates"
  | "coupon_steps";
type FormError = { field: FieldName | null; key: string };

const control = "rounded border border-gray-300 px-2 py-1 text-sm disabled:bg-gray-100";

/** A step-up row as typed: an ISO date ("" empty, null unreadable) and a percentage ("2,5"). */
type StepRow = { start: string | null; rate: string };
const emptyStep = (): StepRow => ({ start: "", rate: "" });

/**
 * Add or edit an instrument (issues #97, #111). The ISIN and the type are fixed once it
 * exists; maturity and coupon appear for government bonds only, the symbol for yfinance only.
 * The coupon kind decides the rest: a rate and dates (fixed), nothing (zero), dates and one
 * row per step (step-up), or nothing yet (to complete).
 */
export function InstrumentForm({
  config,
  initial,
  onSubmit,
  onCancel,
}: {
  config: AppConfig;
  initial?: Instrument;
  onSubmit: (input: InstrumentInput) => Promise<unknown>;
  onCancel: () => void;
}) {
  const { t } = useTranslation();
  const ids = useId();

  const [name, setName] = useState(initial?.name ?? "");
  const [ticker, setTicker] = useState(initial?.ticker ?? "");
  const [isin, setIsin] = useState(initial?.isin ?? "");
  const [assetClass, setAssetClass] = useState<AssetClass>(initial?.asset_class ?? "equity_etf");
  const [bucket, setBucket] = useState(initial?.bucket ?? config.buckets[0]?.id ?? "");
  const [provider, setProvider] = useState<PriceProvider>(initial?.price_provider ?? "manual");
  const [symbol, setSymbol] = useState(initial?.price_symbol ?? "");
  const [maturity, setMaturity] = useState<string | null>(initial?.maturity ?? "");
  const [couponRate, setCouponRate] = useState(
    initial?.coupon_rate ? fractionToPercent(initial.coupon_rate) : "",
  );
  const [couponDates, setCouponDates] = useState(formatCouponDates(initial?.coupon_dates ?? []));
  const [couponKind, setCouponKind] = useState<CouponKind | "">(initial?.coupon_kind ?? "");
  const [steps, setSteps] = useState<StepRow[]>(
    (initial?.coupon_steps ?? []).map((step) => ({
      start: step.start,
      rate: fractionToPercent(step.rate),
    })),
  );
  const [error, setError] = useState<FormError | null>(null);
  const [saving, setSaving] = useState(false);

  const bond = assetClass === "govt_bond";
  const kind = bond && couponKind ? couponKind : null;
  const errorId = (field: FieldName) => `${ids}-${field}-error`;

  function chooseKind(value: CouponKind | "") {
    setCouponKind(value);
    if (value === "step_up" && steps.length === 0) setSteps([emptyStep(), emptyStep()]);
  }

  function editStep(index: number, change: Partial<StepRow>) {
    setSteps((rows) => rows.map((row, i) => (i === index ? { ...row, ...change } : row)));
  }

  /** The typed steps for the API; empty rows are skipped, half-filled ones are an error. */
  function readSteps(): { start: string; rate: string }[] | null {
    const read: { start: string; rate: string }[] = [];
    for (const row of steps) {
      if (row.start === "" && !row.rate.trim()) continue;
      const rate = percentToFraction(row.rate);
      if (!row.start || rate === null) return null;
      read.push({ start: row.start, rate });
    }
    return read;
  }

  async function submit(event: FormEvent) {
    event.preventDefault();
    if (bond && maturity === null) {
      setError({ field: "maturity", key: "error.invalidDate" });
      return;
    }
    const rate = kind === "fixed" && couponRate.trim() ? percentToFraction(couponRate) : null;
    if (kind === "fixed" && couponRate.trim() && rate === null) {
      setError({ field: "coupon_rate", key: "error.invalidCouponRate" });
      return;
    }
    const days = kind === "fixed" || kind === "step_up" ? parseCouponDates(couponDates) : [];
    if (days === null) {
      setError({ field: "coupon_dates", key: "error.couponDatesFormat" });
      return;
    }
    const stepsRead = kind === "step_up" ? readSteps() : [];
    if (stepsRead === null) {
      setError({ field: "coupon_steps", key: "error.incompleteStep" });
      return;
    }
    setError(null);
    setSaving(true);
    try {
      await onSubmit({
        ticker: ticker.trim() || null,
        isin,
        name,
        asset_class: assetClass,
        bucket,
        price_provider: provider,
        price_symbol: provider === "yfinance" ? symbol.trim() || null : null,
        maturity: bond ? maturity || null : null,
        coupon_kind: kind,
        coupon_rate: rate,
        coupon_dates: days,
        coupon_steps: stepsRead,
      });
    } catch (err) {
      if (err instanceof ApiError) setError({ field: err.field as FieldName | null, key: err.key });
      else setError({ field: null, key: "portafoglio.form.genericError" });
    } finally {
      setSaving(false);
    }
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

  return (
    <form
      aria-label={t("portafoglio.formLabel")}
      onSubmit={(e) => void submit(e)}
      className="mb-4 rounded border border-gray-200 bg-gray-50 p-4"
    >
      {error?.field === null && <p className="mb-3 text-sm text-red-700">{t(error.key)}</p>}
      <div className="grid grid-cols-2 gap-3 md:grid-cols-4">
        {Field({
          name: "name",
          label: t("portafoglio.form.name"),
          children: (p) => (
            <input {...p} className={control} value={name} onChange={(e) => setName(e.target.value)} />
          ),
        })}
        {Field({
          name: "ticker",
          label: t("portafoglio.form.ticker"),
          children: (p) => (
            <input
              {...p}
              className={control}
              value={ticker}
              onChange={(e) => setTicker(e.target.value)}
            />
          ),
        })}
        {Field({
          name: "isin",
          label: t("portafoglio.form.isin"),
          children: (p) => (
            <input
              {...p}
              className={control}
              value={isin}
              disabled={initial !== undefined}
              onChange={(e) => setIsin(e.target.value)}
            />
          ),
        })}
        {Field({
          name: "asset_class",
          label: t("portafoglio.form.assetClass"),
          children: (p) => (
            <select
              {...p}
              className={control}
              value={assetClass}
              disabled={initial !== undefined}
              onChange={(e) => setAssetClass(e.target.value as AssetClass)}
            >
              {ASSET_CLASSES.map((c) => (
                <option key={c} value={c}>
                  {t(`portafoglio.assetClass.${c}`)}
                </option>
              ))}
            </select>
          ),
        })}
        {Field({
          name: "bucket",
          label: t("portafoglio.form.bucket"),
          children: (p) => (
            <select
              {...p}
              className={control}
              value={bucket}
              onChange={(e) => setBucket(e.target.value)}
            >
              {config.buckets.map((b) => (
                <option key={b.id} value={b.id}>
                  {b.id} · {b.name}
                </option>
              ))}
            </select>
          ),
        })}
        {Field({
          name: "price_provider",
          label: t("portafoglio.form.priceProvider"),
          children: (p) => (
            <select
              {...p}
              className={control}
              value={provider}
              onChange={(e) => setProvider(e.target.value as PriceProvider)}
            >
              {PRICE_PROVIDERS.map((source) => (
                <option key={source} value={source}>
                  {t(`portafoglio.priceProvider.${source}`)}
                </option>
              ))}
            </select>
          ),
        })}
        {provider === "yfinance" &&
          Field({
            name: "price_symbol",
            label: t("portafoglio.form.priceSymbol"),
            hint: t("portafoglio.form.priceSymbolHint"),
            children: (p) => (
              <input
                {...p}
                className={control}
                value={symbol}
                onChange={(e) => setSymbol(e.target.value)}
              />
            ),
          })}
      </div>

      {bond && (
        <fieldset className="mt-3 grid grid-cols-2 gap-3 md:grid-cols-4">
          <legend className="mb-1 text-xs font-semibold text-gray-700">
            {t("portafoglio.form.bondDetails")}
          </legend>
          {Field({
            name: "maturity",
            label: t("portafoglio.form.maturity"),
            children: (p) => (
              <DateField {...p} value={maturity ?? ""} onChange={setMaturity} />
            ),
          })}
          {Field({
            name: "coupon_kind",
            label: t("portafoglio.form.couponKind"),
            hint: couponKind === "" ? t("portafoglio.form.couponKindHint") : undefined,
            children: (p) => (
              <select
                {...p}
                className={control}
                value={couponKind}
                onChange={(e) => chooseKind(e.target.value as CouponKind | "")}
              >
                <option value="">{t("portafoglio.couponKind.none")}</option>
                {COUPON_KINDS.map((value) => (
                  <option key={value} value={value}>
                    {t(`portafoglio.couponKind.${value}`)}
                  </option>
                ))}
              </select>
            ),
          })}
          {couponKind === "fixed" &&
            Field({
              name: "coupon_rate",
              label: t("portafoglio.form.couponRate"),
              children: (p) => (
                <input
                  {...p}
                  inputMode="decimal"
                  className={control}
                  value={couponRate}
                  onChange={(e) => setCouponRate(e.target.value)}
                />
              ),
            })}
          {(couponKind === "fixed" || couponKind === "step_up") &&
            Field({
              name: "coupon_dates",
              label: t("portafoglio.form.couponDates"),
              hint: t("portafoglio.form.couponDatesHint"),
              children: (p) => (
                <input
                  {...p}
                  className={control}
                  value={couponDates}
                  onChange={(e) => setCouponDates(e.target.value)}
                />
              ),
            })}
        </fieldset>
      )}

      {bond && couponKind === "step_up" && (
        <fieldset
          className="mt-3 flex flex-col gap-2 text-xs text-gray-600"
          aria-describedby={error?.field === "coupon_steps" ? errorId("coupon_steps") : undefined}
        >
          <legend className="mb-1 font-semibold text-gray-700">
            {t("portafoglio.form.steps")}
          </legend>
          <p className="text-gray-500">{t("portafoglio.form.stepsHint")}</p>
          {steps.map((row, index) => {
            const n = index + 1;
            return (
              <div key={index} className="flex flex-wrap items-end gap-3">
                <div className="flex flex-col gap-1">
                  <label htmlFor={`${ids}-step-${String(n)}`}>
                    {t("portafoglio.form.stepStart", { n })}
                  </label>
                  <DateField
                    id={`${ids}-step-${String(n)}`}
                    value={row.start ?? ""}
                    onChange={(iso) => editStep(index, { start: iso })}
                  />
                </div>
                <label className="flex flex-col gap-1">
                  {t("portafoglio.form.stepRate", { n })}
                  <input
                    inputMode="decimal"
                    className={control}
                    value={row.rate}
                    onChange={(e) => editStep(index, { rate: e.target.value })}
                  />
                </label>
                <button
                  type="button"
                  aria-label={t("portafoglio.form.removeStep", { n })}
                  onClick={() => setSteps((rows) => rows.filter((_, i) => i !== index))}
                  className="rounded border border-gray-300 px-2 py-1 text-sm"
                >
                  {t("portafoglio.form.remove")}
                </button>
              </div>
            );
          })}
          {error?.field === "coupon_steps" && (
            <span id={errorId("coupon_steps")} className="text-red-700">
              {t(error.key)}
            </span>
          )}
          <div>
            <button
              type="button"
              onClick={() => setSteps((rows) => [...rows, emptyStep()])}
              className="rounded border border-gray-300 px-2 py-1 text-sm"
            >
              {t("portafoglio.form.addStep")}
            </button>
          </div>
        </fieldset>
      )}

      <div className="mt-4 flex justify-end gap-2">
        <button
          type="button"
          onClick={onCancel}
          className="rounded border border-gray-300 px-3 py-1 text-sm"
        >
          {t("portafoglio.cancel")}
        </button>
        <button
          type="submit"
          disabled={saving}
          className="rounded bg-blue-600 px-3 py-1 text-sm text-white disabled:opacity-50"
        >
          {t("portafoglio.save")}
        </button>
      </div>
    </form>
  );
}
