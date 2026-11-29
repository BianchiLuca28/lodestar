const money = new Intl.NumberFormat("it-IT", {
  style: "currency",
  currency: "EUR",
  useGrouping: "always",
});

/** Formats a decimal string from the API (e.g. "1234.56") as Italian euros. */
export function formatMoney(amount: string): string {
  return money.format(Number(amount));
}

/** Formats an ISO date (yyyy-MM-dd) as dd/MM/yyyy without timezone shifts. */
export function formatDate(isoDate: string): string {
  const [year, month, day] = isoDate.split("-");
  return `${day}/${month}/${year}`;
}

export type Direction = "expense" | "income" | "transfer";

/** Money with a sign from the direction: −expense, +income, unsigned transfer. */
export function formatSignedMoney(amount: string, direction: Direction): string {
  const value = formatMoney(amount);
  if (direction === "expense") return `−${value}`;
  if (direction === "income") return `+${value}`;
  return value;
}

/**
 * Reads an amount typed the Italian way ("1.234,56", "12,5") or with a dot ("12.5"),
 * and returns it in API format with two decimals ("1234.56"), or null if unreadable.
 */
export function parseAmount(input: string): string | null {
  let text = input.trim();
  if (text.includes(",")) text = text.replace(/\./g, "").replace(",", ".");
  if (!/^\d+(\.\d{1,2})?$/.test(text)) return null;
  const [units, cents = ""] = text.split(".");
  return `${String(Number(units))}.${cents.padEnd(2, "0")}`;
}

/** An API amount ("12.50") as the user would type it ("12,50"). */
export function amountForInput(amount: string): string {
  return amount.replace(".", ",");
}

const romeDay = new Intl.DateTimeFormat("en-CA", {
  timeZone: "Europe/Rome",
  year: "numeric",
  month: "2-digit",
  day: "2-digit",
});

/** Today's date in Rome as yyyy-MM-dd. */
export function todayRome(now: Date = new Date()): string {
  return romeDay.format(now);
}

const percent = new Intl.NumberFormat("it-IT", {
  style: "percent",
  minimumFractionDigits: 1,
  maximumFractionDigits: 1,
});

/** Formats a fraction from the API (e.g. "0.4815") as an Italian percentage ("48,2%"). */
export function formatPercent(fraction: string): string {
  return percent.format(Number(fraction));
}

/**
 * A percentage typed the Italian way ("2,5") as an exact API fraction ("0.025"), or null.
 * Done on the digits, not with floats, so 2,5% never becomes 0.025000000000000001.
 */
export function percentToFraction(input: string): string | null {
  const text = input.trim().replace(",", ".");
  if (!/^\d+(\.\d+)?$/.test(text)) return null;
  const [units = "", decimals = ""] = text.split(".");
  const digits = (units.padStart(3, "0") + decimals).replace(/0+$/, "");
  const point = units.padStart(3, "0").length - 2;
  const whole = digits.slice(0, point).replace(/^0+(?=\d)/, "");
  const rest = digits.slice(point);
  return rest ? `${whole}.${rest}` : whole;
}

/** An API fraction ("0.025") as a percentage for an input ("2,5"). */
export function fractionToPercent(fraction: string): string {
  const [units = "0", decimals = ""] = fraction.split(".");
  const digits = units + decimals.padEnd(2, "0");
  const point = units.length + 2;
  const whole = digits.slice(0, point).replace(/^0+(?=\d)/, "");
  const rest = digits.slice(point).replace(/0+$/, "");
  return rest ? `${whole},${rest}` : whole;
}

/** "15/05, 15/11" → ["05-15", "11-15"] for the API; null when a part is not day/month. */
export function parseCouponDates(input: string): string[] | null {
  const parts = input
    .split(",")
    .map((p) => p.trim())
    .filter(Boolean);
  const days: string[] = [];
  for (const part of parts) {
    const match = /^(\d{1,2})\/(\d{1,2})$/.exec(part);
    if (!match) return null;
    days.push(`${(match[2] ?? "").padStart(2, "0")}-${(match[1] ?? "").padStart(2, "0")}`);
  }
  return days;
}

/** ["05-15", "11-15"] → "15/05, 15/11". */
export function formatCouponDates(days: string[]): string {
  return days
    .map((day) => {
      const [month, date] = day.split("-");
      return `${date ?? ""}/${month ?? ""}`;
    })
    .join(", ");
}

const monthName = new Intl.DateTimeFormat("it-IT", {
  month: "long",
  year: "numeric",
  timeZone: "UTC",
});

/** Names a month from the API (yyyy-MM) in Italian ("marzo 2026"). */
export function formatMonth(month: string): string {
  const [year, number] = month.split("-").map(Number);
  return monthName.format(new Date(Date.UTC(year ?? 1970, (number ?? 1) - 1, 1)));
}
