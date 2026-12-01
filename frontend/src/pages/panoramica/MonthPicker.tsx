import { useId } from "react";
import { useTranslation } from "react-i18next";

const monthName = new Intl.DateTimeFormat("it-IT", { month: "long", timeZone: "UTC" });
const MONTHS = Array.from({ length: 12 }, (_, i) => ({
  value: String(i + 1).padStart(2, "0"),
  name: monthName.format(new Date(Date.UTC(2026, i, 1))),
}));
const FIRST_YEAR = 2015; // the Sheet's history starts after it

const control = "rounded border border-gray-300 px-2 py-1 text-sm text-gray-900";

/** yyyy-MM moved by `delta` months. */
function shift(month: string, delta: number): string {
  const [year = 1970, number = 1] = month.split("-").map(Number);
  const index = year * 12 + (number - 1) + delta;
  return `${String(Math.floor(index / 12))}-${String((index % 12) + 1).padStart(2, "0")}`;
}

/**
 * Panoramica's month (issue #112): month names in Italian whatever the browser's language,
 * with arrows for the month before and after. `month` and `onChange` use yyyy-MM.
 */
export function MonthPicker({
  month,
  lastYear,
  onChange,
}: {
  month: string;
  lastYear: number;
  onChange: (month: string) => void;
}) {
  const { t } = useTranslation();
  const ids = useId();
  const [year = "", number = ""] = month.split("-");
  const years = Array.from(
    { length: Math.max(lastYear, Number(year)) - FIRST_YEAR + 1 },
    (_, i) => String(FIRST_YEAR + i),
  );

  return (
    <div
      role="group"
      aria-labelledby={`${ids}-label`}
      className="flex items-center gap-2 text-sm text-gray-600"
    >
      <span id={`${ids}-label`}>{t("panoramica.month")}</span>
      <button
        type="button"
        aria-label={t("panoramica.previousMonth")}
        onClick={() => onChange(shift(month, -1))}
        className="rounded border border-gray-300 px-2 py-1"
      >
        <span aria-hidden="true">‹</span>
      </button>
      <select
        aria-label={t("panoramica.monthName")}
        className={control}
        value={number}
        onChange={(e) => onChange(`${year}-${e.target.value}`)}
      >
        {MONTHS.map((m) => (
          <option key={m.value} value={m.value}>
            {m.name}
          </option>
        ))}
      </select>
      <select
        aria-label={t("panoramica.year")}
        className={control}
        value={year}
        onChange={(e) => onChange(`${e.target.value}-${number}`)}
      >
        {years.map((y) => (
          <option key={y} value={y}>
            {y}
          </option>
        ))}
      </select>
      <button
        type="button"
        aria-label={t("panoramica.nextMonth")}
        onClick={() => onChange(shift(month, 1))}
        className="rounded border border-gray-300 px-2 py-1"
      >
        <span aria-hidden="true">›</span>
      </button>
    </div>
  );
}
