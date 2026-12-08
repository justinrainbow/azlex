# azlex web: design prompt

The aesthetics of `web/`, as a prompt. `web/CLAUDE.md` imports this file, so it applies to every UI change
there; it also serves as the brief for the `frontend-design` skill. Change the look here first, then the tokens
in `src/styles.css`.

The site's design is **the almanac** (chosen 2026-11-18 as the direction for the whole site). Every page is set in its frame (the masthead, inks, faces and rules); the full entry opening is built so far on the
Sessions index, a session's page and a bill's page (see Migration under Reference). New work is built in the
almanac.

<frontend_aesthetics>
This is a reference work for Arizona's statutes and session laws, set as an almanac, used by policy professionals
and others who read bills and statutes for a living. They are not developers. Each page is an entry: a one-line
finding of what the record shows, a dense ruled block of vital statistics, then the record itself. Every answer
carries caveats about how sure it is, and the page's job is to make those impossible to miss without making it
feel alarmed. Left to defaults you will drift toward a generic tracker: a facts strip of rounded tiles, a pill tab
bar, a table, card grids, big-number tiles, an accent colour on everything. Don't. The look below is decided;
extend it, don't reinvent it.

Typography: Two faces, both self-hosted from @fontsource (`src/main.tsx`). Source Serif 4 (`--serif`) for titles
and reading: the h1 (weight 400), the finding sentence, a chart's finding, statute text and OCR'd act text. Libre
Franklin (`--sans`) for figures, labels and navigation: the vitals, section headings (h2, 700), table headings,
the contents list, the running head and the year index. Tabular figures throughout an almanac page
(`font-variant-numeric: tabular-nums` on `.almanac`). Monospace only for things a reader copies verbatim (a
citation, a file path). Sentence case everywhere. No all-caps labels, no eyebrow or kicker labels over headings,
no word in a heading accented for emphasis. The one device in a heading is the entry's key: the session's year
set inside the h1 in Libre Franklin 800 at half the h1's size, in the spot green, as an almanac prints its year.
Law text keeps a measure of about 40rem and line-height 1.75; statute subsection labels hang in the margin. The
finding sentence keeps a measure of 38ch, prose 62ch.

Color & Theme: Bible-paper white (`--paper`) and near-black ink (`--ink`), and one spot ink, almanac green
(`--spot`), for the reader's place (the year in the h1, the contents entry shown, the year index's current year),
the vetoes in the weeks chart, and, as the site's accent, links, focus rings, the caret and selection. On almanac
pages `--blue` holds the same green, so a component still written against `--blue` takes it; new rules use
`--spot`. Ochre (`--amber-line`, `--amber-soft`, `--hatch`) means "before relying on this" and is used for nothing
else. Slate (`--slate-*`) is for a row's hover and informational surfaces. Data colours (`--seq-*`, `--series-*`)
are for charts only, and status colour always comes with a word or icon. Party colours (`--party-d`, `--party-r`,
`--party-other`) are chart colours too: the seat diagrams, the party-control chart, a district's competitiveness
bar (its lead in words beside it, "R+27.8"), and the swatch beside a party's name in a diagram's key or count
table; never text, links or row fills, and every diagram gives its counts in words. They stay full-strength red
and blue, the largest colour on a session's page (the user's choice, 2026-11-18). Use the tokens in
`src/styles.css`, never raw hex, and check light and dark mode both.

Rules, not boxes: An almanac page is built from rules. A heavy rule (3px ink) opens a block that matters: the
vitals, each section of the record, a warning (3px ochre). A hairline (1px `--rule`) divides cells, rows and the
running head; a 1px ink rule closes the vitals, sits under a table's headings and is the weeks chart's axis. No
boxes, no radii (`--radius: 0`), no fills but the reader's place (a notch of the spot) and the warning's hatch.
Only text read as law keeps a sheet (`--sheet`). No shadows but under a note or tooltip that floats over the page
(`--shadow-ink`); a rule may be drawn as an inset shadow where a border can't sit (a sticky table heading).

The entry opening (the session's page is the pattern):

- A running head over a hairline: the crumbs on the left ("Sessions › 56th Legislature, 1st Regular Session"), the
  way on to the right (the previous and next session by name), in 0.82rem Franklin, `--ink-2`.
- The h1 in Source Serif 2.7rem / 1.08, the year inside it in the spot green.
- The finding sentence at 1.36rem Source Serif (about 23px): what the record shows, built by a fixed template from
  the facts held (see Words); the user chose the template over waiting for reviewed summaries (2026-11-18).
- The vitals: a `dl` ruled 3px ink above and 1px ink below, its cells divided by hairlines, six across from 1100px
  (two rows of up to twelve cells), as many 9.5rem columns as fit below that, two across on a phone. Each cell is
  a small label (0.72rem, 500, `--ink-2`) over a figure (Franklin 700, 1.2rem) with its unit or how it is known
  under it in small type (0.74rem). A cell exists only where the index holds its fact.
- The weeks chart (`components/SessionTimeline.tsx`): one column a week from convening to sine die, roll calls as
  bars above an ink axis and vetoes below it in the spot green, months and "Sine die" labelled under it, under a
  finding title; every week's figures in a table in a disclosure under it ("The weeks in figures").
- On the right from 1100px, a 17rem rail: the caveats in full, then the contents (the session's parts as a ruled
  list, each with its count in regular weight where the opening holds one). The part shown is in the spot green at
  800 with a notch: a bar of the spot that breaks the list's edge into the margin. Below 1100px the warnings come
  before the finding, open, and the other notes fold into one line under the figures ("3 notes on this page", a
  disclosure; opened, each note shows whole), one copy shown at a time; the contents follow the opening.
- The thumb index of years: from 1440px (90em), a column of years fixed down the window's right edge, hairline
  ruled, the current year notched out in the spot green with paper text (`aria-current="true"`). Below that the
  running head's previous and next serve instead.
- The record below the opening: label-and-value rows under a hairline, then each section under a 3px ink rule
  with its heading in Franklin 700; tables ruled in ink under their headings and in hairlines between rows;
  switches and fields square, the one chosen filled in ink rather than tinted.

The uncertainty mark: one colour-free mark for a figure the record cannot settle (read by OCR, matched by name, a
roster that doesn't add up): a 2px dotted ochre underline (`.unsure`), its reason one press away in an info
button beside it. It is the only ochre outside a warning.

Caveats: a warning is a block under a 3px ochre rule on an ochre hatch (`--amber-soft` with a 1px `--hatch` line
every 7px at 135°); a note is text under a 1px ink rule, unfilled. The hatch is deliberate (the impeccable detector
flags repeating stripes as an advisory; this is the one texture, and it means "before relying on this"). On a
narrower screen than 1100px a long note opens on its first two lines with a "More" button for the rest; a warning
is always whole. At every width a note over 900 characters (a list of many items) opens on its first part with
"Show the rest", named for its note; a warning never folds. Folding is to the eye only: a screen reader reads
every note whole, and print shows it whole. The answer's coverage (where it comes from) is a closed disclosure
under it: the caveats carry what a reader must see first, and the coverage is there for whoever checks a source.

The browser's own surfaces take the almanac's inks: selection in `--blue-soft` (the pale green) with ink text;
scrollbars `--rule-strong` on `--paper` (thin in the year index); the caret in the spot green; focus a 2px
spot-green outline, offset 2px, square.

Phone (under 600px, 37.5em): the running head stacks, the crumbs drop the current session (the title says it) and
the previous and next links sit on their own line; the h1 is 2rem and the finding 1.16rem; the vitals go two to a
row; the warnings come before the finding and the notes fold under the figures; the contents follow the opening; the year index is not shown. Nothing
scrolls the page sideways; wide tables scroll in their own wrapper.

Motion: Almost none. Motion only answers an action (opening a note, expanding a section's text). Two exceptions.
Moving to another page fades its content in over 160ms (opacity only, the header stays still), and a new query on
the same page does not fade. A page waiting on a tool call shows skeleton bars in the shape of its answer
(`components/Skeleton.tsx`, with the loading sentence kept for screen readers), and they pulse slowly. On a phone
the page links are in a drawer that slides in from the left over 200ms when its menu button is pressed (an action
answered; instant under reduced motion). The bar holds the law's ten pages (Search through Appropriations, then
Opinions, Repeals and Voter-protected); the index's own pages (Index status, Compilations, Pipeline, Sources) are
in that drawer at every width, so its menu button shows wherever the bar does (the user's choice, 2026-12-03).
Below 1080px Voter-protected moves to the drawer, below 930px Opinions and Repeals with it, and below 720px the bar
goes and the drawer holds every page. A link never sits out of sight in a bar that scrolls. Nothing
else animates on load or scroll, and `prefers-reduced-motion` stops both. A section of an entry swaps in place;
it does not slide.

Words: Name things in the reader's terms. No tool parameters, slugs, field names or "snapshot" in visible copy:
session slugs go through `sessionName()`, and caveats go through `readerText()` (`src/caveats.ts`). Caveat labels
are plain ("Gap in the record.") and keep the server's code in a tooltip. Missing values are words ("not yet in a
printed volume"), never an empty range or a lone dash where a sentence fits; a vitals cell the index can't fill is
left out, not shown empty. Links say what they open. A finding sentence (`sessionFinding()` in
`components/SessionEntry.tsx`) says only what the index can stand behind: it names a party only where the
roster's count can tell a majority; it never states the governor's party, which the index doesn't hold; and its
counts are only those an act or a veto makes known ("205 bills became law and 143 were vetoed"), never a total of
measures, which the index holds only where some source names them (that total stays in the vitals as "Measures
held"). A contents entry shows a count only where the opening holds the same count: the vetoes entry shows none,
since the veto letters need not match the bills counted as vetoed.

Avoid:

- A second accent hue, ochre used for decoration, or the spot green spread across a page beyond the reader's
  place, the vetoes and links.
- Boxes, rounded corners, filled tiles, pill tabs, a hero stat row, gradient washes. The hatch under a warning is
  the one texture.
- Hiding a warning behind a toggle, or a note beyond the narrow screen's one fold under the figures (its line
  names how many) and the first part of a note over 900 characters (kept in the page for screen readers and
  print), or putting raw codes in the visible text.
- `→` appended to links, middle-dot meta strings as decoration, numbered markers on things that aren't a
  sequence, kickers or eyebrows over a heading.

Charts (the model is FiveThirtyEight's election graphics, as principles, never its look): a chart's title is its
finding in a sentence ("The floor was busiest the week of Feb 20, 2023, with 205 roll calls; most vetoes came in
April and June."), set in Source Serif 600 in the almanac, with a muted line under it saying how to read it; the
marks are labelled where it helps (the closest race, a flip's year, the week of sine die) instead of a key; a
reference line (even, half, the majority, the weeks' axis) is a solid ink hairline and gridlines are `--rule`; a
margin is written "R+12.3" or "D+4.0". Charts draw in real pixels at their width (`components/Chart.tsx`), so
labels keep the page's type, and every mark's value is also in a table or the rows below. A seat diagram or roll
call by party opens with its finding too ("A party-line vote: …"). The Appropriations page tells a fiscal year as a
story in four pictures (`components/BudgetStory.tsx`), each under its finding as an h3: the run of years (an SVG
line, the chosen year marked and every year a link), where the money goes and who gained and lost (HTML bars, so
the agency names wrap and read as text, the General Fund's part the darker step of the ramp, a cut an outlined bar
left of the zero line), and what became of it (one 24px bar split into expended, carried forward and reverted, its
key in words with each share). The rows below the story remain the table of every figure.

Keep it quiet and exact, so the record is the most legible thing on the page. Spend new boldness only where it
helps the reader find or trust an answer, and say so in this file when you do. The almanac spends it on the
finding sentence, the heavy rules, the notch and the thumb index.
</frontend_aesthetics>

## Reference

The values behind the names above. `src/styles.css` defines the almanac's tokens in
`html:root:has([data-world="almanac"])` and its dark variant `html:root[data-scheme="dark"]:has([data-world="almanac"])`,
set on the root while an almanac page is shown, so the site header takes them too. The almanac's rules are the
`.almanac` block at the end of the file. When you change a value in the CSS, change it here too.

| Token                      | Light                 | Dark                  | Use                                                            |
| -------------------------- | --------------------- | --------------------- | -------------------------------------------------------------- |
| `--paper`                  | `#fafbfa`             | `#101312`             | Page background (bible-paper white)                            |
| `--sheet`                  | `#ffffff`             | `#181c1b`             | Sheet under law text                                           |
| `--ink` / `--ink-2`        | `#121417` / `#3d434b` | `#e8ebe9` / `#c1c7c3` | Text, heavy rules / labels, secondary text, roll-call bars     |
| `--muted`                  | `#565d66`             | `#9aa29d`             | Meta                                                           |
| `--rule` / `--rule-strong` | `#c9cdc9` / `#8e948f` | `#2c3330` / `#47504b` | Hairlines / scrollbar thumb                                    |
| `--field-edge`             | `#7b827d`             | `#6c7570`             | A field's border, 3:1 on paper and sheet                       |
| `--shadow-ink`             | `#121417`             | `#020303`             | Under a floating note or tooltip only                          |
| `--spot` (= `--blue`)      | `#0b5d4b`             | `#6cc4a4`             | Almanac green: the reader's place, vetoes, links, focus, caret |
| `--blue-soft`              | `#e3efeb`             | `#18302a`             | Selection                                                      |
| `--amber-line`             | `#c98a00`             | `#d9a33a`             | Warning rule (3px); the dotted uncertainty mark                |
| `--amber-soft` / `--hatch` | `#fdf3dc` / `#f6e3b4` | `#2b2414` / `#3a3018` | Warning ground / its hatch line                                |
| `--slate-line` / `-soft`   | `#a9b0ac` / `#f0f2f1` | `#44504a` / `#1a201e` | Informational surfaces / a row's hover                         |
| `--mark`                   | `#fde9b4`             | `#5a4a1c`             | Search-hit highlight                                           |
| `--radius`                 | `0`                   | `0`                   | No radii anywhere in the almanac                               |

Inherited from the legacy palette (the almanac blocks don't redefine them; see the legacy table): `--error`,
`--party-d`, `--party-r`, `--party-other`, `--seq-*`, `--series-*`, `--good`, `--warning`, `--critical`. Give any
of them an almanac value in both almanac blocks before a moved page leans on it.

Fonts: `--serif` "Source Serif 4 Variable" (fallback Iowan Old Style, Georgia), roman and italic; `--sans` "Libre
Franklin Variable" (fallback Franklin Gothic, system-ui). Imported from `@fontsource-variable/source-serif-4` and
`@fontsource-variable/libre-franklin` in `src/main.tsx`.

Type scale (root 106.25% of the browser's default text size, 17px at the default, so a reader's larger setting
scales everything). Almanac: h1 2.7rem Source Serif 400 / 1.08 (2rem on a phone), its year 0.5em Franklin 800;
finding 1.36rem Source Serif / 1.42 (1.16rem on a phone); h2 1.2rem Franklin 700; a chart's finding Source Serif
600 (the weeks' 1rem); vitals label 0.72rem 500, figure 1.2rem Franklin 700 (1.14rem on a phone), unit 0.74rem;
contents 0.94rem 600; table headings 0.78rem 600 `--ink-2`; running head 0.82rem; body 1rem / 1.6; small 0.88rem.
Spacing steps `--s1`…`--s7` = 4, 8, 12, 16, 24, 32, 48px; the opening's main column and rail are `--s7` apart, the
record `--s6` below the opening. `main` is left-aligned, max 1180px.

Breakpoints are written in em (16px = 1em at the browser's default text size), so a reader who enlarges the text
in the browser gets the narrower layouts at the width where the text would stop fitting; the widths named here are
at the default size: phone 37.5em (600px), rail and six-across vitals 68.75em (1100px), thumb index 90em (1440px).

Quality floor: works at 320px (WCAG reflow; the e2e phone is that wide) with no sideways page scroll (wide tables
and the heat-map scroll in their own wrapper); a visible 2px focus ring in the accent (square, spot green, in the
almanac); text contrast at least 4.5:1; links and buttons 24px targets or spaced as far apart (axe checks this in
`e2e/axe.spec.ts`, with the rest of WCAG 2.2 AA it can see). The year index's current year is a link with
`aria-current="true"` and the notch, never colour alone.

Printing: `@media print` puts the page on white in a print palette whatever the screen showed (the almanac's own
print block: paper and sheet `#ffffff`, ink `#000000`, `--ink-2` `#222222`, rules `#bbbbbb` / `#888888`, the spot
`#0b5d4b`, the warning ochre and hatch kept), drops the header, search, theme button, controls, the contents list,
the year index and the running head's previous and next, prints every caveat whole, opens every disclosure, and
keeps a note, a table row or a statute paragraph on one page. Check a moved page's print preview: the almanac
prints its caveats beside the opening, as on a wide screen.

Themes: light and dark come from `data-scheme` on `<html>`, set from the system and switched by the header's
sun/moon button (`SchemeToggle` in `src/main.tsx`). Any new almanac token needs a value in both almanac blocks and
the almanac print block.

### Migration

- Every page is set in the almanac's frame: `<main>` carries `className="almanac"` and `data-world="almanac"`
  (`src/main.tsx`), so the masthead, the inks, the faces, the rules, tables, caveats, switches and tabs apply
  everywhere.
- The entry opening (running head, h1 with its key, finding, vitals, rail of caveats then contents) is built so far
  on the Sessions index (`src/routes/Sessions.tsx`; its decades are the edge index, each opening under a heavy rule
  in the table), a session's page (`src/routes/Session.tsx`, with `components/SessionEntry.tsx` and
  `components/SessionTimeline.tsx`) and a bill's page (`src/routes/Bill.tsx`: its short title as the entry's subject
  under the h1, a finding of what became of it, six vitals, and a contents list of links to its committee and floor
  votes), an act's page (`src/routes/Act.tsx`: a finding of what it did to the statutes, its dates, bill, sections
  and pages) and a person's page (`src/routes/Person.tsx`: the name keyed by the years served, the career sentence,
  the legislatures, chambers, districts, party and seats, the contents of the career beside it), and a section's page
  (`src/routes/Section.tsx`: the section keyed by the compilation year of the text shown, its heading as the subject,
  a finding of the acts that added, amended and named it for repeal and the compilations holding it), and a
  title's contents (`src/routes/Title.tsx`), and a district's page (`src/routes/Districts.tsx`, `DistrictPage`: its
  map's years as the key, its lean on the commission's recount as the finding), a veto's and a governor's message's
  pages (`src/routes/Documents.tsx`), the People page before a name or office is asked (`src/routes/People.tsx`), and
  the Districts list (its finding counts how the map's districts lean on the commission's figures), and Elections (its
  finding the election's races and candidates for the offices chosen, saying when the figures are an unofficial
  count), Ballot measures (their counts by result as vitals; the chart under them states the finding) and
  Appropriations (keyed by its fiscal year; the year's story below states its findings), and a session's or a year's
  list of acts (`src/routes/Act.tsx`, `ActList`: keyed by the year; its finding counts acts, resolutions and ballot
  measures only when the whole list is held, else the total and that the list comes in parts of 200). Search keeps
  its box first, as a tool page: no finding or vitals above it. After a search, one serif line under the tabs gives each
  list's count as a link down to it ("at least 50" at a list's limit); before one, a table of what each list searches
  and from when sits beside searches to try and how words match. Index status (`src/routes/Dashboard.tsx`, at /status since the front page took /)
  opens with a finding of what the build holds from its counts, six vitals (the build's day in Arizona, statute
  sections, acts, floor and committee roll calls, people) and a contents list of its parts. Compilations (`src/routes/Compilations.tsx`) is keyed by its span of years, its finding the heat-map's shape (the whole years and the thin), its vitals the years held, those 95% or more and under 10%, the newest year's share and the titles in no compilation. Pipeline (`src/routes/Pipeline.tsx`) is a live page: its subject says when and where the status was read, its finding is the quiet line or how many things need attention (announced when it changes, the list of them under the vitals), its vitals the crawls running, OCR volumes read, the index's build, the newest probe's gaps and the other spiders running. Sources (`src/routes/Sources.tsx`) counts its sources and second readers in the finding (not the readers' summed images, which overlap), its vitals the sources, readers, images read and the ballot measures whose votes come from them, its contents each source by name. The Governor's recommendations (`src/routes/GovernorBudget.tsx`) are keyed by the fiscal year, their finding how many agencies the Governor asked more and less for than the year before's appropriation, their vitals those counts and, once the next book is held, how many were appropriated more and less than asked (counts only, naming no agency, as the body's sentence). The h1's key never breaks inside, but a long title wraps before it. An agency's page (`src/routes/AgencyMoney.tsx`) is keyed by its span of fiscal years, its finding how its appropriations moved (the chart under it is headed Over the years), its vitals the reports held, the newest report's appropriation, expenditure and lines, and the budget office's newest actual, labelled as counted differently. A proposition's page (`src/routes/Documents.tsx`, `Proposition`) is keyed by its year, its name the subject, its result and count the finding, its vitals the yes and no votes, its kind (the noun as the figure, how it reached the ballot under it) and the statutes it changed; where two measures share the number, each card keeps its own result. A section's comparison (`src/routes/SectionDiff.tsx`) is keyed by the two years compared, its heading in the later year the subject, the paragraph counts the finding (announced when the years change), its vitals the paragraphs removed, added and shown unchanged and the compilations that hold it; the year controls follow the opening. The not-found page (`src/routes/NotFound.tsx`) opens the same way: the address it could not answer as the subject, the page it probably meant as the finding, then the ways in. Every page now has an entry opening; Search keeps its box first. The front page (`src/routes/Front.tsx`, at /) is the door, not an entry: the h1 "Arizona's statutes and session laws", one serif line of what the record is (the finding's size and measure), then its one box under a heavy rule (a section, a bill and its year, a legislator or words; `src/lookup.ts` routes it, as it does the header's quick find, which stands aside on this page and leaves `/` to this box), then the record's parts as a ruled table (each part a link, its years from the coverage tool where it gives them, what is held, and where it is thin in muted type under it; on a phone each part's name and years sit over the rest), then how to read an answer. No vitals or count tiles: the build's figures stay on Index status. A warning set in a page's own text (`.unofficial-note`) takes the warning's ochre rule and hatch. A count in a finding or a cell comes from the answer's own total where its
  list can be cut (an act's 841 changes arrive as the first 200), and says the list is cut. A page without an opening of its own still has the running head: its
  crumbs over a hairline. The shared
  component is `components/Entry.tsx` (`Entry`, and `dayVital` for a date's cell).
- The opt-in desert theme was dropped (the user's decision, 2026-11-18): light and dark are the only palettes.
- The site header is the almanac's masthead: solid paper over a 3px ink rule, the wordmark and the pages in Libre
  Franklin, the page shown underlined 3px in the spot.
- To give a page its entry: build its opening from the entry patterns, reuse the `.almanac` rules rather than adding
  page-local ones, give any token it needs a value in both almanac blocks, and add the page to the list above.
  Check light, dark, 320px and print.

### Legacy tokens (no page uses them now)

The reading room: cool grey paper, Libre Caslon Text (`@fontsource/libre-caslon-text`) and Public Sans
(`@fontsource-variable/public-sans`), statute blue. Defined on `:root` and `:root[data-scheme="dark"]`. No page renders
in them now (every page sits in the almanac's frame); they stay in the stylesheet until nothing reads them. In the legacy look a section sits under a 1px
rule, law text on a white sheet with a 10px radius, and a caveat is a soft-filled block with a 4px left border
(amber for a warning, slate for a note); h1 2.2rem Caslon 400 (1.8rem under 900px), h2 1.32rem 650, h3 1rem 650.

| Token                      | Light                 | Dark                  | Use                                               |
| -------------------------- | --------------------- | --------------------- | ------------------------------------------------- |
| `--paper` / `--sheet`      | `#f0f2ef` / `#ffffff` | `#0e1318` / `#1b232e` | Page / sheet under law text                       |
| `--ink` / `--ink-2`        | `#131b26` / `#3c4654` | `#eef1f4` / `#c3cad3` | Text / secondary text                             |
| `--muted`                  | `#5b6370`             | `#9aa3b0`             | Meta, table headings                              |
| `--rule` / `--rule-strong` | `#d2d7dc` / `#a9b1ba` | `#2f3945` / `#46515f` | Section rules / table heading rule                |
| `--field-edge`             | `#808994`             | `#667384`             | A field's border                                  |
| `--blue` / `--blue-soft`   | `#1f4f8a` / `#e8eff8` | `#86b1ec` / `#1d2a3b` | Accent / selected row, active tab                 |
| `--amber-line` / `-soft`   | `#e2b25a` / `#fbf3e1` | `#9c7228` / `#2c2416` | Warning caveats and flags only                    |
| `--slate-line` / `-soft`   | `#b6c0cb` / `#eef1f4` | `#4a5a6c` / `#1d2530` | Informational caveats                             |
| `--error`                  | `#b42318`             | `#f97066`             | A failed request (also the almanac's)             |
| `--party-d` / `--party-r`  | `#2b62a8` / `#c0392b` | `#5f9be6` / `#e8625a` | Seat diagrams, party control (also the almanac's) |
| `--party-other`            | `#76678f`             | `#a999c9`             | A third party's seats (also the almanac's)        |
| `--good` / `--warning`     | `#1e7a34` / `#9a6200` | `#5cc06b` / `#e2b25a` | Pipeline status marks, beside a word              |
| `--critical`               | `#b42318`             | `#f97066`             | Pipeline "stalled", "failed"                      |

A legacy token change needs a value in both legacy blocks, light and dark.
