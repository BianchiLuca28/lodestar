import { useId, useState } from "react";
import { useTranslation } from "react-i18next";

import { Alert } from "@/components/ui/alert";
import { Card } from "@/components/ui/card";
import { EmptyState } from "@/components/ui/empty-state";
import { Select } from "@/components/ui/form";
import { Skeleton } from "@/components/ui/skeleton";
import { Table, TBody, TCell, THead, THeadCell, TRow } from "@/components/ui/table";
import { formatDate, formatMoney } from "@/lib/format";

import { useTrips } from "./useOverview";

const ALL = "";

/** What each trip cost (issue #95): every trip ever, newest first, filterable by year. */
export function TripTotals() {
  const { t } = useTranslation();
  const titleId = useId();
  const trips = useTrips();
  const [year, setYear] = useState(ALL);

  const all = trips.data ?? [];
  const years = [...new Set(all.map((trip) => trip.first_day.slice(0, 4)))];
  const shown = year === ALL ? all : all.filter((trip) => trip.first_day.startsWith(year));

  return (
    <Card as="section" className="p-5">
      <div className="mb-4 flex flex-wrap items-center justify-between gap-2">
        <h2 id={titleId} className="text-base font-semibold tracking-tight">
          {t("panoramica.tripsTitle")}
        </h2>
        {years.length > 0 && (
          <Select
            aria-label={t("panoramica.tripsYear")}
            className="w-40"
            value={year}
            onChange={(e) => setYear(e.target.value)}
          >
            <option value={ALL}>{t("panoramica.allYears")}</option>
            {years.map((y) => (
              <option key={y} value={y}>
                {y}
              </option>
            ))}
          </Select>
        )}
      </div>
      {trips.isError && <Alert tone="danger" className="mb-3">{t("panoramica.error")}</Alert>}
      {trips.isPending && <Skeleton className="h-24" />}
      {trips.data && all.length === 0 && <EmptyState title={t("panoramica.noTrips")} />}
      {all.length > 0 && (
        <Table aria-labelledby={titleId}>
          <THead>
            <TRow>
              <THeadCell className="pl-0">{t("panoramica.trip")}</THeadCell>
              <THeadCell>{t("panoramica.from")}</THeadCell>
              <THeadCell>{t("panoramica.to")}</THeadCell>
              <THeadCell numeric className="pr-0">
                {t("panoramica.spent")}
              </THeadCell>
            </TRow>
          </THead>
          <TBody>
            {shown.map((trip) => (
              <TRow key={trip.tag}>
                <TCell className="pl-0">{trip.tag}</TCell>
                <TCell className="tabular-nums">{formatDate(trip.first_day)}</TCell>
                <TCell className="tabular-nums">{formatDate(trip.last_day)}</TCell>
                <TCell numeric className="pr-0">
                  {formatMoney(trip.spent)}
                </TCell>
              </TRow>
            ))}
          </TBody>
        </Table>
      )}
    </Card>
  );
}
