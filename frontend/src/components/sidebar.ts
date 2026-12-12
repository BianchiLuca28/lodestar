import { createContext, useContext, useEffect, useState } from "react";

// The sidebar's state (#226): whether it is shown, and the place under the Chat entry where the
// Chat page puts its conversations while the sidebar is open.

export const SIDEBAR_KEY = "lodestar.sidebar";

export interface SidebarState {
  open: boolean; // shown (desktop); below md the sidebar is the top bar either way
  setOpen: (open: boolean) => void;
  slot: HTMLElement | null; // under the Chat entry; null while hidden or outside the shell
}

export const SidebarContext = createContext<SidebarState>({
  open: false,
  setOpen: () => undefined,
  slot: null,
});

export const useSidebar = () => useContext(SidebarContext);

/** Shown unless the user hid it; the choice is kept in localStorage. */
export function useSidebarOpen(): [boolean, (open: boolean) => void] {
  const [open, setOpen] = useState(() => {
    try {
      return localStorage.getItem(SIDEBAR_KEY) !== "hidden";
    } catch {
      return true;
    }
  });
  useEffect(() => {
    try {
      if (open) localStorage.removeItem(SIDEBAR_KEY);
      else localStorage.setItem(SIDEBAR_KEY, "hidden");
    } catch {
      // storage unavailable: the choice holds for this visit
    }
  }, [open]);
  return [open, setOpen];
}

/** True at the md breakpoint and up, where the sidebar is a side column. */
export function useDesktop(): boolean {
  const query = "(min-width: 768px)";
  const [desktop, setDesktop] = useState(
    () => typeof window.matchMedia !== "function" || window.matchMedia(query).matches,
  );
  useEffect(() => {
    if (typeof window.matchMedia !== "function") return;
    const list = window.matchMedia(query);
    const update = () => setDesktop(list.matches);
    list.addEventListener("change", update);
    return () => list.removeEventListener("change", update);
  }, []);
  return desktop;
}

// Its width (#237): dragged on its edge or moved with the arrow keys, kept in localStorage.
export const WIDTH_KEY = "lodestar.sidebar.width";
export const WIDTH = { min: 208, max: 420, default: 272, step: 16 } as const;

const clamp = (n: number) => Math.min(WIDTH.max, Math.max(WIDTH.min, Math.round(n)));

export function useSidebarWidth(): [number, (width: number) => void] {
  const [width, setWidth] = useState(() => {
    try {
      const stored = Number(localStorage.getItem(WIDTH_KEY));
      return stored ? clamp(stored) : WIDTH.default;
    } catch {
      return WIDTH.default;
    }
  });
  useEffect(() => {
    try {
      if (width === WIDTH.default) localStorage.removeItem(WIDTH_KEY);
      else localStorage.setItem(WIDTH_KEY, String(width));
    } catch {
      // storage unavailable: the width holds for this visit
    }
  }, [width]);
  return [width, (next: number) => setWidth(clamp(next))];
}
