import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { Menu, X } from "lucide-react";
import { useId, useState } from "react";
import { useTranslation } from "react-i18next";
import { BrowserRouter, MemoryRouter, Route, Routes } from "react-router";

import "@/i18n";
import { Logo } from "@/components/Logo";
import { Nav } from "@/components/Nav";
import { StatusBadge } from "@/components/StatusBadge";
import { PAGES } from "@/pages";

/** The sidebar (ADR 0034): logo, the six pages, and the status at the bottom. Below `md` it is a
 * top bar whose menu button opens the pages; choosing one closes it. */
function Sidebar() {
  const { t } = useTranslation();
  const [open, setOpen] = useState(false);
  const menuId = useId();
  return (
    <aside className="sticky top-0 z-10 flex flex-col border-b border-border bg-sidebar md:h-screen md:w-60 md:shrink-0 md:border-r md:border-b-0">
      <div className="flex items-center justify-between gap-2 px-4 py-3 md:px-5 md:pt-5 md:pb-6">
        <div className="flex items-center gap-2.5">
          <Logo />
          <span className="text-lg font-bold tracking-tight text-foreground">Lodestar</span>
        </div>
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
        className="hidden flex-1 flex-col gap-6 px-3 pb-4 data-[open=true]:flex md:flex"
      >
        <Nav onNavigate={() => setOpen(false)} />
        <div className="mt-auto px-2">
          <StatusBadge />
        </div>
      </div>
    </aside>
  );
}

function Layout() {
  return (
    <div className="min-h-screen md:flex">
      <Sidebar />
      <main className="min-w-0 flex-1 px-4 py-5 md:px-8 md:py-7">
        <div className="mx-auto max-w-6xl">
          <Routes>
            {PAGES.map(({ key, path, Component }) => (
              <Route key={key} path={path} element={<Component />} />
            ))}
          </Routes>
        </div>
      </main>
    </div>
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
