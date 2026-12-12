# Lodestar's look is direction "D", as theme tokens for light and dark

Status: accepted (v0.7, #217).

Until v0.6 the frontend was plain Tailwind utility classes, with no logo or icons. The user compared five directions, rendered in the real app on the fake persona, and chose "D", a mix of a calm minimal look and a warm one: warm off-white surfaces, near-black warm text, a muted clay accent (`#b9532c`), Plus Jakarta Sans, 9px radius for controls and 16px for cards, a faint warm shadow, and a light sidebar where the current page is a white tab. The logo is a four-point guiding star with a small companion star on a clay rounded square.

The look lives in `frontend/src/index.css` as shadcn-style tokens (`background`, `card`, `muted`, `border`, `primary`, `success`, `danger`, `warning`, `sidebar*`…), with values for light in `:root` and for dark in `.dark`. Components use the token classes, so dark mode is only a swap of values. Danger is a crimson at least 30° of hue away from the clay, so a warning never reads as the accent. Every text token passes 4.5:1 contrast on the page and on a card in both themes, and a test checks this. The font is bundled through Fontsource, so nothing is loaded from Google Fonts or a CDN (invariant 4).

To show the new look on every page at once, the pages' Tailwind `gray`, `blue`, `red` and `green` scales were temporarily remapped to D's colours, in light mode only, while each page moved onto the tokens. #226 removed the remap. A test now fails if any file under `src/` uses a palette class or a hex colour; the exceptions are the theme in `index.css`, the logo (it keeps its brand colours in both themes) and the dev-only component sheet.

Dark mode (#226) follows the system by default, with "Sistema", "Chiaro" and "Scuro" in the sidebar footer. A choice is kept in `localStorage` (`lodestar.theme`). `public/theme-init.js`, loaded in the `<head>` before React, sets the `dark` class and `color-scheme` from the same key and rule, so the page never flashes the wrong theme. It is an external file rather than inline code, so a strict content policy can be added later. On a desktop the sidebar can be hidden completely (`lodestar.sidebar`), and a floating button brings it back. While it is shown, the Chat page puts its conversations and course files in it, under the Chat entry; while it is hidden, they sit in a column of their own beside the conversation.

## Charts (#219)

Charts use six categorical slots in a fixed order, starting from the clay: clay, blue, green, violet, gold, rose (light `#b9532c #2b6fb0 #3f8a47 #7552b8 #c08a12 #c4507e`, dark `#d97a50 #4f8fd0 #5ea860 #9479d8 #c4911f #dc6f9b`), as `--chart-1…6`. The order was checked with the dataviz validator against the card surface: neighbouring colours stay apart for colour-blind readers (worst ΔE 14.8 light, 13.2 dark; target 8) and in normal vision (20.0 and 18.9; floor 15), and every slot reaches 3:1 contrast. It is checked for neighbours (stacks, bars, lines, adjacent slices), not for every pair at once, so a scatter-like chart would show at most three series. An entity keeps its colour by its place in the full list (`colorsFor`), so hiding one never repaints the others; past six, series fold into a neutral "other". Status colours stay reserved for status, and a single-series magnitude uses the primary colour alone. Grid, axes, tooltip and legend are shared (`src/components/chart/`).

## Considered Options

- **A · calm** (zinc, indigo, Inter), **B · fintech** (slate, a dark sidebar, violet, Manrope), **C · warm** (stone, terracotta, Nunito), **E** (D with an indigo accent): shown to the user, who found B too cold and preferred D to E.
- **Leaving the pages in the old colours until each is restyled**: cleaner code, but a warm shell next to cold pages for several PRs.
