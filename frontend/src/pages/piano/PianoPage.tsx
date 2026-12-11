import { useState } from "react";
import { useTranslation } from "react-i18next";

import { AskPlan } from "./AskPlan";
import { DigestCard } from "./DigestCard";
import { InstrumentPolicy } from "./InstrumentPolicy";
import { NextP3Order } from "./NextP3Order";
import { PlannedExpenses } from "./PlannedExpenses";
import { PlanProposalCard } from "./PlanProposalCard";
import { RuleCards } from "./RuleCards";
import { RulesForm } from "./RulesForm";
import { TrajectoryChart } from "./TrajectoryChart";

/** Piano: the plan's rules checked against the ledger (design §8). */
export function PianoPage() {
  const { t } = useTranslation();
  const [editing, setEditing] = useState(false);
  return (
    <div>
      <div className="mb-4 flex items-center justify-between">
        <h1 className="text-2xl font-semibold">{t("nav.piano")}</h1>
        <button
          type="button"
          className="rounded bg-blue-700 px-3 py-2 text-sm text-white"
          onClick={() => setEditing(true)}
        >
          {t("piano.rulesForm.open")}
        </button>
      </div>
      {editing && <RulesForm onClose={() => setEditing(false)} />}
      <PlanProposalCard />
      <RuleCards />
      <DigestCard />
      <AskPlan />
      <TrajectoryChart />
      <PlannedExpenses />
      <NextP3Order />
      <InstrumentPolicy />
    </div>
  );
}
