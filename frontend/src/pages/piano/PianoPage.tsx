import { Pencil, Sparkles } from "lucide-react";
import { useState } from "react";
import { useTranslation } from "react-i18next";
import { useSearchParams } from "react-router";

import { Alert } from "@/components/ui/alert";
import { Button } from "@/components/ui/button";
import { Dialog, DialogContent } from "@/components/ui/dialog";
import { Tabs, TabsContent, TabsList, TabsTrigger } from "@/components/ui/tabs";
import { useConfig } from "@/pages/movimenti/useTransactions";

import { AskPlan } from "./AskPlan";
import { DigestCard } from "./DigestCard";
import { InstrumentPolicy } from "./InstrumentPolicy";
import { NextP3Order } from "./NextP3Order";
import { PlanInterview } from "./PlanInterview";
import { PlannedExpenses } from "./PlannedExpenses";
import { PlanProposalCard } from "./PlanProposalCard";
import { RuleCards } from "./RuleCards";
import { RulesForm } from "./RulesForm";
import { TrajectoryChart } from "./TrajectoryChart";

/** The detail tabs below the summary; the chosen one is kept in the URL (?sezione=…). */
const SECTIONS = ["traiettoria", "spese", "riepilogo", "domande", "strumenti"] as const;
type Section = (typeof SECTIONS)[number];

/** Piano: the plan's rules checked against the ledger (design §8), in two levels (#224): what
 * needs attention always in view (the interview and the proposal while open, the rules, the next
 * P3 order), then the detail in tabs. The Regole form opens in a dialog. */
export function PianoPage() {
  const { t } = useTranslation();
  const [editing, setEditing] = useState(false);
  // null until the user opens or closes it: a first start on the example plan opens it (#196).
  const [interviewing, setInterviewing] = useState<boolean | null>(null);
  const example = useConfig().data?.example_plan ?? false;
  const showInterview = interviewing ?? example;
  const [search, setSearch] = useSearchParams();
  const section: Section = SECTIONS.find((s) => s === search.get("sezione")) ?? "traiettoria";

  return (
    <div>
      <div className="mb-5 flex flex-wrap items-center justify-between gap-3">
        <h1 className="text-2xl font-bold">{t("nav.piano")}</h1>
        <div className="flex flex-wrap gap-2">
          <Button variant="secondary" onClick={() => setInterviewing(true)}>
            <Sparkles size={16} aria-hidden="true" />
            {t("piano.interview.open")}
          </Button>
          <Button onClick={() => setEditing(true)}>
            <Pencil size={16} aria-hidden="true" />
            {t("piano.rulesForm.open")}
          </Button>
        </div>
      </div>

      {example && (
        <Alert tone="warning" role="note" className="mb-5">
          {t("piano.interview.example")}
        </Alert>
      )}
      {showInterview && <PlanInterview onClose={() => setInterviewing(false)} />}
      <PlanProposalCard />

      <Dialog open={editing} onOpenChange={setEditing}>
        <DialogContent title={t("piano.rulesForm.title")} className="max-w-4xl">
          {editing && <RulesForm onClose={() => setEditing(false)} />}
        </DialogContent>
      </Dialog>

      <RuleCards />
      <div className="mb-8">
        <NextP3Order />
      </div>

      <Tabs
        value={section}
        onValueChange={(value) =>
          setSearch(
            (prev) => {
              const next = new URLSearchParams(prev);
              if (value === "traiettoria") next.delete("sezione");
              else next.set("sezione", value);
              return next;
            },
            { replace: true },
          )
        }
      >
        <TabsList aria-label={t("piano.tabs.label")} className="mb-1 flex w-full">
          <TabsTrigger value="traiettoria">{t("piano.tabs.trajectory")}</TabsTrigger>
          <TabsTrigger value="spese">{t("piano.planned.title")}</TabsTrigger>
          <TabsTrigger value="riepilogo">{t("piano.digest.title")}</TabsTrigger>
          <TabsTrigger value="domande">{t("piano.ask.title")}</TabsTrigger>
          <TabsTrigger value="strumenti">{t("piano.policy.title")}</TabsTrigger>
        </TabsList>
        <TabsContent value="traiettoria">
          <TrajectoryChart />
        </TabsContent>
        <TabsContent value="spese">
          <PlannedExpenses />
        </TabsContent>
        <TabsContent value="riepilogo">
          <DigestCard />
        </TabsContent>
        <TabsContent value="domande">
          <AskPlan />
        </TabsContent>
        <TabsContent value="strumenti">
          <InstrumentPolicy />
        </TabsContent>
      </Tabs>
    </div>
  );
}
