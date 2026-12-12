# Lodestar's look is direction "D", as theme tokens for light and dark

Status: accepted (v0.7, #217).

Until v0.6 the frontend was plain Tailwind utility classes, with no logo or icons. The user compared five directions, rendered in the real app on the fake persona, and chose "D", a mix of a calm minimal look and a warm one: warm off-white surfaces, near-black warm text, a muted clay accent (`#b9532c`), Plus Jakarta Sans, 9px radius for controls and 16px for cards, a faint warm shadow, and a light sidebar where the current page is a white tab. The logo is a four-point guiding star with a small companion star on a clay rounded square.

The look lives in `frontend/src/index.css` as shadcn-style tokens (`background`, `card`, `muted`, `border`, `primary`, `success`, `danger`, `warning`, `sidebar*`…), with values for light in `:root` and for dark in `.dark`. Components use the token classes, so dark mode is only a swap of values. Danger is a crimson at least 30° of hue away from the clay, so a warning never reads as the accent. Every text token passes 4.5:1 contrast on the page and on a card in both themes, and a test checks this. The font is bundled through Fontsource, so nothing is loaded from Google Fonts or a CDN (invariant 4).

To show the new look on every page at once, the pages' Tailwind `gray`, `blue`, `red` and `green` scales are temporarily remapped to D's colours, in light mode only. Each page's v0.7 issue moves it onto the tokens, and the dark-mode issue (#226) removes the remap and forbids raw palette classes.

## Considered Options

- **A · calm** (zinc, indigo, Inter), **B · fintech** (slate, a dark sidebar, violet, Manrope), **C · warm** (stone, terracotta, Nunito), **E** (D with an indigo accent): shown to the user, who found B too cold and preferred D to E.
- **Leaving the pages in the old colours until each is restyled**: cleaner code, but a warm shell next to cold pages for several PRs.
