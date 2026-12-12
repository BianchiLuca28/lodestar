import { Download } from "lucide-react";
import { useTranslation } from "react-i18next";

import { buttonVariants } from "@/components/ui/variants";

import type { FilterValues } from "./Filters";
import type { SortState } from "./useTransactions";

const FORMATS = [
  { format: "csv", labelKey: "movimenti.export.csv" },
  { format: "xlsx", labelKey: "movimenti.export.xlsx" },
] as const;

function exportUrl(format: string, filters: FilterValues, sort: SortState | null): string {
  const params = new URLSearchParams({ format });
  for (const [key, value] of Object.entries(filters)) {
    if (value) params.set(key, value);
  }
  if (sort) {
    params.set("sort", sort.key);
    params.set("order", sort.order);
  }
  return `/api/transactions/export?${params.toString()}`;
}

/**
 * Download links for the ledger with the current filters and the order the user chose (none:
 * the export's own oldest-first order); the browser does the download.
 */
export function ExportMenu({ filters, sort }: { filters: FilterValues; sort: SortState | null }) {
  const { t } = useTranslation();
  return (
    <div className="flex items-center gap-2 text-sm">
      <span className="text-muted-foreground">{t("movimenti.export.label")}</span>
      {FORMATS.map(({ format, labelKey }) => (
        <a
          key={format}
          href={exportUrl(format, filters, sort)}
          download
          className={buttonVariants({ variant: "secondary", size: "sm" })}
        >
          <Download size={14} aria-hidden="true" />
          {t(labelKey)}
        </a>
      ))}
    </div>
  );
}
