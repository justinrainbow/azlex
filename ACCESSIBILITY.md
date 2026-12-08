# Accessibility

azlex should be usable by anyone researching Arizona law: by screen, by keyboard, by screen reader, or
through an AI assistant reading the results aloud or summarising them. This page says what we aim for,
where we know we fall short, and how to tell us about a barrier.

We have not had an accessibility audit. The targets below are goals, not a claim of conformance.

## What is covered

| Part | How people use it | Our target |
|---|---|---|
| Web app (`web/`) | A browser | WCAG 2.2 level AA |
| MCP server (`azlex-mcp`) | An AI assistant (Claude, others) over the Model Context Protocol | Plain-text and JSON results an assistant or screen reader can read in order |
| Agent skill (`skills/azlex-statutes/`) | An AI assistant | Answers that state their sources and caveats in words, not only in formatting |
| Data (the SQLite release) | Any tool that reads SQLite | Every value available as text; nothing only in an image |

## The web app

What it does now:

- A visible 2px focus ring on everything that can take focus.
- A "Skip to the page" link is the first Tab stop, and moving to another page puts focus on its heading.
- Pressing `/` anywhere outside a text field puts the keyboard in the header's search box; the box says so to a
  screen reader.
- Text follows the browser's text-size setting (the root size is a percentage of the browser's default, not a
  fixed pixel size), and the layouts follow with it: a larger setting brings the narrower layouts at the width
  where the larger text would stop fitting.
- Text contrast aims for 4.5:1 in the light, dark and "desert" themes. Body text, links and errors meet it
  in all of them, and muted text is at least 5:1 on the page and on its panels in all four palettes.
- Works at a 375px width with no sideways page scroll, and at 320px (the reflow width WCAG 1.4.10 names) on
  every page checked. Wide tables scroll inside a labelled region that takes focus, and carry captions for
  screen readers; on a phone, tables stack, with each cell labelled by its column heading.
- On a phone the page links are in a drawer: focus stays inside it, Escape closes it, focus returns to the
  menu button, and the page behind it cannot be reached while it is open.
- Status colours (warnings, errors, caveats) always come with a word or an icon, never colour alone.
- Caveats are shown in full beside the answer on a wide screen. On a narrow screen a warning is shown in
  full and a long note is folded to two lines with a "More" button; a screen reader gets every note whole.
- `prefers-reduced-motion` is honoured: page fades, the loading pulse and smooth scrolling stop.
- Landmarks: a `<main>`, a labelled navigation and a search form (`role="search"`).
- Loading placeholders, filter and pager counts, and results that change in place are `role="status"`, so
  screen readers announce them.
- Tabbed views (a session, search) follow the ARIA tabs pattern: arrow keys, Home and End, labelled panels.
- Toggle groups are radio groups or pressed-button groups, both usable by keyboard; information tooltips
  (a committee motion's text, among others) are buttons that say when they are open.
- Charts draw at their width with the page's own type, and every mark's value is also in a table or in the
  rows below. Seat diagrams and roll-call diagrams have their figures in words and in a table beside them
  (party counts, a party-by-vote table, the member and name lists). Vote and ballot-measure bars repeat
  counts that are in the table. The party-control timeline has a table under it, "The same counts as a
  table", with every legislature's Senate and House split in words. The pipeline probe chart is labelled
  with its run count, date span and the change in gaps and duplicates, and every run is in the probe table
  below it.
- The Compilations heat map is a grid with row and column headings: arrow keys move from cell to cell, and
  each cell names its figures. The same figures are in each year's table. Its rows, year buttons and title
  links are 24px targets on every width.
- Light and dark themes follow the system setting and can be switched from the header.
- Printing gives the law and every caveat in full, in the light palette on white, without the site's controls.

Supported environments: the automated tests (`web/e2e`) run in Chrome at desktop size and in Chrome at a
375px width with touch. Firefox, Safari and mobile browsers are not tested. The suite runs axe-core
(`e2e/axe.spec.ts`: WCAG 2.2 AA and axe's best practices) over one page of each kind in both browsers, and
fails on any violation; that covers what axe can check, which is not everything. We aim to support
keyboard-only use and the VoiceOver (macOS, iOS) and NVDA (Windows) screen readers, but have not tested
with them.

## Known limitations

- **Hover-only details:** two small tooltips are shown only on hover: a roster name's "Printed …" note on
  vote lists (a screen reader hears it too), and a title's name on the Compilations links.
- **Seat diagrams:** the dots in a seat diagram are not interactive; the member table below carries the
  links.
- **Data from scanned pages.** Session laws before 1997, older journals and some election canvasses come
  from scanned volumes read by OCR and vision models. A name or figure can be misread. Every result
  carries `coverage` and `caveats` fields that say when this applies; the web app shows them as notes.
- **Long legal text.** Statute and session-law text is shown as it was printed, including strike-outs and
  capitalised insertions in older acts. Where the original used only typography to show a change, a screen
  reader may not announce it.
- **No audit.** Nothing here has been checked by an outside reviewer or with assistive technology.

## Reporting a barrier

Open an issue at <https://github.com/justinrainbow/azlex/issues/new> and add the `accessibility` label
(or write "accessibility" in the title). Tell us what you were trying to do and what got in the way. You
do not need to tell us about any disability, and screenshots or recordings are welcome but never
required.

If you would rather not post publicly, use a
[private security advisory](https://github.com/justinrainbow/azlex/security/advisories/new) and say it is
about accessibility.

## What happens next

1. We acknowledge a report within two weeks.
2. We reproduce it and decide how serious it is: a barrier that stops someone using a feature comes first.
3. We track it as an issue with the `accessibility` label, and say there what we plan to do.
4. We say in the issue when it is fixed, and in `CHANGELOG.md`.

## For contributors, human or agent

- Keep the web app's quality floor in `web/DESIGN.md`: focus ring, 4.5:1 contrast, 375px with no sideways
  scroll, status never by colour alone.
- Give every chart or diagram a text or table equivalent with the same figures.
- Use real buttons and links, labelled controls and headings in order; keep everything usable by keyboard.
- For the MCP server and skill: put meaning in words. A result's coverage and caveats must be readable as
  text, not implied by layout or emphasis.
- Coding agents working in this repository follow the same rules; a change to `web/` that removes a text
  alternative or breaks keyboard use is a regression.

## Ownership

The maintainers of this repository own this statement and review it when the web app changes
significantly, at least once a year. Last reviewed: 2026-11-11.

Suggestions for this page are welcome as issues or pull requests.
