import { useTranslation } from "react-i18next";

import { Logo } from "@/components/Logo";
import { Alert } from "@/components/ui/alert";
import { Card } from "@/components/ui/card";

import type { HealthResponse } from "./useHealth";

/**
 * Error mode (#259, ADR 0036): config/ is invalid or the database update failed, so the backend
 * started without the app. Instead of six pages that would each fail, one page says what is
 * wrong: each problem with its file and field, and to fix it and restart.
 */
export function StartupError({ problems }: { problems: HealthResponse["problems"] }) {
  const { t } = useTranslation();
  return (
    <section aria-labelledby="startup-error" className="mx-auto max-w-3xl space-y-5 py-10">
      <div className="flex items-center gap-3">
        <Logo size={36} />
        <h1 id="startup-error" className="text-2xl font-bold">
          {t("startup.title")}
        </h1>
      </div>
      <Alert tone="danger">{t("startup.intro")}</Alert>
      <Card className="p-5">
        <ul aria-label={t("startup.problems")} className="space-y-4">
          {(problems ?? []).map((problem, i) => (
            <li key={`${problem.file ?? ""}-${String(i)}`} className="space-y-1">
              <p className="text-sm font-semibold text-foreground">
                {problem.file ?? t("startup.unknownFile")}
                {problem.field && (
                  <span className="font-normal text-muted-foreground"> · {problem.field}</span>
                )}
              </p>
              <pre className="whitespace-pre-wrap break-words rounded-control bg-muted p-3 text-xs text-foreground">
                {problem.message}
              </pre>
            </li>
          ))}
        </ul>
      </Card>
      <p className="text-sm text-muted-foreground">{t("startup.fix")}</p>
    </section>
  );
}
