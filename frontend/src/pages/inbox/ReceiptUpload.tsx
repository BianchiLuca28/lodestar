import { useRef, useState } from "react";
import { useTranslation } from "react-i18next";

import { ApiError } from "@/pages/movimenti/useTransactions";

import { useReceiptUpload } from "./useDrafts";

type Status = "waiting" | "reading" | "done" | "failed";
type Item = { name: string; status: Status; error?: string };

const ICON: Record<Status, string> = { waiting: "⏳", reading: "🔎", done: "✅", failed: "⚠️" };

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
      <button
        type="button"
        disabled={running}
        className="rounded border border-gray-300 px-3 py-2 text-sm hover:bg-gray-50 disabled:opacity-50"
        onClick={() => input.current?.click()}
      >
        {t("inbox.receipt.upload")}
      </button>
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
          className="fixed right-6 bottom-6 z-10 w-80 rounded border border-gray-200 bg-white p-3 text-sm shadow"
        >
          <ul className="space-y-1">
            {items.map((item, index) => (
              <li key={index}>
                {ICON[item.status]} <span className="font-medium">{item.name}</span>{" "}
                <span className="text-gray-500">{t(`inbox.receipt.${item.status}`)}</span>
                {item.error && <p className="text-xs text-amber-800">{item.error}</p>}
              </li>
            ))}
          </ul>
          {!running && (
            <button
              type="button"
              className="mt-2 text-xs text-gray-600 underline"
              onClick={() => setItems([])}
            >
              {t("inbox.receipt.close")}
            </button>
          )}
        </aside>
      )}
    </>
  );
}
