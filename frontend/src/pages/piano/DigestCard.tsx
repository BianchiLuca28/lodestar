import { useId } from "react";
import { useTranslation } from "react-i18next";

import { formatDate } from "@/lib/format";

import { useDigest } from "./usePlan";

/** Piano's latest monthly digest (#172), the text exactly as it went out on Telegram. */
export function DigestCard() {
  const { t } = useTranslation();
  const titleId = useId();
  const digest = useDigest();
  const d = digest.data;

  return (
    <section className="mb-8" aria-labelledby={titleId}>
      <h2 id={titleId} className="mb-2 text-lg font-semibold">
        {t("piano.digest.title")}
      </h2>
      {digest.isError && (
        <p className="text-red-700">{t("piano.digest.error")}</p>
      )}
      {digest.isPending && (
        <p className="text-gray-500">{t("piano.loading")}</p>
      )}
      {digest.isSuccess && !d && (
        <p className="text-gray-500">{t("piano.digest.none")}</p>
      )}
      {d && (
        <article className="max-w-xl rounded border border-gray-200 p-3 text-sm">
          <p className="mb-2 text-xs text-gray-500">
            {d.sent_at
              ? t("piano.digest.sent", {
                  date: formatDate(d.sent_at.slice(0, 10)),
                })
              : t("piano.digest.notSent", {
                  date: formatDate(d.built_at.slice(0, 10)),
                })}
          </p>
          <p className="whitespace-pre-line text-gray-800">{d.text}</p>
        </article>
      )}
    </section>
  );
}
