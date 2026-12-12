import { useState } from "react";
import { useTranslation } from "react-i18next";

import { Button } from "@/components/ui/button";
import { ConfirmDialog } from "@/components/ui/dialog";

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
  return (
    <>
      <Button variant="secondary" size="sm" disabled={busy} className="text-danger" onClick={() => setConfirming(true)}>
        {t("inbox.rejectDuplicates", { count })}
      </Button>
      <ConfirmDialog
        open={confirming}
        onOpenChange={setConfirming}
        message={t("inbox.rejectDuplicatesQuestion", { count })}
        confirmLabel={t("inbox.confirmRejectDuplicates", { count })}
        busy={busy}
        onConfirm={() => {
          setConfirming(false);
          onReject();
        }}
      />
    </>
  );
}
