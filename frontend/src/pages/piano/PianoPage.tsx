import { useState } from "react";
import { useTranslation } from "react-i18next";

import { AskPlan } from "./AskPlan";
import { DigestCard } from "./DigestCard";
import { InstrumentPolicy } from "./InstrumentPolicy";
import { NextP3Order } from "./NextP3Order";
import { useConfig } from "@/pages/movimenti/useTransactions";

import { PlanInterview } from "./PlanInterview";
import { PlannedExpenses } from "./PlannedExpenses";
import { PlanProposalCard } from "./PlanProposalCard";
import { RuleCards } from "./RuleCards";
import { RulesForm } from "./RulesForm";
import { TrajectoryChart } from "./TrajectoryChart";

/** Piano: the plan's rules checked against the ledger (design §8). */
export function PianoPage() {
  const { t } = useTranslation();
  const [editing, setEditing] = useState(false);
  // null until the user opens or closes it: a first start on the example plan opens it (#196).
  const [interviewing, setInterviewing] = useState<boolean | null>(null);
  const example = useConfig().data?.example_plan ?? false;
  const showInterview = interviewing ?? example;
  return (
    <div>
      <div className="mb-4 flex items-center justify-between">
        <h1 className="text-2xl font-semibold">{t("nav.piano")}</h1>
        <div className="flex gap-2">
          <button
            type="button"
            className="rounded border border-blue-700 px-3 py-2 text-sm text-blue-800"
            onClick={() => setInterviewing(true)}
          >
            {t("piano.interview.open")}
          </button>
          <button
            type="button"
            className="rounded bg-blue-700 px-3 py-2 text-sm text-white"
            onClick={() => setEditing(true)}
          >
            {t("piano.rulesForm.open")}
          </button>
        </div>
      </div>
      {example && (
        <p
          className="mb-4 rounded border border-amber-300 bg-amber-50 p-3 text-sm"
          role="note"
        >
          {t("piano.interview.example")}
        </p>
      )}
      {showInterview && (
        <PlanInterview onClose={() => setInterviewing(false)} />
      )}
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
