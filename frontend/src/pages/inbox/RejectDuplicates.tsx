import { useState } from "react";
import { useTranslation } from "react-i18next";

/**
 * Rejects every draft flagged as a possible duplicate, after a confirmation: the mirror of
 * "Approva tutte", which leaves them behind. A rejected draft can't be brought back from the
 * Inbox, so the first click only asks.
 */
export function RejectDuplicates({
  count,
  busy,
  onReject,
}: {
  count: number;
  busy: boolean;
  onReject: () => void;
}) {
  const { t } = useTranslation();
  const [confirming, setConfirming] = useState(false);
  if (count === 0) return null;
  const style = "rounded border px-3 py-1.5 text-sm disabled:opacity-50";
  if (!confirming)
    return (
      <button
        type="button"
        disabled={busy}
        className={`${style} border-red-300 text-red-700 hover:bg-red-50`}
        onClick={() => setConfirming(true)}
      >
        {t("inbox.rejectDuplicates", { count })}
      </button>
    );
  return (
    <span className="flex items-center gap-2">
      <button
        type="button"
        disabled={busy}
        className={`${style} border-red-700 bg-red-700 text-white`}
        onClick={() => {
          setConfirming(false);
          onReject();
        }}
      >
        {t("inbox.confirmRejectDuplicates", { count })}
      </button>
      <button
        type="button"
        className={`${style} border-gray-300 hover:bg-gray-50`}
        onClick={() => setConfirming(false)}
      >
        {t("inbox.cancel")}
      </button>
    </span>
  );
}
