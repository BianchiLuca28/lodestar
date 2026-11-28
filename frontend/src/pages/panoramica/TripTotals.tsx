import { useId, useState } from "react";
import { useTranslation } from "react-i18next";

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
    <section className="rounded border border-gray-200 p-4">
      <div className="mb-3 flex flex-wrap items-center justify-between gap-2">
        <h2 id={titleId} className="text-lg font-semibold">
          {t("panoramica.tripsTitle")}
        </h2>
        {years.length > 0 && (
          <select
            aria-label={t("panoramica.tripsYear")}
            className="rounded border border-gray-300 px-2 py-1 text-sm"
            value={year}
            onChange={(e) => setYear(e.target.value)}
          >
            <option value={ALL}>{t("panoramica.allYears")}</option>
            {years.map((y) => (
              <option key={y} value={y}>
                {y}
              </option>
            ))}
          </select>
        )}
      </div>
      {trips.isError && <p className="text-red-700">{t("panoramica.error")}</p>}
      {trips.isPending && <p className="text-gray-500">{t("panoramica.loading")}</p>}
      {trips.data && all.length === 0 && (
        <p className="text-gray-500">{t("panoramica.noTrips")}</p>
      )}
      {all.length > 0 && (
        <table aria-labelledby={titleId} className="w-full text-sm">
          <thead className="text-left text-gray-500">
            <tr>
              <th className="py-1 font-normal">{t("panoramica.trip")}</th>
              <th className="py-1 font-normal">{t("panoramica.from")}</th>
              <th className="py-1 font-normal">{t("panoramica.to")}</th>
              <th className="py-1 text-right font-normal">{t("panoramica.spent")}</th>
            </tr>
          </thead>
          <tbody>
            {shown.map((trip) => (
              <tr key={trip.tag} className="border-t border-gray-100">
                <td className="py-1">{trip.tag}</td>
                <td className="py-1 tabular-nums">{formatDate(trip.first_day)}</td>
                <td className="py-1 tabular-nums">{formatDate(trip.last_day)}</td>
                <td className="py-1 text-right tabular-nums">{formatMoney(trip.spent)}</td>
              </tr>
            ))}
          </tbody>
        </table>
      )}
    </section>
  );
}
