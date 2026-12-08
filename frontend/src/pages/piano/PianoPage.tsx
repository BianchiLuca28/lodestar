import { useTranslation } from "react-i18next";

import { InstrumentPolicy } from "./InstrumentPolicy";
import { NextP3Order } from "./NextP3Order";
import { PlannedExpenses } from "./PlannedExpenses";
import { RuleCards } from "./RuleCards";
import { TrajectoryChart } from "./TrajectoryChart";

/** Piano: the plan's rules checked against the ledger (design §8). */
export function PianoPage() {
  const { t } = useTranslation();
  return (
    <div>
      <h1 className="mb-4 text-2xl font-semibold">{t("nav.piano")}</h1>
      <RuleCards />
      <TrajectoryChart />
      <PlannedExpenses />
      <NextP3Order />
      <InstrumentPolicy />
    </div>
  );
}
