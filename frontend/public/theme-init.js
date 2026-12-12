// Sets the theme before the app renders, so the page never flashes the wrong one (#226).
// Same key and rule as src/lib/theme.ts.
(function () {
  var choice = null;
  try {
    choice = localStorage.getItem("lodestar.theme");
  } catch (e) {}
  var dark =
    choice === "dark" ||
    (choice !== "light" &&
      window.matchMedia &&
      window.matchMedia("(prefers-color-scheme: dark)").matches);
  var root = document.documentElement;
  if (dark) root.classList.add("dark");
  root.style.colorScheme = dark ? "dark" : "light";
  var meta = document.querySelector('meta[name="theme-color"]');
  if (meta) meta.setAttribute("content", dark ? "#1a1714" : "#fcfbf9");
})();
