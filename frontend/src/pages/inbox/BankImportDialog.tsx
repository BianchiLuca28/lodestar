import { type FormEvent, useEffect, useId, useState } from "react";
import { useTranslation } from "react-i18next";

import { ApiError, type AppConfig } from "@/pages/movimenti/useTransactions";

import { type BankImport, type BankFormat, useBankFormatMutations, useBankFormats } from "./useDrafts";

const control = "rounded border border-gray-300 px-2 py-1 text-sm";

function defaultAccount(config: AppConfig): string {
  return (config.accounts.find((a) => a.is_default) ?? config.accounts[0])?.name ?? "";
}

/** A saved format (#144): rename it, or delete it in two clicks. */
function SavedFormat({ format }: { format: BankFormat }) {
  const { t } = useTranslation();
  const { rename, remove } = useBankFormatMutations();
  const [label, setLabel] = useState<string | null>(null);
  const [confirming, setConfirming] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const id = format.id ?? 0;
  const fail = (err: unknown) =>
    setError(err instanceof ApiError ? t(err.key) : t("inbox.import.failed"));
  return (
    <li className="flex flex-wrap items-center gap-2 py-1">
      {label === null ? (
        <span className="flex-1">{format.label}</span>
      ) : (
        <input
          aria-label={t("inbox.import.rename")}
          className={`${control} flex-1`}
          value={label}
          maxLength={60}
          onChange={(e) => setLabel(e.target.value)}
        />
      )}
      {label === null ? (
        <button type="button" className="underline" onClick={() => setLabel(format.label)}>
          {t("inbox.import.rename")}
        </button>
      ) : (
        <button
          type="button"
          className="underline"
          disabled={!label.trim()}
          onClick={() =>
            rename.mutate(
              { id, label: label.trim() },
              { onSuccess: () => setLabel(null), onError: fail },
            )
          }
        >
          {t("inbox.import.save")}
        </button>
      )}
      <button
        type="button"
        className="text-red-700 underline"
        onClick={() =>
          confirming ? remove.mutate(id, { onError: fail }) : setConfirming(true)
        }
      >
        {t(confirming ? "inbox.import.confirmDelete" : "inbox.import.delete")}
      </button>
      {error && (
        <span role="alert" className="w-full text-red-700">
          {error}
        </span>
      )}
    </li>
  );
}

/**
 * Upload a bank statement (issue #134): the account it belongs to and the XLSX file. The
 * format is recognised from the file, or chosen; a file no format reads opens "Nuovo formato"
 * (#144). Every movement becomes a draft to review.
 */
export function BankImportDialog({
  config,
  onImport,
  onUnknown,
  onClose,
}: {
  config: AppConfig;
  onImport: (account: string, file: File, format?: string) => Promise<BankImport>;
  onUnknown: (account: string, file: File) => void;
  onClose: () => void;
}) {
  const { t } = useTranslation();
  const ids = useId();
  const formats = useBankFormats();
  const [account, setAccount] = useState(defaultAccount(config));
  const [format, setFormat] = useState("");
  const [file, setFile] = useState<File | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);

  const saved = (formats.data ?? []).filter((f) => f.id != null);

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
      await onImport(account, file, format || undefined);
    } catch (err) {
      if (err instanceof ApiError && err.key === "error.unknownBankFormat" && !format) {
        onUnknown(account, file); // a bank Lodestar doesn't know: map its columns once
        return;
      }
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
            <label htmlFor={`${ids}-format`}>{t("inbox.import.format")}</label>
            <select
              id={`${ids}-format`}
              className={control}
              value={format}
              onChange={(e) => setFormat(e.target.value)}
            >
              <option value="">{t("inbox.import.formatAuto")}</option>
              {(formats.data ?? []).map((f) => (
                <option key={f.name} value={f.name}>
                  {f.label}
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
          {saved.length > 0 && (
            <details className="text-xs text-gray-600">
              <summary>{t("inbox.import.saved")}</summary>
              <ul>
                {saved.map((f) => (
                  <SavedFormat key={f.name} format={f} />
                ))}
              </ul>
            </details>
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
