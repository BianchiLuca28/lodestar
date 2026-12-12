import { type FormEvent, useId, useState } from "react";
import { useTranslation } from "react-i18next";

import { Button } from "@/components/ui/button";
import { Dialog, DialogContent, DialogFooter } from "@/components/ui/dialog";
import { Input, Label, Select } from "@/components/ui/form";
import { ApiError, type AppConfig } from "@/pages/movimenti/useTransactions";

import { type BankImport, type BankFormat, useBankFormatMutations, useBankFormats } from "./useDrafts";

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
    <li className="flex flex-wrap items-center gap-2 py-1.5">
      {label === null ? (
        <span className="flex-1">{format.label}</span>
      ) : (
        <Input
          aria-label={t("inbox.import.rename")}
          className="h-8 flex-1"
          value={label}
          maxLength={60}
          onChange={(e) => setLabel(e.target.value)}
        />
      )}
      {label === null ? (
        <Button variant="ghost" size="sm" onClick={() => setLabel(format.label)}>
          {t("inbox.import.rename")}
        </Button>
      ) : (
        <Button
          variant="ghost"
          size="sm"
          disabled={!label.trim()}
          onClick={() =>
            rename.mutate(
              { id, label: label.trim() },
              { onSuccess: () => setLabel(null), onError: fail },
            )
          }
        >
          {t("inbox.import.save")}
        </Button>
      )}
      <Button
        variant="ghost"
        size="sm"
        className="text-danger"
        onClick={() =>
          confirming ? remove.mutate(id, { onError: fail }) : setConfirming(true)
        }
      >
        {t(confirming ? "inbox.import.confirmDelete" : "inbox.import.delete")}
      </Button>
      {error && (
        <span role="alert" className="w-full text-danger">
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
    <Dialog open onOpenChange={(open) => !open && onClose()}>
      <DialogContent title={t("inbox.import.title")} className="max-w-md">
        <form onSubmit={(e) => void submit(e)} className="flex flex-col gap-4">
          <div className="flex flex-col gap-1.5">
            <Label htmlFor={`${ids}-account`}>{t("inbox.import.account")}</Label>
            <Select id={`${ids}-account`} value={account} onChange={(e) => setAccount(e.target.value)}>
              {config.accounts.map((a) => (
                <option key={a.name} value={a.name}>
                  {a.name}
                </option>
              ))}
            </Select>
          </div>
          <div className="flex flex-col gap-1.5">
            <Label htmlFor={`${ids}-format`}>{t("inbox.import.format")}</Label>
            <Select id={`${ids}-format`} value={format} onChange={(e) => setFormat(e.target.value)}>
              <option value="">{t("inbox.import.formatAuto")}</option>
              {(formats.data ?? []).map((f) => (
                <option key={f.name} value={f.name}>
                  {f.label}
                </option>
              ))}
            </Select>
          </div>
          <div className="flex flex-col gap-1.5">
            <Label htmlFor={`${ids}-file`}>{t("inbox.import.file")}</Label>
            <input
              id={`${ids}-file`}
              type="file"
              accept=".xlsx,application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"
              className="text-sm text-muted-foreground file:mr-3 file:rounded-control file:border file:border-input file:bg-card file:px-3 file:py-1.5 file:text-sm file:font-medium file:text-foreground hover:file:bg-muted"
              onChange={(e) => setFile(e.target.files?.[0] ?? null)}
            />
            <span className="text-xs text-muted-foreground">{t("inbox.import.hint")}</span>
          </div>
          {error && (
            <p role="alert" className="text-sm text-danger">
              {error}
            </p>
          )}
          {saved.length > 0 && (
            <details className="text-sm text-muted-foreground">
              <summary className="cursor-pointer hover:text-foreground">{t("inbox.import.saved")}</summary>
              <ul className="mt-1 text-foreground">
                {saved.map((f) => (
                  <SavedFormat key={f.name} format={f} />
                ))}
              </ul>
            </details>
          )}
          <DialogFooter className="mt-0">
            <Button variant="secondary" onClick={onClose}>
              {t("inbox.import.cancel")}
            </Button>
            <Button type="submit" disabled={busy}>
              {t("inbox.import.submit")}
            </Button>
          </DialogFooter>
        </form>
      </DialogContent>
    </Dialog>
  );
}
