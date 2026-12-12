import { useEffect, useId, useState } from "react";
import { type TFunction } from "i18next";
import { useTranslation } from "react-i18next";
import { Link } from "react-router";

import { formatDate, formatMoney } from "@/lib/format";
import { useRules } from "@/pages/piano/useRules";

import {
  type CitedRow,
  fileUrl,
  type LedgerQuery,
  ledgerUrl,
  type Source,
  usePlanSection,
} from "./useChat";

const chip =
  "inline-flex items-center gap-1 rounded-full border border-border bg-card px-2.5 py-0.5 text-xs text-muted-foreground transition-colors hover:border-primary/40 hover:text-foreground";

/** "corso.pdf, p. 12 › 2. Il fondo emergenza", or "Manuale · Inbox › Approva tutte":
 * where a passage comes from. */
function where(source: Source, t: TFunction): string {
  if (source.source === "manual")
    return [t("chat.cite.manualName"), source.section ?? source.file].join(" · ");
  const pages = source.pages
    ? t(source.pages.includes("-") ? "chat.cite.pagesMany" : "chat.cite.pagesOne", {
        pages: source.pages,
      })
    : "";
  return [source.file + pages, source.section].filter(Boolean).join(" › ");
}

/** A course passage: a popover with its text, and a link to the file at its page. */
function Passage({ source }: { source: Source }) {
  const { t } = useTranslation();
  const [open, setOpen] = useState(false);
  const id = useId();
  const label = where(source, t);

  useEffect(() => {
    if (!open) return;
    const onKey = (e: KeyboardEvent) => {
      if (e.key === "Escape") setOpen(false);
    };
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, [open]);

  return (
    <li className="relative">
      <button
        type="button"
        className="inline-flex items-start gap-1.5 rounded-control px-1.5 py-0.5 text-left text-xs text-muted-foreground transition-colors hover:bg-muted hover:text-foreground"
        aria-expanded={open}
        aria-controls={id}
        onClick={() => setOpen((o) => !o)}
      >
        <span className="rounded bg-primary/10 px-1 font-medium text-primary tabular-nums">[{source.n}]</span>{" "}
        <span>{label}</span>
      </button>
      {open && (
        <div
          id={id}
          role="dialog"
          aria-label={t("chat.cite.passage", { n: source.n })}
          className="absolute left-0 z-20 mt-1 w-[28rem] max-w-[90vw] rounded-card border border-border bg-card p-4 text-sm text-card-foreground shadow-lg"
        >
          <p className="mb-2 text-xs font-semibold text-muted-foreground">{label}</p>
          {source.text ? (
            <p className="max-h-64 overflow-y-auto leading-relaxed whitespace-pre-line">{source.text}</p>
          ) : (
            <p className="text-muted-foreground">{t("chat.cite.noText")}</p>
          )}
          <div className="mt-3 flex items-center justify-between gap-2 border-t border-border pt-2 text-xs">
            <a
              href={fileUrl(source)}
              target="_blank"
              rel="noreferrer"
              className="font-medium text-primary underline-offset-2 hover:underline"
            >
              {source.source === "manual"
                ? t("chat.cite.openManual")
                : source.pages
                  ? t("chat.cite.openAtPage", { page: source.pages.split("-")[0] })
                  : t("chat.cite.openFile")}
            </a>
            <button
              type="button"
              className="rounded-control px-2 py-1 text-muted-foreground hover:bg-muted"
              onClick={() => setOpen(false)}
            >
              {t("chat.cite.close")}
            </button>
          </div>
        </div>
      )}
    </li>
  );
}

/** A plan section: its text, opened in place. */
function Section({ refId }: { refId: string }) {
  const { t } = useTranslation();
  const [open, setOpen] = useState(false);
  const section = usePlanSection(refId, open);
  const id = useId();
  return (
    <li>
      <button
        type="button"
        className={chip}
        aria-expanded={open}
        aria-controls={id}
        onClick={() => setOpen((o) => !o)}
      >
        {t("chat.cite.section", { section: refId })}
      </button>
      {open && (
        <div id={id} className="mt-1.5 rounded-control border border-border bg-muted/50 p-3 text-xs">
          {section.isPending && <p className="text-muted-foreground">{t("chat.loading")}</p>}
          {section.isError && <p className="text-danger">{t("chat.cite.sectionError")}</p>}
          {section.data && <p className="whitespace-pre-line">{section.data.text}</p>}
        </div>
      )}
    </li>
  );
}

/** What an answer relied on, each linked to where it is (#189). */
export function Citations({
  sources,
  transactions,
  rules,
  sections,
  ledger = [],
}: {
  sources: Source[];
  transactions: CitedRow[];
  rules: string[];
  sections: string[];
  ledger?: LedgerQuery[];
}) {
  const { t } = useTranslation();
  const statuses = useRules().data?.rules ?? [];
  const course = sources.filter((s) => s.source !== "manual");
  const manual = sources.filter((s) => s.source === "manual");
  if (
    !sources.length &&
    !transactions.length &&
    !rules.length &&
    !sections.length &&
    !ledger.length
  )
    return null;

  /** "Registro · 01/10/2026–31/10/2026 · 🍝 Ristoranti · 58 movimenti" */
  const ledgerLabel = (query: LedgerQuery) => {
    const { date_from: from, date_to: to, account, category, tag, text } = query.filters;
    const period =
      from && to
        ? `${formatDate(from)}–${formatDate(to)}`
        : from
          ? t("chat.cite.since", { date: formatDate(from) })
          : to
            ? t("chat.cite.until", { date: formatDate(to) })
            : t("chat.cite.allTime");
    const count = query.count === null ? null : t("chat.cite.rows", { count: query.count });
    return [t("chat.cite.ledger"), period, account, category, tag, text && `«${text}»`, count]
      .filter(Boolean)
      .join(" · ");
  };

  const ruleName = (kind: string) => {
    const subject = statuses.find((r) => r.kind === kind)?.subject ?? "";
    return t(`piano.rules.kind.${kind}`, { subject, defaultValue: kind }).trim();
  };

  return (
    <div aria-label={t("chat.cite.title")} role="group" className="mt-3 space-y-2 border-t border-border pt-3">
      {course.length > 0 && (
        <ul aria-label={t("chat.cite.sources")} className="space-y-1">
          {course.map((s) => (
            <Passage key={s.n} source={s} />
          ))}
        </ul>
      )}
      {manual.length > 0 && (
        <ul aria-label={t("chat.cite.manual")} className="space-y-1">
          {manual.map((s) => (
            <Passage key={s.n} source={s} />
          ))}
        </ul>
      )}
      {ledger.length > 0 && (
        <ul aria-label={t("chat.cite.ledgerQueries")} className="flex flex-wrap gap-1.5">
          {ledger.map((query) => (
            <li key={ledgerUrl(query)}>
              <Link className={chip} to={ledgerUrl(query)}>
                {ledgerLabel(query)}
              </Link>
            </li>
          ))}
        </ul>
      )}
      {transactions.length > 0 && (
        <ul aria-label={t("chat.cite.transactions")} className="flex flex-wrap gap-1.5">
          {transactions.map((row) => (
            <li key={row.id}>
              <Link className={chip} to={`/movimenti?date_from=${row.date}&date_to=${row.date}`}>
                {[formatDate(row.date), formatMoney(row.amount), row.note].filter(Boolean).join(" · ")}
              </Link>
            </li>
          ))}
        </ul>
      )}
      {rules.length > 0 && (
        <ul aria-label={t("chat.cite.rules")} className="flex flex-wrap gap-1.5">
          {rules.map((kind) => (
            <li key={kind}>
              <Link className={chip} to={`/piano#rule-${kind}`}>
                {ruleName(kind)}
              </Link>
            </li>
          ))}
        </ul>
      )}
      {sections.length > 0 && (
        <ul aria-label={t("chat.cite.sections")} className="flex flex-wrap gap-1.5">
          {sections.map((ref) => (
            <Section key={ref} refId={ref} />
          ))}
        </ul>
      )}
    </div>
  );
}
