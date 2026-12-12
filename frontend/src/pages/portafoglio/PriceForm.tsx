import { type FormEvent, useId, useState } from "react";
import { useTranslation } from "react-i18next";

import { buttonVariants, control as sharedControl } from "@/components/ui/variants";
import { cn } from "@/lib/utils";

import { DateField } from "@/components/DateField";
import { parseDecimal, todayRome } from "@/lib/format";
import { ApiError } from "@/pages/movimenti/useTransactions";

import type { Instrument, PriceInput } from "./useInstruments";

type FormError = { field: "date" | "price" | null; key: string };

const control = cn(sharedControl, "h-9");
const PLACES = 4; // bond prices like 98,4512

/** A price typed by hand for one instrument (issue #98); it wins over a fetched one. */
export function PriceForm({
  instrument,
  onSubmit,
  onCancel,
}: {
  instrument: Instrument;
  onSubmit: (price: PriceInput) => Promise<unknown>;
  onCancel: () => void;
}) {
  const { t } = useTranslation();
  const ids = useId();
  const [date, setDate] = useState<string | null>(todayRome());
  const [price, setPrice] = useState("");
  const [error, setError] = useState<FormError | null>(null);
  const [saving, setSaving] = useState(false);
  const bond = instrument.asset_class === "govt_bond";

  async function submit(event: FormEvent) {
    event.preventDefault();
    if (!date) {
      setError({ field: "date", key: "error.invalidDate" });
      return;
    }
    const parsed = parseDecimal(price, PLACES);
    if (parsed === null) {
      setError({ field: "price", key: "error.invalidPrice" });
      return;
    }
    setError(null);
    setSaving(true);
    try {
      await onSubmit({ date, price: parsed });
    } catch (err) {
      if (err instanceof ApiError) {
        setError({ field: err.field as FormError["field"], key: err.key });
      } else setError({ field: null, key: "portafoglio.form.genericError" });
    } finally {
      setSaving(false);
    }
  }

  const describe = (field: "date" | "price") =>
    error?.field === field ? `${ids}-${field}-error` : undefined;

  return (
    <form
      aria-label={t("portafoglio.price.formLabel", { name: instrument.name })}
      onSubmit={(e) => void submit(e)}
    >
      {error?.field === null && <p className="mb-3 text-sm text-danger">{t(error.key)}</p>}
      <div className="flex flex-wrap items-start gap-3">
        <div className="flex flex-col gap-1.5 text-sm font-medium text-foreground">
          <label htmlFor={`${ids}-date`}>{t("portafoglio.price.date")}</label>
          <DateField
            id={`${ids}-date`}
            value={date ?? ""}
            aria-describedby={describe("date")}
            onChange={setDate}
          />
          {error?.field === "date" && (
            <span id={`${ids}-date-error`} className="text-xs font-normal text-danger">
              {t(error.key)}
            </span>
          )}
        </div>
        <div className="flex flex-col gap-1.5 text-sm font-medium text-foreground">
          <label htmlFor={`${ids}-price`}>{t("portafoglio.price.price")}</label>
          <input
            id={`${ids}-price`}
            inputMode="decimal"
            className={control}
            value={price}
            aria-describedby={describe("price")}
            onChange={(e) => setPrice(e.target.value)}
          />
          {error?.field === "price" ? (
            <span id={`${ids}-price-error`} className="text-xs font-normal text-danger">
              {t(error.key)}
            </span>
          ) : (
            <span className="text-xs font-normal text-muted-foreground">
              {t(bond ? "portafoglio.price.bondHint" : "portafoglio.price.etfHint")}
            </span>
          )}
        </div>
      </div>
      <div className="mt-4 flex justify-end gap-2">
        <button
          type="button"
          onClick={onCancel}
          className={buttonVariants({ variant: "secondary" })}
        >
          {t("portafoglio.cancel")}
        </button>
        <button
          type="submit"
          disabled={saving}
          className={buttonVariants()}
        >
          {t("portafoglio.save")}
        </button>
      </div>
    </form>
  );
}
