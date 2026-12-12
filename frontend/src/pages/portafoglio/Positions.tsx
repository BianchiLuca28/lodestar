import { useId } from "react";
import { useTranslation } from "react-i18next";

import { Alert } from "@/components/ui/alert";
import { Badge } from "@/components/ui/badge";
import { Card } from "@/components/ui/card";
import { EmptyState } from "@/components/ui/empty-state";
import { Skeleton } from "@/components/ui/skeleton";
import { Table, TBody, TCell, THead, THeadCell, TRow } from "@/components/ui/table";
import {
  formatDate,
  formatMoney,
  formatPnl,
  formatPnlPercent,
  formatPrice,
  formatQuantity,
} from "@/lib/format";
import { HIDDEN_BUCKET } from "@/lib/useShowP4";
import { cn } from "@/lib/utils";
import { type AppConfig, useConfig } from "@/pages/movimenti/useTransactions";

import { usePositions } from "./useInstruments";

function bucketLabel(config: AppConfig | undefined, id: string): string {
  const bucket = config?.buckets.find((b) => b.id === id);
  return bucket ? `${bucket.id} · ${bucket.name}` : id;
}

/** A gain in green, a loss in danger red: the sign is also in the figure itself. */
function pnlClass(amount: string | null): string | undefined {
  if (amount === null || Number(amount) === 0) return undefined;
  return Number(amount) > 0 ? "text-success" : "text-danger";
}

function useMasked(showP4: boolean) {
  const { t } = useTranslation();
  const masked = (bucket: string | null) =>
    !showP4 && (bucket === null || bucket === HIDDEN_BUCKET);
  const hidden = (
    <span className="text-muted-foreground">
      <span aria-hidden="true">•••</span>
      <span className="sr-only">{t("portafoglio.positions.hidden")}</span>
    </span>
  );
  return { masked, hidden };
}

/** Portafoglio's positions (design §8, issue #100): what is held, its value and P/L. */
export function Positions({ showP4 }: { showP4: boolean }) {
  const { t } = useTranslation();
  const titleId = useId();
  const config = useConfig();
  const positions = usePositions();
  const { masked, hidden } = useMasked(showP4);
  const data = positions.data;

  return (
    <section aria-labelledby={titleId}>
      <h2 id={titleId} className="sr-only">
        {t("portafoglio.positions.title")}
      </h2>
      {positions.isError && <Alert tone="danger" className="mb-3">{t("portafoglio.positions.error")}</Alert>}
      {positions.isPending && <Skeleton className="h-40" />}
      {data?.positions.length === 0 && <EmptyState title={t("portafoglio.positions.empty")} />}
      {data && data.positions.length > 0 && (
        <Card className="overflow-x-auto px-2 py-1">
          <Table aria-labelledby={titleId}>
            <THead>
              <TRow>
                <THeadCell>{t("portafoglio.form.name")}</THeadCell>
                <THeadCell>{t("portafoglio.form.bucket")}</THeadCell>
                <THeadCell numeric>{t("portafoglio.positions.quantity")}</THeadCell>
                <THeadCell numeric>{t("portafoglio.positions.averagePrice")}</THeadCell>
                <THeadCell numeric>{t("portafoglio.lastPrice")}</THeadCell>
                <THeadCell numeric>{t("portafoglio.positions.value")}</THeadCell>
                <THeadCell numeric>{t("portafoglio.positions.pnl")}</THeadCell>
              </TRow>
            </THead>
            <TBody>
              {data.positions.map((p) => (
                <TRow key={p.instrument_id}>
                  <TCell className="font-medium">{p.name}</TCell>
                  <TCell className="text-muted-foreground">{bucketLabel(config.data, p.bucket)}</TCell>
                  <TCell numeric>{formatQuantity(p.quantity)}</TCell>
                  <TCell numeric>{formatPrice(p.average_price, p.asset_class)}</TCell>
                  <TCell numeric>
                    {p.last_price ? (
                      <span className="flex flex-col items-end gap-0.5">
                        <span>{formatPrice(p.last_price.price, p.asset_class)}</span>
                        <span className="flex items-center gap-1 text-xs text-muted-foreground">
                          {formatDate(p.last_price.date)}
                          {p.last_price.stale && <Badge tone="warning">{t("portafoglio.stale")}</Badge>}
                        </span>
                      </span>
                    ) : (
                      <Badge tone="neutral">{t("portafoglio.positions.atCost")}</Badge>
                    )}
                  </TCell>
                  <TCell numeric className="font-medium">
                    {masked(p.bucket) ? hidden : formatMoney(p.value)}
                  </TCell>
                  <TCell numeric className={cn("font-medium", pnlClass(p.pnl))}>
                    {masked(p.bucket) ? (
                      hidden
                    ) : p.pnl !== null && p.pnl_pct !== null ? (
                      <span className="flex flex-col items-end">
                        <span>{formatPnl(p.pnl)}</span>
                        <span className="text-xs">{formatPnlPercent(p.pnl_pct)}</span>
                      </span>
                    ) : (
                      "—"
                    )}
                  </TCell>
                </TRow>
              ))}
            </TBody>
          </Table>
        </Card>
      )}
      {data && data.positions.length > 0 && (
        <p className="mt-2 text-xs text-muted-foreground">{t("portafoglio.positions.costNote")}</p>
      )}
    </section>
  );
}

/** Cost, value and P/L per pillar and overall: the positions summed, next to the split. */
export function PositionTotals({ showP4 }: { showP4: boolean }) {
  const { t } = useTranslation();
  const totalsId = useId();
  const config = useConfig();
  const positions = usePositions();
  const { masked, hidden } = useMasked(showP4);
  const data = positions.data;

  return (
    <Card as="section" aria-labelledby={totalsId} className="p-5">
      <h2 id={totalsId} className="mb-3 text-base font-semibold tracking-tight">
        {t("portafoglio.positions.totals")}
      </h2>
      {positions.isError && <Alert tone="danger" className="mb-3">{t("portafoglio.positions.error")}</Alert>}
      {positions.isPending && <Skeleton className="h-32" />}
      {data?.positions.length === 0 && <EmptyState title={t("portafoglio.positions.empty")} />}
      {data && data.positions.length > 0 && (
        <Table aria-labelledby={totalsId}>
          <THead>
            <TRow>
              <THeadCell className="pl-0">{t("portafoglio.form.bucket")}</THeadCell>
              <THeadCell numeric>{t("portafoglio.positions.cost")}</THeadCell>
              <THeadCell numeric>{t("portafoglio.positions.value")}</THeadCell>
              <THeadCell numeric className="pr-0">
                {t("portafoglio.positions.pnl")}
              </THeadCell>
            </TRow>
          </THead>
          <TBody>
            {[
              ...data.buckets.map((b) => ({ ...b, label: bucketLabel(config.data, b.bucket) })),
              { ...data.total, bucket: null, label: t("portafoglio.positions.total") },
            ].map((row) => (
              <TRow
                key={row.bucket ?? "total"}
                className={cn(row.bucket === null && "border-t-2 border-border font-semibold")}
              >
                <TCell className="pl-0">{row.label}</TCell>
                <TCell numeric>{formatMoney(row.cost)}</TCell>
                <TCell numeric>{masked(row.bucket) ? hidden : formatMoney(row.value)}</TCell>
                <TCell numeric className={cn("pr-0", pnlClass(row.pnl))}>
                  {masked(row.bucket) ? (
                    hidden
                  ) : (
                    <span className="flex flex-col items-end">
                      <span>{formatPnl(row.pnl)}</span>
                      {row.pnl_pct !== null && <span className="text-xs">{formatPnlPercent(row.pnl_pct)}</span>}
                    </span>
                  )}
                </TCell>
              </TRow>
            ))}
          </TBody>
        </Table>
      )}
    </Card>
  );
}
