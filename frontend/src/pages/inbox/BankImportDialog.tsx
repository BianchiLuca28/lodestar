import { type FormEvent, useEffect, useId, useState } from "react";
import { useTranslation } from "react-i18next";

import { ApiError, type AppConfig } from "@/pages/movimenti/useTransactions";

import type { BankImport } from "./useDrafts";

const control = "rounded border border-gray-300 px-2 py-1 text-sm";

function defaultAccount(config: AppConfig): string {
  return (config.accounts.find((a) => a.is_default) ?? config.accounts[0])?.name ?? "";
}

/**
 * Upload a bank statement (issue #134): the account it belongs to and the XLSX file. The
 * format is recognised from the file; every movement becomes a draft to review.
 */
export function BankImportDialog({
  config,
  onImport,
  onClose,
}: {
  config: AppConfig;
  onImport: (account: string, file: File) => Promise<BankImport>;
  onClose: () => void;
}) {
  const { t } = useTranslation();
  const ids = useId();
  const [account, setAccount] = useState(defaultAccount(config));
  const [file, setFile] = useState<File | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);

  useEffect(() => {
    const onKey = (e: KeyboardEvent) => {
      if (e.key === "Escape") onClose();
    };
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, [onClose]);

  async function submit(event: FormEvent) {
    event.preventDefault();
    if (!file) {
      setError(t("inbox.import.noFile"));
      return;
    }
    setError(null);
    setBusy(true);
    try {
      await onImport(account, file);
    } catch (err) {
      setError(err instanceof ApiError ? t(err.key) : t("inbox.import.failed"));
    } finally {
      setBusy(false);
    }
  }

  return (
    <div className="fixed inset-0 z-10 flex items-center justify-center bg-black/30">
      <div
        role="dialog"
        aria-modal="true"
        aria-labelledby={`${ids}-title`}
        className="w-96 rounded bg-white p-4 shadow-lg"
      >
        <h2 id={`${ids}-title`} className="mb-3 font-semibold">
          {t("inbox.import.title")}
        </h2>
        <form onSubmit={(e) => void submit(e)} className="flex flex-col gap-3">
          <div className="flex flex-col gap-1 text-xs text-gray-600">
            <label htmlFor={`${ids}-account`}>{t("inbox.import.account")}</label>
            <select
              id={`${ids}-account`}
              className={control}
              value={account}
              onChange={(e) => setAccount(e.target.value)}
            >
              {config.accounts.map((a) => (
                <option key={a.name} value={a.name}>
                  {a.name}
                </option>
              ))}
            </select>
          </div>
          <div className="flex flex-col gap-1 text-xs text-gray-600">
            <label htmlFor={`${ids}-file`}>{t("inbox.import.file")}</label>
            <input
              id={`${ids}-file`}
              type="file"
              accept=".xlsx,application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"
              className="text-sm"
              onChange={(e) => setFile(e.target.files?.[0] ?? null)}
            />
            <span className="text-gray-500">{t("inbox.import.hint")}</span>
          </div>
          {error && (
            <p role="alert" className="text-sm text-red-700">
              {error}
            </p>
          )}
          <div className="flex justify-end gap-2">
            <button
              type="button"
              onClick={onClose}
              className="rounded border border-gray-300 px-3 py-1 text-sm"
            >
              {t("inbox.import.cancel")}
            </button>
            <button
              type="submit"
              disabled={busy}
              className="rounded bg-neutral-900 px-3 py-1 text-sm text-white disabled:opacity-50"
            >
              {t("inbox.import.submit")}
            </button>
          </div>
        </form>
      </div>
    </div>
  );
}
