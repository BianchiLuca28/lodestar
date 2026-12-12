import { useRef, useState } from "react";
import { CircleAlert, CircleCheck, Clock, type LucideIcon, ScanSearch } from "lucide-react";
import { useTranslation } from "react-i18next";

import { Button } from "@/components/ui/button";
import { cn } from "@/lib/utils";

import { ApiError } from "@/pages/movimenti/useTransactions";

import { useReceiptUpload } from "./useDrafts";

type Status = "waiting" | "reading" | "done" | "failed";
type Item = { name: string; status: Status; error?: string };

const ICON: Record<Status, { Icon: LucideIcon; tone: string }> = {
  waiting: { Icon: Clock, tone: "text-muted-foreground" },
  reading: { Icon: ScanSearch, tone: "text-primary" },
  done: { Icon: CircleCheck, tone: "text-success" },
  failed: { Icon: CircleAlert, tone: "text-warning" },
};

/** "Carica scontrino o fattura" (#142, #157): photos and PDFs become receipt drafts, read one at a time
 * (the model reads one photo at a time anyway); one failing never stops the others. */
export function ReceiptUpload() {
  const { t } = useTranslation();
  const upload = useReceiptUpload();
  const input = useRef<HTMLInputElement>(null);
  const [items, setItems] = useState<Item[]>([]);
  const running = items.some((i) => i.status === "waiting" || i.status === "reading");

  function set(index: number, change: Partial<Item>) {
    setItems((all) => all.map((item, i) => (i === index ? { ...item, ...change } : item)));
  }

  async function read(files: File[]) {
    setItems(files.map((f) => ({ name: f.name, status: "waiting" })));
    for (const [index, file] of files.entries()) {
      set(index, { status: "reading" });
      try {
        await upload.mutateAsync(file);
        set(index, { status: "done" });
      } catch (err) {
        const error = err instanceof ApiError ? t(err.key) : t("inbox.receipt.failed");
        set(index, { status: "failed", error });
      }
    }
  }

  return (
    <>
      <Button variant="secondary" disabled={running} onClick={() => input.current?.click()}>
        {t("inbox.receipt.upload")}
      </Button>
      <input
        ref={input}
        type="file"
        multiple
        accept="image/*,.heic,.heif,application/pdf,.pdf"
        aria-label={t("inbox.receipt.upload")}
        className="hidden"
        onChange={(e) => {
          const files = Array.from(e.target.files ?? []);
          e.target.value = ""; // the same photo can be chosen again
          if (files.length > 0) void read(files);
        }}
      />
      {items.length > 0 && (
        <aside
          aria-label={t("inbox.receipt.progress")}
          className="fixed right-6 bottom-6 z-30 w-80 rounded-card border border-border bg-card p-4 text-sm shadow-xl"
        >
          <ul className="space-y-2">
            {items.map((item, index) => {
              const { Icon, tone } = ICON[item.status];
              return (
                <li key={index} className="flex gap-2">
                  <Icon size={16} aria-hidden="true" className={cn("mt-0.5 shrink-0", tone)} />
                  <div className="min-w-0">
                    <span className="font-medium break-all">{item.name}</span>{" "}
                    <span className="text-muted-foreground">{t(`inbox.receipt.${item.status}`)}</span>
                    {item.error && <p className="text-xs text-warning">{item.error}</p>}
                  </div>
                </li>
              );
            })}
          </ul>
          {!running && (
            <Button variant="ghost" size="sm" className="mt-2" onClick={() => setItems([])}>
              {t("inbox.receipt.close")}
            </Button>
          )}
        </aside>
      )}
    </>
  );
}
