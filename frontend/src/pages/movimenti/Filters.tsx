import { useEffect, useId, useState } from "react";
import { useTranslation } from "react-i18next";

import { DateField } from "@/components/DateField";

import type { AppConfig } from "./useTransactions";

export type FilterKey = "date_from" | "date_to" | "account" | "category" | "tag" | "q";
export type FilterValues = Partial<Record<FilterKey, string>>;

const TYPING_DELAY_MS = 300;

const field = "flex flex-col gap-1 text-xs text-gray-600";
const control = "rounded border border-gray-300 px-2 py-1 text-sm text-gray-900";

/**
 * A text input that reports its value after typing pauses.
 *
 * It is never re-mounted, so the cursor stays while the search is applied. The text follows
 * `value` only when it changes from outside (Azzera filtri, the browser's back button), not
 * when it is the value this input just reported.
 */
function DebouncedInput({
  label,
  value,
  onCommit,
}: {
  label: string;
  value: string;
  onCommit: (value: string) => void;
}) {
  const id = useId();
  const [draft, setDraft] = useState(value);
  const [seen, setSeen] = useState(value);
  const [reported, setReported] = useState(value);
  if (value !== seen) {
    setSeen(value);
    if (value !== reported) setDraft(value); // changed from outside
  }
  useEffect(() => {
    if (draft === value) return;
    const timer = setTimeout(() => {
      setReported(draft);
      onCommit(draft);
    }, TYPING_DELAY_MS);
    return () => clearTimeout(timer);
  }, [draft, value, onCommit]);
  return (
    <label htmlFor={id} className={field}>
      {label}
      <input
        id={id}
        type="search"
        className={control}
        value={draft}
        onChange={(e) => setDraft(e.target.value)}
      />
    </label>
  );
}

/**
 * A date bound of the filters, typed dd/mm/yyyy (#112). A readable date (or an emptied field)
 * filters at once; an unreadable one is shown as such once the user leaves the field, and the
 * filter keeps its last date.
 */
function DateFilter({
  label,
  value,
  onCommit,
}: {
  label: string;
  value: string;
  onCommit: (value: string) => void;
}) {
  const { t } = useTranslation();
  const id = useId();
  const [unreadable, setUnreadable] = useState(false);
  const [left, setLeft] = useState(false);
  return (
    <div className={field}>
      <label htmlFor={id}>{label}</label>
      <DateField
        id={id}
        aria-describedby={unreadable && left ? `${id}-error` : undefined}
        value={value}
        onBlur={() => setLeft(true)}
        onChange={(iso) => {
          setLeft(false);
          setUnreadable(iso === null);
          if (iso !== null && iso !== value) onCommit(iso);
        }}
      />
      {unreadable && left && (
        <span id={`${id}-error`} className="text-red-700">
          {t("error.invalidDate")}
        </span>
      )}
    </div>
  );
}

export function Filters({
  values,
  config,
  onChange,
  onClear,
}: {
  values: FilterValues;
  config: AppConfig | undefined;
  onChange: (key: FilterKey, value: string) => void;
  onClear: () => void;
}) {
  const { t } = useTranslation();
  const ids = { account: useId(), category: useId() };

  return (
    <div className="mb-4 flex flex-wrap items-end gap-3">
      <DateFilter
        label={t("movimenti.filters.dateFrom")}
        value={values.date_from ?? ""}
        onCommit={(value) => onChange("date_from", value)}
      />
      <DateFilter
        label={t("movimenti.filters.dateTo")}
        value={values.date_to ?? ""}
        onCommit={(value) => onChange("date_to", value)}
      />
      <label htmlFor={ids.account} className={field}>
        {t("movimenti.filters.account")}
        <select
          id={ids.account}
          className={control}
          value={values.account ?? ""}
          onChange={(e) => onChange("account", e.target.value)}
        >
          <option value="">{t("movimenti.filters.any")}</option>
          {config?.accounts.map((a) => (
            <option key={a.name} value={a.name}>
              {a.name}
            </option>
          ))}
        </select>
      </label>
      <label htmlFor={ids.category} className={field}>
        {t("movimenti.filters.category")}
        <select
          id={ids.category}
          className={control}
          value={values.category ?? ""}
          onChange={(e) => onChange("category", e.target.value)}
        >
          <option value="">{t("movimenti.filters.any")}</option>
          {config?.categories.map((c) => (
            <option key={c.name} value={c.name}>
              {c.name}
            </option>
          ))}
        </select>
      </label>
      <DebouncedInput
        label={t("movimenti.filters.tag")}
        value={values.tag ?? ""}
        onCommit={(v) => onChange("tag", v)}
      />
      <DebouncedInput
        label={t("movimenti.filters.search")}
        value={values.q ?? ""}
        onCommit={(v) => onChange("q", v)}
      />
      <button type="button" className="text-sm text-blue-700 underline" onClick={onClear}>
        {t("movimenti.filters.clear")}
      </button>
    </div>
  );
}
