# UX/UI direction

Internal beta is a personal risk desk: you type what you hold, and it tells you how those positions
behave together and what one more stock would do to them. The people using it read numbers closely
and come back to the same screens often. The design should feel like a well-kept instrument: calm,
dense where data is dense, and never in the way.

## Direction

- **Data first, chrome last.** Surfaces are quiet dark greys; the colour budget goes to meaning
  (gain, loss, caution, the one accent for "you are here"). Decoration that carries no information
  goes.
- **Everything reachable, nothing hidden by width.** No control or column is ever clipped. Narrow
  screens get a different layout (cards, stacked rows), not a cropped wide one.
- **Readable at a glance.** Labels are sentence case and meet contrast (ink-3 is the floor for any
  text you are meant to read). Numbers use tabular figures, a real minus sign and an explicit sign
  on changes.
- **States speak plainly.** Loading shows the shape of what is coming; errors say what failed and
  what to do; empty screens invite the next action.

## Decisions

| Area | Decision | Why |
| --- | --- | --- |
| Navigation | The five sections live in the sticky header as a segmented tab bar from 768px up, and in a fixed bottom dock (icon plus short label) below 768px. WAI-ARIA tabs: arrow keys, Home and End move between tabs. | The old bar sat mid-page and scrolled sideways on phones, hiding "Test a stock". A dock keeps all four in thumb reach; a sticky header keeps them in reach on long pages. |
| Tab names | My portfolio, Savings funds, Analysis, Find a stock, Test a stock (dock: Portfolio, Savings, Analysis, Find, Test). Sentence case. | Same words as before, so nobody relearns; short forms fit a 5-up dock at 320px. Savings funds sits next to My portfolio because it feeds it. |
| Colour tokens | CSS variables in `index.css`, exposed to Tailwind as `surface-0..3`, `line`, `ink-1..4`, `accent`, `gain`, `loss`, `caution`. | One place to change a colour; opacity modifiers still work (`bg-surface-0/90`). Replaces dozens of one-off `white/[0.03]` and `#1a1d24` values. |
| Type | IBM Plex Sans for text, IBM Plex Mono for tickers and figures in tables, bundled (latin subset, 400/500/600) so there is no font request to a third party. Scale: 11 caption, 12 label, 14 body, 15 section title, 20 figure, 28 hero figure. Tabular figures everywhere. | Inter was named in CSS but never loaded, so each device fell back to its own system font. Plex has true tabular figures and a matching mono for tickers. |
| Section titles | Sentence case, plain words ("Where your risk comes from" for MCTR, "How your holdings move together" for the correlation matrix); the info tooltip keeps the technical term. No all-caps eyebrows. | Tracked caps at 11px read as decoration and were hard to scan. |
| Contrast | Readable text never goes below `ink-3` (#8a94a3, about 6:1 on cards). `ink-4` is for disabled states and decoration only. | Labels in `#4a5568` measured about 2.4:1 and were hard to read. |
| Focus | Every interactive element shows a 2px accent ring on keyboard focus (`focus-visible`). | Inputs and tabs had no visible focus, or the browser default only. |
| States | One component per job: `Skeleton` while loading (shape of the result plus one line saying what is happening), `ErrorNotice` for failures (what failed, the server's own reason, the usual fix, Try again), `EmptyState` with the action that fills it, `DataProviderBusy` for the 503 rate limit. | Errors read "Error: 400 Bad Request" and threw away the server's reason; empty screens were grey sentences with no way forward. |
| Expensive actions | Heavy analyses run on an explicit pick (list choice, Enter, button), never per keystroke. | Each candidate analysis pulls years of prices for every holding and hits the data provider's rate limit. |
| Layout by width | Phones (< 768px) get their own pattern where a table would clip: cards for the screener, a second line in the holdings table, stacked tiles. Remaining wide tables scroll inside their card with a sticky first column and a faded edge. | Nothing is cut off, and the scroll is visible when it happens. |
| Motion | Only on response to an action (tab change fade, expand). Respect `prefers-reduced-motion`. | Staggered entrance animations on every card delayed reading. |

The audit that led here, with each issue and its fix, is in [ux-audit.md](ux-audit.md).
