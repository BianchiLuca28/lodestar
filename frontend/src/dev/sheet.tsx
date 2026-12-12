// Development only (#218): `pnpm dev`, then open /components.html. Not part of the build, which
// starts from index.html alone; the app keeps its six pages (ADR 0014).
import { StrictMode } from "react";
import { createRoot } from "react-dom/client";

import "@fontsource-variable/plus-jakarta-sans";
import "@/i18n";
import "@/index.css";

import { ComponentSheet } from "./ComponentSheet";

const root = document.getElementById("root");
if (!root) throw new Error("Missing #root element");
if (new URLSearchParams(window.location.search).get("theme") === "dark") {
  document.documentElement.classList.add("dark");
}

createRoot(root).render(
  <StrictMode>
    <ComponentSheet />
  </StrictMode>,
);
