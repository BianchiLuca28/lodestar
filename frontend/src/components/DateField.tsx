import { useEffect, useRef, useState } from "react";
import { DayPicker } from "react-day-picker";
import { it as italian } from "react-day-picker/locale";
import { useTranslation } from "react-i18next";
import "react-day-picker/style.css";

import { CalendarDays } from "lucide-react";

import { Button } from "@/components/ui/button";
import { control } from "@/components/ui/variants";
import { formatDate, parseItalianDate, todayRome } from "@/lib/format";
import { cn } from "@/lib/utils";

/** A calendar day (local midnight, as the picker gives it) as yyyy-MM-dd. */
function isoOf(day: Date): string {
  const pad = (n: number) => String(n).padStart(2, "0");
  return `${String(day.getFullYear())}-${pad(day.getMonth() + 1)}-${pad(day.getDate())}`;
}

/** yyyy-MM-dd as a local-midnight day for the picker. */
function dayOf(iso: string): Date {
  const [year = 1970, month = 1, day = 1] = iso.split("-").map(Number);
  return new Date(year, month - 1, day);
}

/**
 * A date typed or picked the Italian way, whatever the browser's language (issue #112):
 * shown and typed as dd/mm/yyyy (also 14/3/26), with a calendar in Italian.
 *
 * `value` is the ISO date (yyyy-MM-dd) or "". `onChange` hands back the ISO date, "" when the
 * field is emptied, or null while the text is not a readable date, so the owning form can show
 * its error under the field instead of sending it.
 */
export function DateField({
  value,
  onChange,
  onBlur,
  id,
  disabled,
  "aria-describedby": describedBy,
}: {
  value: string;
  onChange: (iso: string | null) => void;
  onBlur?: () => void; // when the user leaves the typed text
  id?: string;
  disabled?: boolean;
  "aria-describedby"?: string;
}) {
  const { t } = useTranslation();
  const [text, setText] = useState(value ? formatDate(value) : "");
  const [open, setOpen] = useState(false);
  const box = useRef<HTMLDivElement>(null);

  // A new date from outside (a prefill, a reset) replaces the text, unless the text already
  // says it. An empty value leaves text the user is still typing (or got wrong) alone, and
  // clears only a readable date. Adjusted while rendering, as React recommends for state
  // derived from a prop.
  const [seen, setSeen] = useState(value);
  if (value !== seen) {
    setSeen(value);
    const typed = parseItalianDate(text);
    if (value === "") setText(typed === null ? text : "");
    else if (typed !== value) setText(formatDate(value));
  }

  // A click outside closes the calendar.
  useEffect(() => {
    if (!open) return;
    const close = (event: MouseEvent) => {
      if (box.current && !box.current.contains(event.target as Node)) setOpen(false);
    };
    document.addEventListener("mousedown", close);
    return () => document.removeEventListener("mousedown", close);
  }, [open]);

  function type(next: string) {
    setText(next);
    onChange(next.trim() === "" ? "" : parseItalianDate(next));
  }

  function tidy() {
    const iso = parseItalianDate(text);
    if (iso) setText(formatDate(iso));
    onBlur?.();
  }

  function pick(day: Date | undefined) {
    if (!day) return;
    const iso = isoOf(day);
    setText(formatDate(iso));
    onChange(iso);
    setOpen(false);
  }

  const selected = parseItalianDate(text) ?? (value || null);
  return (
    <div ref={box} className="relative flex items-center gap-1">
      <input
        id={id}
        aria-describedby={describedBy}
        inputMode="numeric"
        placeholder={t("dateField.placeholder")}
        autoComplete="off"
        disabled={disabled}
        className={cn(control, "h-9 w-32")}
        value={text}
        onChange={(e) => type(e.target.value)}
        onBlur={tidy}
      />
      <Button
        variant="secondary"
        size="icon"
        aria-label={t("dateField.pick")}
        aria-expanded={open}
        disabled={disabled}
        onClick={() => setOpen((o) => !o)}
      >
        <CalendarDays size={16} aria-hidden="true" />
      </Button>
      {open && (
        <div
          role="dialog"
          aria-label={t("dateField.calendar")}
          onKeyDown={(e) => {
            if (e.key !== "Escape") return;
            e.stopPropagation(); // closes the calendar, not the dialog around the field
            setOpen(false);
          }}
          className="absolute top-full left-0 z-20 mt-1 rounded-card border border-border bg-card p-2 text-sm text-card-foreground shadow-lg"
        >
          <DayPicker
            mode="single"
            locale={italian}
            selected={selected ? dayOf(selected) : undefined}
            defaultMonth={dayOf(selected ?? todayRome())}
            onSelect={pick}
            autoFocus
          />
        </div>
      )}
    </div>
  );
}
