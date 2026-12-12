import { formatDate, formatMoney, formatMonth } from "@/lib/format";

type Item = { dataKey?: string | number; name?: string | number; value?: number | string; color?: string };

/** A month ("2026-10") or a day ("2026-10-27") the Italian way; anything else as it is. */
function italianLabel(label: unknown): string {
  const text = String(label ?? "");
  if (/^\d{4}-\d{2}$/.test(text)) return formatMonth(text);
  if (/^\d{4}-\d{2}-\d{2}$/.test(text)) return formatDate(text);
  return text;
}

const money = (value: number | string) => formatMoney(Number(value).toFixed(2));

/**
 * The tooltip of every chart, in the card's style: the label as an Italian date or month, then
 * each series with its colour, name and value (money unless `formatValue` says otherwise). Pass it
 * as `<Tooltip content={<ChartTooltip names={…} />} />`; Recharts fills in the rest.
 */
export function ChartTooltip({
  active,
  payload,
  label,
  names = {},
  formatValue = money,
  formatLabel = italianLabel,
}: {
  active?: boolean;
  payload?: readonly Item[];
  label?: unknown;
  names?: Record<string, string>;
  formatValue?: (value: number | string, key: string) => string;
  formatLabel?: (label: unknown) => string;
}) {
  if (!active || !payload || payload.length === 0) return null;
  return (
    <div className="rounded-control border border-border bg-card px-3 py-2 text-xs text-card-foreground shadow-lg">
      <p className="mb-1 font-medium">{formatLabel(label)}</p>
      <ul className="space-y-0.5">
        {payload.map((item) => {
          const key = String(item.dataKey ?? item.name ?? "");
          return (
            <li key={key} className="flex items-center gap-2">
              <span aria-hidden="true" className="size-2 rounded-full" style={{ background: item.color }} />
              <span className="text-muted-foreground">{names[key] ?? String(item.name ?? key)}</span>
              <span className="ml-auto pl-3 font-medium tabular-nums">{formatValue(item.value ?? 0, key)}</span>
            </li>
          );
        })}
      </ul>
    </div>
  );
}
