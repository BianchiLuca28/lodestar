import { useId } from "react";
import { useTranslation } from "react-i18next";

import { Alert } from "@/components/ui/alert";
import { Badge } from "@/components/ui/badge";
import { Card } from "@/components/ui/card";
import { Skeleton } from "@/components/ui/skeleton";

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
    <section aria-labelledby={titleId}>
      <h2 id={titleId} className="sr-only">
        {t("piano.policy.title")}
      </h2>
      {policy.isError && <Alert tone="danger" className="mb-3">{t("piano.policy.error")}</Alert>}
      {policy.isPending && (
        <Skeleton className="h-24" />
      )}
      {policy.data && (
        <div className="grid gap-4 text-sm lg:grid-cols-[2fr_1fr]">
          <Card as="div" className="p-5">
          <dl className="space-y-4">
            {policy.data.buckets.map((b) => (
              <div key={b.bucket}>
                <dt className="mb-1">
                  <Badge tone="info">{b.bucket}</Badge>
                </dt>
                <dd className="text-muted-foreground">
                  {b.allowed.map((a) => describe(a, t)).join("; ")}
                </dd>
                {b.under_review.length > 0 && (
                  <dd className="text-muted-foreground">
                    {t("piano.policy.underReview", {
                      list: b.under_review.join(", "),
                    })}
                  </dd>
                )}
                {b.fallback && (
                  <dd className="text-muted-foreground">
                    {t("piano.policy.fallback", { instrument: b.fallback })}
                  </dd>
                )}
              </div>
            ))}
          </dl>
          </Card>
          <Card as="div" className="p-5">
            <h3 className="mb-2 font-semibold">{t("piano.policy.neverBuy")}</h3>
            <ul className="list-disc space-y-1 pl-5 text-muted-foreground">
              {policy.data.never_buy.map((item) => (
                <li key={item}>{item}</li>
              ))}
            </ul>
          </Card>
        </div>
      )}
    </section>
  );
}
