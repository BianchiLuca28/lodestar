import { act, fireEvent, render, screen } from "@testing-library/react";
import { readFileSync } from "node:fs";
import { resolve } from "node:path";

import "@/i18n";
import { THEME_KEY } from "@/lib/theme";

import { ThemeToggle } from "./ThemeToggle";

type Listener = () => void;

/** A matchMedia whose dark preference the test can flip. */
function mockSystem(dark: boolean) {
  const listeners: Listener[] = [];
  const query = {
    matches: dark,
    addEventListener: (_: string, l: Listener) => listeners.push(l),
    removeEventListener: (_: string, l: Listener) => listeners.splice(listeners.indexOf(l), 1),
  };
  window.matchMedia = vi.fn(() => query) as unknown as typeof window.matchMedia;
  return {
    flip(next: boolean) {
      query.matches = next;
      listeners.forEach((l) => l());
    },
  };
}

const isDark = () => document.documentElement.classList.contains("dark");

afterEach(() => {
  localStorage.clear();
  document.documentElement.classList.remove("dark");
});

it("follows the system by default, live", () => {
  const system = mockSystem(false);
  render(<ThemeToggle />);
  expect(screen.getByRole("button", { name: "Sistema" })).toHaveAttribute("aria-pressed", "true");
  expect(isDark()).toBe(false);
  act(() => system.flip(true));
  expect(isDark()).toBe(true);
});

it("a choice is applied and kept; Sistema forgets it", () => {
  mockSystem(false);
  render(<ThemeToggle />);
  fireEvent.click(screen.getByRole("button", { name: "Scuro" }));
  expect(isDark()).toBe(true);
  expect(localStorage.getItem(THEME_KEY)).toBe("dark");
  fireEvent.click(screen.getByRole("button", { name: "Chiaro" }));
  expect(isDark()).toBe(false);
  expect(localStorage.getItem(THEME_KEY)).toBe("light");
  fireEvent.click(screen.getByRole("button", { name: "Sistema" }));
  expect(localStorage.getItem(THEME_KEY)).toBeNull();
});

it("a stored choice wins over the system and survives a reload", () => {
  mockSystem(true);
  localStorage.setItem(THEME_KEY, "light");
  render(<ThemeToggle />);
  expect(screen.getByRole("button", { name: "Chiaro" })).toHaveAttribute("aria-pressed", "true");
  expect(isDark()).toBe(false);
});

it("the init script sets the class before React, from storage or the system", () => {
  const script = readFileSync(resolve(__dirname, "../../public/theme-init.js"), "utf-8");
  mockSystem(true);
  new Function(script)();
  expect(isDark()).toBe(true);
  document.documentElement.classList.remove("dark");
  localStorage.setItem(THEME_KEY, "light");
  new Function(script)();
  expect(isDark()).toBe(false);
  expect(readFileSync(resolve(__dirname, "../../index.html"), "utf-8")).toContain(
    '<script src="/theme-init.js"></script>',
  );
});
