import { CircleDollarSign, Pencil, Plus } from "lucide-react";
import { useId } from "react";
import { useTranslation } from "react-i18next";

import { Alert } from "@/components/ui/alert";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Card } from "@/components/ui/card";
import { EmptyState } from "@/components/ui/empty-state";
import { Skeleton } from "@/components/ui/skeleton";
import { Table, TBody, TCell, THead, THeadCell, TRow } from "@/components/ui/table";
import { formatDate, formatPrice, fractionToPercent } from "@/lib/format";
import { type AppConfig, useConfig } from "@/pages/movimenti/useTransactions";

import { type Instrument, useInstruments } from "./useInstruments";

function bucketLabel(config: AppConfig | undefined, id: string): string {
  const bucket = config?.buckets.find((b) => b.id === id);
  return bucket ? `${bucket.id} · ${bucket.name}` : id;
}

/** The instruments with their price source and last price (#97, #98): add one, edit one, or
 * type a price by hand. */
export function Instruments({
  onAdd,
  onEdit,
  onPrice,
}: {
  onAdd: () => void;
  onEdit: (instrument: Instrument) => void;
  onPrice: (instrument: Instrument) => void;
}) {
  const { t } = useTranslation();
  const titleId = useId();
  const config = useConfig();
  const instruments = useInstruments();

  const source = (i: Instrument) => {
    const name = t(`portafoglio.priceProvider.${i.price_provider ?? "manual"}`);
    return i.price_symbol ? `${name} (${i.price_symbol})` : name;
  };

  /** A bond's coupon kind ("Fissa 2,5%", "Zero coupon", "Da completare"); — for ETFs. */
  const coupon = (i: Instrument) => {
    if (i.asset_class !== "govt_bond") return "—";
    if (i.coupon_kind === "fixed" && i.coupon_rate)
      return t("portafoglio.fixedCoupon", { rate: fractionToPercent(i.coupon_rate) });
    return t(`portafoglio.couponKind.${i.coupon_kind ?? "none"}`);
  };

  return (
    <section aria-labelledby={titleId}>
      <h2 id={titleId} className="sr-only">
        {t("portafoglio.instruments")}
      </h2>
      <div className="mb-3 flex justify-end">
        <Button variant="secondary" size="sm" onClick={onAdd}>
          <Plus size={14} aria-hidden="true" />
          {t("portafoglio.add")}
        </Button>
      </div>
      {instruments.isError && <Alert tone="danger" className="mb-3">{t("portafoglio.error")}</Alert>}
      {instruments.isPending && <Skeleton className="h-40" />}
      {instruments.data?.length === 0 && <EmptyState title={t("portafoglio.empty")} />}
      {instruments.data && instruments.data.length > 0 && (
        <Card className="overflow-x-auto px-2 py-1">
          <Table aria-labelledby={titleId}>
            <THead>
              <TRow>
                <THeadCell>{t("portafoglio.form.name")}</THeadCell>
                <THeadCell>{t("portafoglio.form.ticker")}</THeadCell>
                <THeadCell>{t("portafoglio.form.isin")}</THeadCell>
                <THeadCell>{t("portafoglio.form.assetClass")}</THeadCell>
                <THeadCell>{t("portafoglio.form.bucket")}</THeadCell>
                <THeadCell>{t("portafoglio.form.priceProvider")}</THeadCell>
                <THeadCell>{t("portafoglio.form.maturity")}</THeadCell>
                <THeadCell>{t("portafoglio.coupon")}</THeadCell>
                <THeadCell numeric>{t("portafoglio.lastPrice")}</THeadCell>
                <THeadCell>
                  <span className="sr-only">{t("portafoglio.actions")}</span>
                </THeadCell>
              </TRow>
            </THead>
            <TBody>
              {instruments.data.map((i) => (
                <TRow key={i.id}>
                  <TCell className="font-medium">{i.name}</TCell>
                  <TCell>{i.ticker ?? "—"}</TCell>
                  <TCell className="font-mono text-xs text-muted-foreground">{i.isin}</TCell>
                  <TCell>{t(`portafoglio.assetClass.${i.asset_class}`)}</TCell>
                  <TCell className="text-muted-foreground">{bucketLabel(config.data, i.bucket)}</TCell>
                  <TCell className="text-muted-foreground">{source(i)}</TCell>
                  <TCell className="tabular-nums">{i.maturity ? formatDate(i.maturity) : "—"}</TCell>
                  <TCell>{coupon(i)}</TCell>
                  <TCell numeric>
                    {i.last_price ? (
                      <span className="flex flex-col items-end gap-0.5">
                        <span>{formatPrice(i.last_price.price, i.asset_class)}</span>
                        <span className="flex items-center gap-1 text-xs text-muted-foreground">
                          {formatDate(i.last_price.date)}
                          {i.stale && <Badge tone="warning">{t("portafoglio.stale")}</Badge>}
                        </span>
                      </span>
                    ) : (
                      <span className="text-muted-foreground">{t("portafoglio.noPrice")}</span>
                    )}
                  </TCell>
                  <TCell>
                    <div className="flex justify-end gap-0.5 whitespace-nowrap">
                      <Button
                        variant="ghost"
                        size="icon"
                        aria-label={t("portafoglio.price.enterOne", { name: i.name })}
                        title={t("portafoglio.price.enter")}
                        onClick={() => onPrice(i)}
                      >
                        <CircleDollarSign size={15} aria-hidden="true" />
                      </Button>
                      <Button
                        variant="ghost"
                        size="icon"
                        aria-label={t("portafoglio.editOne", { name: i.name })}
                        title={t("portafoglio.edit")}
                        onClick={() => onEdit(i)}
                      >
                        <Pencil size={15} aria-hidden="true" />
                      </Button>
                    </div>
                  </TCell>
                </TRow>
              ))}
            </TBody>
          </Table>
        </Card>
      )}
    </section>
  );
}
