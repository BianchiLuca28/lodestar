import { useId } from "react";
import { useTranslation } from "react-i18next";

import { Alert } from "@/components/ui/alert";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Card } from "@/components/ui/card";
import { EmptyState } from "@/components/ui/empty-state";
import { Skeleton } from "@/components/ui/skeleton";
import { Table, TBody, TCell, THead, THeadCell, TRow } from "@/components/ui/table";
import { formatDate, formatMoney, formatQuantity, fractionToPercent } from "@/lib/format";

import { type BondHolding, type BondMaturity, useBondCalendar } from "./useInstruments";

/**
 * Portafoglio's bond calendar (design §8, issue #103): the held bonds' coupons over the next
 * 12 months, gross and net, and their maturities. A forecast, computed by the backend: a coupon
 * received is entered in Movimenti like any other income. A matured bond still held offers to
 * record its redemption; a bond whose coupon kind is missing offers to complete it.
 */
export function BondCalendar({
  onComplete,
  onRedeem,
}: {
  onComplete: (instrumentId: number) => void;
  onRedeem: (maturity: BondMaturity, holding: BondHolding) => void;
}) {
  const { t } = useTranslation();
  const titleId = useId();
  const couponsId = useId();
  const maturitiesId = useId();
  const calendar = useBondCalendar();
  const data = calendar.data;

  return (
    <section aria-labelledby={titleId} className="flex flex-col gap-5">
      <h2 id={titleId} className="sr-only">
        {t("portafoglio.bonds.title")}
      </h2>
      {calendar.isError && <Alert tone="danger" className="mb-3">{t("portafoglio.bonds.error")}</Alert>}
      {calendar.isPending && <Skeleton className="h-40" />}
      {data?.maturities.length === 0 && <EmptyState title={t("portafoglio.bonds.empty")} />}

      {data && data.incomplete.length > 0 && (
        <Alert tone="warning">
          <p>{t("portafoglio.bonds.incomplete")}</p>
          <ul className="mt-2 flex flex-wrap gap-2">
            {data.incomplete.map((bond) => (
              <li key={bond.instrument_id}>
                <Button
                  variant="secondary"
                  size="sm"
                  aria-label={t("portafoglio.bonds.completeOne", { name: bond.name })}
                  onClick={() => onComplete(bond.instrument_id)}
                >
                  {bond.name}: {t("portafoglio.bonds.complete")}
                </Button>
              </li>
            ))}
          </ul>
        </Alert>
      )}

      {data && data.maturities.length > 0 && (
        <div className="grid gap-5 xl:grid-cols-2">
          <Card className="overflow-x-auto p-5">
            <h3 id={couponsId} className="mb-3 text-sm font-semibold">
              {t("portafoglio.bonds.coupons")}
            </h3>
            {data.coupons.length === 0 ? (
              <EmptyState title={t("portafoglio.bonds.noCoupons")} />
            ) : (
              <>
                <Table aria-labelledby={couponsId}>
                  <THead>
                    <TRow>
                      <THeadCell className="pl-0">{t("portafoglio.bonds.date")}</THeadCell>
                      <THeadCell>{t("portafoglio.form.name")}</THeadCell>
                      <THeadCell numeric>{t("portafoglio.bonds.nominal")}</THeadCell>
                      <THeadCell numeric>{t("portafoglio.bonds.rate")}</THeadCell>
                      <THeadCell numeric>{t("portafoglio.bonds.gross")}</THeadCell>
                      <THeadCell numeric className="pr-0">
                        {t("portafoglio.bonds.net")}
                      </THeadCell>
                    </TRow>
                  </THead>
                  <TBody>
                    {data.coupons.map((c) => (
                      <TRow key={`${c.date}-${String(c.instrument_id)}`}>
                        <TCell className="pl-0 tabular-nums">{formatDate(c.date)}</TCell>
                        <TCell>{c.name}</TCell>
                        <TCell numeric>{formatQuantity(c.nominal)}</TCell>
                        <TCell numeric>{fractionToPercent(c.rate)}%</TCell>
                        <TCell numeric>{formatMoney(c.gross)}</TCell>
                        <TCell numeric className="pr-0">
                          {formatMoney(c.net)}
                        </TCell>
                      </TRow>
                    ))}
                    <TRow className="border-t-2 border-border font-semibold">
                      <TCell className="pl-0" colSpan={4}>
                        {t("portafoglio.bonds.total")}
                      </TCell>
                      <TCell numeric>{formatMoney(data.gross_total)}</TCell>
                      <TCell numeric className="pr-0">
                        {formatMoney(data.net_total)}
                      </TCell>
                    </TRow>
                  </TBody>
                </Table>
                <p className="mt-2 text-xs text-muted-foreground">{t("portafoglio.bonds.netHint")}</p>
              </>
            )}
          </Card>

          <Card className="overflow-x-auto p-5">
            <h3 id={maturitiesId} className="mb-3 text-sm font-semibold">
              {t("portafoglio.bonds.maturities")}
            </h3>
            <Table aria-labelledby={maturitiesId}>
              <THead>
                <TRow>
                  <THeadCell className="pl-0">{t("portafoglio.form.name")}</THeadCell>
                  <THeadCell>{t("portafoglio.form.maturity")}</THeadCell>
                  <THeadCell>{t("portafoglio.bonds.when")}</THeadCell>
                  <THeadCell numeric className="pr-0">
                    {t("portafoglio.bonds.nominal")}
                  </THeadCell>
                </TRow>
              </THead>
              <TBody>
                {data.maturities.map((m) => (
                  <TRow key={m.instrument_id}>
                    <TCell className="pl-0">{m.name}</TCell>
                    <TCell className="tabular-nums">{formatDate(m.date)}</TCell>
                    <TCell>
                      {m.matured ? (
                        <span className="flex flex-col items-start gap-1.5">
                          <Badge tone="warning">{t("portafoglio.bonds.matured")}</Badge>
                          {m.holdings.map((h) => (
                            <Button
                              key={h.account}
                              variant="secondary"
                              size="sm"
                              aria-label={t("portafoglio.bonds.redeemOne", {
                                name: m.name,
                                account: h.account,
                              })}
                              onClick={() => onRedeem(m, h)}
                            >
                              {t("portafoglio.bonds.redeem")}
                              {m.holdings.length > 1 && ` (${h.account})`}
                            </Button>
                          ))}
                        </span>
                      ) : (
                        <span className="text-muted-foreground">
                          {t("portafoglio.bonds.daysLeft", { count: m.days_left })}
                        </span>
                      )}
                    </TCell>
                    <TCell numeric className="pr-0">
                      {formatQuantity(
                        String(m.holdings.reduce((sum, h) => sum + Number(h.nominal), 0)),
                      )}
                    </TCell>
                  </TRow>
                ))}
              </TBody>
            </Table>
          </Card>
        </div>
      )}
    </section>
  );
}
