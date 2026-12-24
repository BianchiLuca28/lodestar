import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { Menu, PanelLeftClose, PanelLeftOpen, X } from "lucide-react";
import {
  type CSSProperties,
  type KeyboardEvent,
  type PointerEvent as ReactPointerEvent,
  useId,
  useRef,
  useState,
} from "react";
import { useTranslation } from "react-i18next";
import { BrowserRouter, MemoryRouter, Route, Routes } from "react-router";

import "@/i18n";
import { Logo } from "@/components/Logo";
import { Nav } from "@/components/Nav";
import { SidebarContext, useDesktop, useSidebarOpen, useSidebarWidth, WIDTH } from "@/components/sidebar";
import { RestartingBanner } from "@/components/RestartingBanner";
import { StartupError } from "@/components/StartupError";
import { StatusBadge } from "@/components/StatusBadge";
import { useHealth } from "@/components/useHealth";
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
  const [width, setWidth] = useSidebarWidth();
  return (
    <aside
      style={{ "--sidebar-w": `${width}px` } as CSSProperties}
      className="@container sticky top-0 z-10 flex flex-col border-b border-border bg-sidebar md:h-screen md:w-(--sidebar-w) md:shrink-0 md:border-r md:border-b-0"
    >
      <ResizeHandle width={width} onResize={setWidth} />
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
        <div ref={onSlot} className="hidden min-h-0 flex-1 flex-col overflow-y-auto pr-1.5 md:flex" />
        <div className="mt-auto flex flex-col gap-3 px-2">
          <ThemeToggle />
          <StatusBadge />
        </div>
      </div>
    </aside>
  );
}

/** The sidebar's right edge (#237): drag it, or focus it and use the arrow keys; a double click
 * goes back to the default width. */
function ResizeHandle({ width, onResize }: { width: number; onResize: (width: number) => void }) {
  const { t } = useTranslation();
  const start = (event: ReactPointerEvent<HTMLDivElement>) => {
    event.preventDefault();
    const from = event.clientX - width;
    const move = (e: PointerEvent) => onResize(e.clientX - from);
    const stop = () => {
      window.removeEventListener("pointermove", move);
      window.removeEventListener("pointerup", stop);
      document.body.style.removeProperty("cursor");
      document.body.style.removeProperty("user-select");
    };
    document.body.style.cursor = "col-resize";
    document.body.style.userSelect = "none";
    window.addEventListener("pointermove", move);
    window.addEventListener("pointerup", stop);
  };
  const keys = (event: KeyboardEvent<HTMLDivElement>) => {
    const by = { ArrowLeft: -WIDTH.step, ArrowRight: WIDTH.step }[event.key];
    if (by) {
      event.preventDefault();
      onResize(width + by);
    } else if (event.key === "Home" || event.key === "End") {
      event.preventDefault();
      onResize(event.key === "Home" ? WIDTH.min : WIDTH.max);
    }
  };
  return (
    <div
      role="separator"
      aria-orientation="vertical"
      aria-label={t("nav.resize")}
      aria-valuenow={width}
      aria-valuemin={WIDTH.min}
      aria-valuemax={WIDTH.max}
      tabIndex={0}
      title={t("nav.resize")}
      onPointerDown={start}
      onKeyDown={keys}
      onDoubleClick={() => onResize(WIDTH.default)}
      className="absolute inset-y-0 -right-1 z-20 hidden w-2 cursor-col-resize md:block hover:bg-primary/30 focus-visible:bg-primary/40 focus-visible:outline-none"
    />
  );
}

function Layout() {
  const { t } = useTranslation();
  const health = useHealth().data;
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
            <RestartingBanner />
            {health?.status === "error" ? (
              <StartupError problems={health.problems} />
            ) : (
              <Routes>
                {PAGES.map(({ key, path, Component }) => (
                  <Route key={key} path={path} element={<Component />} />
                ))}
              </Routes>
            )}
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
