import { useTranslation } from "react-i18next";

import { RuleCards } from "./RuleCards";

/** Piano: the plan's rules checked against the ledger (design §8). */
export function PianoPage() {
  const { t } = useTranslation();
  return (
    <div>
      <h1 className="mb-4 text-2xl font-semibold">{t("nav.piano")}</h1>
      <RuleCards />
    </div>
  );
}
