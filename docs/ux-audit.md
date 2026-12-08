# UX/UI audit, December 2026

Walked every tab on the live site with a 5-holding portfolio
(`?h=AAPL:5,MSFT:3,VOO:10,NVDA:4,TLT:8`) at 1440, 1024, 768 and 390px, plus the ticker search,
candidate analysis (GOOGL), an empty portfolio and an unknown ticker (`ZZZZQ`). Screenshots of
the state before the fixes are in [ux/before](ux/before).

Status: **fixed** (with the PR) or **open**.

## Navigation

| # | Issue | Fix | Status |
| --- | --- | --- | --- |
| N1 | The tab bar scrolls sideways on phones; "Test a stock" is off screen with no hint it exists ([before](ux/before/holdings-390.png)). | Bottom dock with all four sections below 768px. | fixed (#12) |
| N2 | The tab bar sits under the holdings editor, so on long pages (Analysis is 2,700px) switching section means scrolling back to the top. | Tabs move into a sticky header. | fixed (#12) |
| N3 | Tabs have hover-only tooltips ("View your current positions"), unreachable by touch or keyboard and saying what the label says. | Dropped; icons plus clear labels. | fixed (#12) |
| N4 | Tabs are plain buttons: no `tablist` semantics, no arrow-key movement, no visible focus. | WAI-ARIA tabs pattern with a focus ring. | fixed (#12) |
| N5 | "Save" gives no feedback; the delete icon has no label for screen readers. | "Saved" confirmation; labelled button. | fixed (#12) |

## Layout and overflow

| # | Issue | Fix | Status |
| --- | --- | --- | --- |
| L1 | Phone, My portfolio: the Weight column is cut off at the right edge and only reachable by scrolling the table sideways ([before](ux/before/holdings-390.png)). | Phone layout drops Price into the row's second line; nothing clipped. | fixed (#14) |
| L2 | Phone, Find a stock: the screener table shows 3 of 9 columns; Fwd P/E, beta, fit and the Analyze button sit several screens to the side with no cue ([before](ux/before/screener-390.png)). | Card list per stock on phones. | fixed (#14) |
| L3 | Phone, Analysis: the correlation matrix and the quality table are clipped with no scroll cue ([before](ux/before/dashboard-390-part0.png)). | Scroll container with sticky first column and edge fade. | fixed (#14) |
| L4 | Phone, Analysis: the concentration donuts overflow their columns, and the drawdown tiles squeeze "-$3,030" against the edges. | Stack donuts; drawdown tiles stack. | fixed (#14) |
| L5 | The holdings editor takes the top 280px of every tab, including Find a stock where it is not used. | Collapsed to a one-line summary outside My portfolio. | fixed (#14) |

## Hierarchy, labels and copy

| # | Issue | Fix | Status |
| --- | --- | --- | --- |
| H1 | Every section title is tracked-out caps at 11px in `#4a5568` (about 2.4:1 contrast): hard to read and all of equal weight. | Sentence-case titles at 15px in `ink-1`; labels in `ink-3`; nothing under 11px. | fixed (#13) |
| H2 | Analysis headline metrics (Sharpe, volatility, return) are three big cards with the same weight as everything below. | One compact summary strip. | fixed (#14) |
| H3 | "Min 2 tickers for analysis" sits in the header of the holdings card even when 5 are entered. | Shown only while fewer than 2 holdings. | fixed (#14) |
| H4 | Concentration shows "HHI : 4157 (10k = concentrated)", jargon with stray spaced colons. | "Concentration index 4,157 of 10,000". | fixed (#14) |

## Numbers

| # | Issue | Fix | Status |
| --- | --- | --- | --- |
| F1 | Correlations show 4 decimals on Test a stock (0.4966) and 2 on Analysis (0.50). | 2 decimals everywhere. | fixed (#14) |
| F2 | MCTR on Test a stock shows "0.2239" with no unit or explanation. | "Marginal risk 0.22" with a caption saying what it is (added volatility per unit of weight). | fixed (#14) |
| F3 | Negative numbers use a hyphen ("-27.7%"); deltas mix "+0.006" and "0". | `fmt` helpers use a true minus and always sign deltas. | fixed (#14) |
| F4 | Thousands separators missing in some places (HHI 4157). | `toLocaleString` in `fmtNum` for integers. | fixed (#14) |

## States

| # | Issue | Fix | Status |
| --- | --- | --- | --- |
| S1 | An unknown ticker shows "Error: 400 Bad Request" ([before](ux/before/flow-badticker-1440.png)); the server's own message ("Not enough tickers with sufficient price history") is thrown away. | Show the server's message and name the next step. | fixed (#15) |
| S2 | Loading is a single grey line of text in a 256px empty box. | Skeleton blocks in the shape of the content, with a line saying what is happening. | fixed (#15) |
| S3 | Empty states are grey sentences with no action ([before](ux/before/flow-empty-dashboard-1440.png)). | Short prompt plus a button that focuses the ticker search. | fixed (#15) |
| S4 | Test a stock analyses on every keystroke: typing GOOGL fires G, GO, GOO, GOOG, GOOGL, each a heavy multi-ticker request that also feeds Yahoo rate limits (503 "provider busy"). Then the suggested share count (for example 0.38) was rounded up to 1 and the whole analysis ran again for 1 share. | The ticker field searches as you type and analyses on pick, Enter or "Test" (one request instead of six); the suggested count is shown as is, with 2 decimals; the tested ticker is kept in the URL (`c=GOOGL`). | fixed (#15) |
| S5 | The 503 "provider busy" notice is amber text in a card, the same as other content, and the screener's copy has no retry. | A distinct caution notice with an icon, "Trying again automatically" while the retry runs, then "Try again" (now on the screener too). | fixed (#15) |

## Forms, keyboard, contrast

| # | Issue | Fix | Status |
| --- | --- | --- | --- |
| K1 | Holdings search, Qty and the "+" button are 30px tall with 12px text; "+" has no label. | 40px controls, "Add" label. | fixed (#14) |
| K2 | The Qty field traps Tab (always jumps to "+"). | Normal tab order. | fixed (#14) |
| K3 | Placeholder and disabled text sits at about 2:1. | `ink-3` placeholders. | fixed (#13) |

No Hebrew text appears in the app, so there is no RTL work.

## Speed

First load of My portfolio is quick (ticker info is cached). Analysis takes 2 to 4 seconds with nothing
but "Loading portfolio analysis..." (S2). Test a stock takes about 5 seconds and repeated for each
keystroke and once more after the share suggestion (S4); it now runs once.
