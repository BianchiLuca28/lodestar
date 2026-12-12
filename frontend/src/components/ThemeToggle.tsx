import { Monitor, Moon, Sun } from "lucide-react";
import { useTranslation } from "react-i18next";

import { type ThemeChoice, useTheme } from "@/lib/theme";
import { cn } from "@/lib/utils";

const OPTIONS: { value: ThemeChoice; Icon: typeof Sun }[] = [
  { value: "system", Icon: Monitor },
  { value: "light", Icon: Sun },
  { value: "dark", Icon: Moon },
];

/** "Sistema", "Chiaro" or "Scuro", in the sidebar footer (#226). */
export function ThemeToggle() {
  const { t } = useTranslation();
  const [choice, setChoice] = useTheme();
  return (
    <div
      role="group"
      aria-label={t("theme.label")}
      className="inline-flex w-full rounded-control border border-border bg-muted p-0.5"
    >
      {OPTIONS.map(({ value, Icon }) => (
        <button
          key={value}
          type="button"
          aria-pressed={choice === value}
          aria-label={t(`theme.${value}`)}
          title={t(`theme.${value}`)}
          onClick={() => setChoice(value)}
          className={cn(
            "flex flex-1 items-center justify-center gap-1.5 rounded-[7px] px-2 py-1 text-xs transition-colors",
            "focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring",
            choice === value
              ? "bg-card font-medium text-foreground shadow-card"
              : "text-muted-foreground hover:text-foreground",
          )}
        >
          <Icon size={13} aria-hidden="true" />
          {/* icons only when the sidebar is narrow (#237); the name stays in aria-label */}
          <span aria-hidden="true" className="hidden @[15.5rem]:inline">
            {t(`theme.${value}`)}
          </span>
        </button>
      ))}
    </div>
  );
}
