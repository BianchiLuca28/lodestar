import { useId } from "react";
import { useTranslation } from "react-i18next";

import { formatNumber } from "@/lib/format";

import { type AllowedOut, useInstrumentPolicy } from "./usePlan";

type T = (key: string, values?: Record<string, string>) => string;

/** One allowed entry as a sentence: a named instrument, or a kind with its conditions. */
function describe(entry: AllowedOut, t: T): string {
  if (entry.instrument) return entry.instrument;
  const parts = [
    t(`piano.policy.kind.${entry.kind ?? ""}`, {
      defaultValue: entry.kind ?? "",
    }),
  ];
  if (entry.countries?.length) parts[0] += ` ${entry.countries.join(", ")}`;
  if (entry.coupon) {
    parts.push(
      t(`piano.policy.coupon.${entry.coupon}`, { defaultValue: entry.coupon }),
    );
  }
  if (entry.repayment) {
    parts.push(
      t(`piano.policy.repayment.${entry.repayment}`, {
        defaultValue: entry.repayment,
      }),
    );
  }
  if (entry.max_price != null) {
    parts.push(
      t("piano.policy.maxPrice", { price: formatNumber(entry.max_price) }),
    );
  }
  if (entry.mature_by) {
    parts.push(
      t(`piano.policy.matureBy.${entry.mature_by}`, {
        defaultValue: entry.mature_by,
      }),
    );
  }
  return parts.join(" · ");
}

/** instrument_policy.yaml, read-only: what each bucket may buy, and what never (ADR 0008). */
export function InstrumentPolicy() {
  const { t } = useTranslation();
  const titleId = useId();
  const policy = useInstrumentPolicy();

  return (
    <section className="mb-8" aria-labelledby={titleId}>
      <h2 id={titleId} className="mb-2 text-lg font-semibold">
        {t("piano.policy.title")}
      </h2>
      {policy.isError && (
        <p className="text-red-700">{t("piano.policy.error")}</p>
      )}
      {policy.isPending && (
        <p className="text-gray-500">{t("piano.loading")}</p>
      )}
      {policy.data && (
        <div className="grid gap-3 text-sm sm:grid-cols-2">
          <dl className="space-y-2">
            {policy.data.buckets.map((b) => (
              <div key={b.bucket}>
                <dt className="font-semibold">{b.bucket}</dt>
                <dd className="text-gray-700">
                  {b.allowed.map((a) => describe(a, t)).join("; ")}
                </dd>
                {b.under_review.length > 0 && (
                  <dd className="text-gray-500">
                    {t("piano.policy.underReview", {
                      list: b.under_review.join(", "),
                    })}
                  </dd>
                )}
                {b.fallback && (
                  <dd className="text-gray-500">
                    {t("piano.policy.fallback", { instrument: b.fallback })}
                  </dd>
                )}
              </div>
            ))}
          </dl>
          <div>
            <h3 className="font-semibold">{t("piano.policy.neverBuy")}</h3>
            <ul className="list-disc pl-5 text-gray-700">
              {policy.data.never_buy.map((item) => (
                <li key={item}>{item}</li>
              ))}
            </ul>
          </div>
        </div>
      )}
    </section>
  );
}
