import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { Menu, PanelLeftClose, PanelLeftOpen, X } from "lucide-react";
import { useId, useRef, useState } from "react";
import { useTranslation } from "react-i18next";
import { BrowserRouter, MemoryRouter, Route, Routes } from "react-router";

import "@/i18n";
import { Logo } from "@/components/Logo";
import { Nav } from "@/components/Nav";
import { SidebarContext, useDesktop, useSidebarOpen } from "@/components/sidebar";
import { StatusBadge } from "@/components/StatusBadge";
import { ThemeToggle } from "@/components/ThemeToggle";
import { cn } from "@/lib/utils";
import { PAGES } from "@/pages";

/** The sidebar (ADR 0034): logo, the six pages, the theme and the status at the bottom. On a
 * desktop it can be hidden (#226) and a floating button brings it back; below `md` it is a top bar
 * whose menu button opens the pages, and choosing one closes it. */
function Sidebar({ onHide, onSlot }: { onHide: () => void; onSlot: (el: HTMLElement | null) => void }) {
  const { t } = useTranslation();
  const [open, setOpen] = useState(false);
  const menuId = useId();
  return (
    <aside className="sticky top-0 z-10 flex flex-col border-b border-border bg-sidebar md:h-screen md:w-64 md:shrink-0 md:border-r md:border-b-0">
      <div className="flex items-center justify-between gap-2 px-4 py-3 md:px-5 md:pt-5 md:pb-6">
        <div className="flex items-center gap-2.5">
          <Logo />
          <span className="text-lg font-bold tracking-tight text-foreground">Lodestar</span>
        </div>
        <button
          type="button"
          className="hidden rounded-control p-2 text-sidebar-foreground hover:bg-sidebar-hover md:block"
          aria-label={t("nav.hideMenu")}
          title={t("nav.hideMenu")}
          onClick={onHide}
        >
          <PanelLeftClose size={18} aria-hidden="true" />
        </button>
        <button
          type="button"
          className="rounded-control p-2 text-sidebar-foreground hover:bg-sidebar-hover md:hidden"
          aria-expanded={open}
          aria-controls={menuId}
          aria-label={t(open ? "nav.closeMenu" : "nav.openMenu")}
          onClick={() => setOpen((o) => !o)}
        >
          {open ? <X size={20} aria-hidden="true" /> : <Menu size={20} aria-hidden="true" />}
        </button>
      </div>
      <div
        id={menuId}
        data-open={open}
        className="hidden min-h-0 flex-1 flex-col gap-4 px-3 pb-4 data-[open=true]:flex md:flex"
      >
        <Nav onNavigate={() => setOpen(false)} />
        {/* Chat's conversations land here, under its entry, while the sidebar is shown (#226) */}
        <div ref={onSlot} className="hidden min-h-0 flex-1 flex-col overflow-y-auto md:flex" />
        <div className="mt-auto flex flex-col gap-3 px-2">
          <ThemeToggle />
          <StatusBadge />
        </div>
      </div>
    </aside>
  );
}

function Layout() {
  const { t } = useTranslation();
  const [open, setOpen] = useSidebarOpen();
  const [slot, setSlot] = useState<HTMLElement | null>(null);
  const desktop = useDesktop();
  const show = useRef<HTMLButtonElement>(null);
  const hide = () => {
    setOpen(false);
    setSlot(null);
    // keep the keyboard focus on the button that brings it back
    requestAnimationFrame(() => show.current?.focus());
  };
  const shown = open || !desktop;
  return (
    <SidebarContext.Provider value={{ open: shown && desktop, setOpen, slot: shown && desktop ? slot : null }}>
      <div className="min-h-screen md:flex">
        {shown ? (
          <Sidebar onHide={hide} onSlot={setSlot} />
        ) : (
          <button
            ref={show}
            type="button"
            className="fixed top-4 left-4 z-20 rounded-control border border-border bg-card p-2 text-foreground shadow-card hover:bg-muted"
            aria-label={t("nav.showMenu")}
            title={t("nav.showMenu")}
            onClick={() => setOpen(true)}
          >
            <PanelLeftOpen size={18} aria-hidden="true" />
          </button>
        )}
        <main className={cn("min-w-0 flex-1 px-4 py-5 md:px-8 md:py-7", !shown && "md:pl-20")}>
          <div className="mx-auto max-w-6xl">
            <Routes>
              {PAGES.map(({ key, path, Component }) => (
                <Route key={key} path={path} element={<Component />} />
              ))}
            </Routes>
          </div>
        </main>
      </div>
    </SidebarContext.Provider>
  );
}

/** App shell. Pass `initialPath` to render in memory (tests); omit it to use the browser URL. */
export function App({ initialPath }: { initialPath?: string }) {
  const [client] = useState(() => new QueryClient());
  return (
    <QueryClientProvider client={client}>
      {initialPath === undefined ? (
        <BrowserRouter>
          <Layout />
        </BrowserRouter>
      ) : (
        <MemoryRouter initialEntries={[initialPath]}>
          <Layout />
        </MemoryRouter>
      )}
    </QueryClientProvider>
  );
}
