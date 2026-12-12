import { useId } from "react";
import { ChevronLeft, ChevronRight } from "lucide-react";
import { useTranslation } from "react-i18next";

import { Button } from "@/components/ui/button";
import { Select } from "@/components/ui/form";

const monthName = new Intl.DateTimeFormat("it-IT", { month: "long", timeZone: "UTC" });
const MONTHS = Array.from({ length: 12 }, (_, i) => ({
  value: String(i + 1).padStart(2, "0"),
  name: monthName.format(new Date(Date.UTC(2026, i, 1))),
}));
const FIRST_YEAR = 2015; // the Sheet's history starts after it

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
      className="flex items-center gap-2 text-sm text-muted-foreground"
    >
      <span id={`${ids}-label`}>{t("panoramica.month")}</span>
      <Button
        variant="secondary"
        size="icon"
        aria-label={t("panoramica.previousMonth")}
        onClick={() => onChange(shift(month, -1))}
      >
        <ChevronLeft size={16} aria-hidden="true" />
      </Button>
      <Select
        aria-label={t("panoramica.monthName")}
        className="w-36"
        value={number}
        onChange={(e) => onChange(`${year}-${e.target.value}`)}
      >
        {MONTHS.map((m) => (
          <option key={m.value} value={m.value}>
            {m.name}
          </option>
        ))}
      </Select>
      <Select
        aria-label={t("panoramica.year")}
        className="w-24"
        value={year}
        onChange={(e) => onChange(`${e.target.value}-${number}`)}
      >
        {years.map((y) => (
          <option key={y} value={y}>
            {y}
          </option>
        ))}
      </Select>
      <Button
        variant="secondary"
        size="icon"
        aria-label={t("panoramica.nextMonth")}
        onClick={() => onChange(shift(month, 1))}
      >
        <ChevronRight size={16} aria-hidden="true" />
      </Button>
    </div>
  );
}
