import {
  ArrowLeftRight,
  Inbox,
  LayoutDashboard,
  type LucideIcon,
  MessageCircle,
  PieChart,
  Target,
} from "lucide-react";
import { useTranslation } from "react-i18next";
import { NavLink } from "react-router";

import { PAGES } from "@/pages";
import { usePendingDrafts } from "@/pages/inbox/useDrafts";
import { cn } from "@/lib/utils";

const ICONS: Record<string, LucideIcon> = {
  panoramica: LayoutDashboard,
  inbox: Inbox,
  movimenti: ArrowLeftRight,
  portafoglio: PieChart,
  piano: Target,
  chat: MessageCircle,
};

/** The six pages (ADR 0014), each with its icon; Inbox shows how many drafts wait. */
export function Nav({ onNavigate }: { onNavigate?: () => void }) {
  const { t } = useTranslation();
  const pending = usePendingDrafts().data?.length ?? 0;
  return (
    <nav aria-label={t("nav.main")} className="flex flex-col gap-0.5">
      {PAGES.map((page) => {
        const Icon = ICONS[page.key] ?? LayoutDashboard;
        return (
          <NavLink
            key={page.key}
            to={page.path}
            end
            onClick={onNavigate}
            className={({ isActive }) =>
              cn(
                "flex items-center gap-3 rounded-control px-3 py-2 text-sm transition-colors",
                "focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-ring",
                isActive
                  ? "bg-sidebar-active font-semibold text-sidebar-active-foreground shadow-card ring-1 ring-sidebar-active-ring"
                  : "text-sidebar-foreground hover:bg-sidebar-hover",
              )
            }
          >
            <Icon size={18} strokeWidth={1.8} aria-hidden="true" />
            <span className="flex-1">{t(`nav.${page.key}`)}</span>
            {page.key === "inbox" && pending > 0 && (
              <span
                className="rounded-full bg-primary px-2 text-xs font-semibold text-primary-foreground tabular-nums"
                title={t("inbox.pendingCount", { count: pending })}
              >
                {pending}
              </span>
            )}
          </NavLink>
        );
      })}
    </nav>
  );
}
