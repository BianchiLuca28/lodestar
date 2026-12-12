# Frontend

React + TypeScript (strict), Vite, `pnpm`. TanStack Query for server state, TanStack Table for tables, Tailwind + shadcn/ui for components, Recharts for charts, i18next for strings. Tests with Vitest + Testing Library; lint with ESLint.

## Pages

Exactly six routes, one folder each under `src/pages/`:

| Route | Page | Purpose |
| --- | --- | --- |
| `/inbox` | Inbox | Review and edit drafts, approve or reject |
| `/movimenti` | Movimenti | The ledger: filter, add, edit, export, balance checks |
| `/` | Panoramica | Month and year at a glance |
| `/portafoglio` | Portafoglio | Buckets vs target, positions, trades |
| `/piano` | Piano | Rule status, planned expenses, Regole form |
| `/chat` | Chat | Questions with cited sources |

A new feature becomes a section of one of these pages.

## Conventions

- **API types** are generated from the backend's OpenAPI schema (`pnpm gen:api`); never hand-write request or response types.
- **Strings** go through `t('page.key')`; `src/i18n/it.json` is the default, `en.json` mirrors it.
- **Money and dates** go through `src/lib/format.ts` (`Intl.NumberFormat('it-IT', { style: 'currency', currency: 'EUR' })`, `dd/MM/yyyy`).
- **Date inputs** use `src/components/DateField.tsx` (typed `dd/mm/yyyy`, calendar in Italian), never `<input type="date">` or `type="month"`: those follow the browser's language. A test fails if one appears.
- **Colours, radii and shadows come from the theme tokens** in `src/index.css` (ADR 0034): `bg-background`, `bg-card`, `text-muted-foreground`, `border-border`, `bg-primary`, `text-danger`, `rounded-control`, `rounded-card`, `shadow-card`… No code under `src/` uses Tailwind palette classes (`gray-*`, `blue-*`, `red-*`…) or hex colours: `src/tokens.test.ts` fails if one appears (exceptions: `index.css`, the logo, the dev component sheet). Dark mode is the `.dark` values of the same tokens (#226); the theme choice and the sidebar's shown/hidden state live in `src/lib/theme.ts` and `src/components/sidebar.ts`. Icons come from `lucide-react`, with `aria-hidden` when a label is next to them.
- **Shared components** live in `src/components/ui/` (shadcn-style, #218): `Button`, `Input`/`Textarea`/`Select`/`Checkbox`/`Label` (native controls, styled), `Card`, `Badge`/`StatusPill`, `Alert`, `Segmented`, `Tabs`, `Dialog`/`ConfirmDialog`, `Popover`, `Tooltip`, `Table`, `EmptyState`, `Skeleton`. Pages build on them instead of styling raw elements; a status always shows its words, never colour alone. To review them in light and dark, run `pnpm dev` and open `/components.html` (`?theme=dark`); that page is for development only and is not in the build.
- **Each page has one primary action**, placed top right.
- **Charts** answer one question each, stated in the chart title as a sentence. Colours come from `src/lib/chartTheme.ts` (`SERIES`, `colorsFor` over the full list of entities, so a filter never repaints); grid, axes, lines and bars spread the presets in `src/components/chart/presets.ts`; the tooltip is `<Tooltip content={<ChartTooltip … />} />` and the legend `ChartLegend` (two or more series). Status colours (danger, success, warning) never mark a series.
- Server state lives in TanStack Query; local UI state in components. No global store until a real need appears.
