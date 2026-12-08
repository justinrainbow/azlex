# Product

<!-- impeccable:product-schema 1 -->

## Platform

web

## Users

People who read Arizona law for a living: policy professionals first, who read bills and statutes for work. They
are not developers. They come with a specific question about a statute, a bill or
a legislator and need an answer they can rely on, or a clear statement of how far it can be relied on.

Today the app runs locally for a few readers. It is planned to be hosted for the public later, so a first-time
visitor with no knowledge of the index has to be able to find their way and read every answer correctly.

The developer who builds the index is a second, smaller audience, served by the index-status pages (Index status,
Compilations, Pipeline, Sources).

## Product Purpose

azlex joins the Arizona Revised Statutes, as compiled in different years, to the session laws, bills, votes,
ballot measures and governor's actions behind each change. The web app is a reading room over that index: it
answers what a section said in a given year, which act changed it since, what happened to a bill and who voted on
it, and who held a seat and how they were elected, citing the evidence for each answer and saying what is not known.

Success is a reader who gets the right answer and knows exactly how sure it is, without asking the developer or an
agent.

## Positioning

Other sources show the current statute, or a bill's record, or an election's results, each alone. azlex joins
them across years. Every result carries its caveats and coverage from the index (ADR 0003): a text is reported only
from a compilation that exists, with its capture date; a gap is named, never filled with a reconstruction; and a
link inferred from matching names is labelled as inferred. The app's job is to make that honesty impossible to miss.

## Operating Context

The main jobs, in priority order:

1. **A statute's history.** What a section says now and said in a given year, the acts that changed it, and
   whether the shown text is current, unconfirmed or unknown for the date asked.
2. **A bill or act.** Its versions, sponsors, floor and committee roll calls, veto, chapter and effective date.
3. **People and elections.** A legislator's terms, committees, sponsorships and votes, and the races they ran;
   who won a district in a given election.

Readers use it on a desktop and on a phone, so every page works at both. A citation can be copied from each
statute and act.

## Capabilities and Constraints

- The app lives in `web/`: a Hono server and a Vite + React frontend. It reaches the index only through the
  `azlex-mcp` tools and shows each tool's result, coverage and caveats unchanged in substance (ADR 0012).
- The server binds to localhost and makes no outbound requests; source documents are plain links (ADR 0004).
- The full join covers 1997 onward. Earlier years are archive only: statute text where a code exists, acts as OCR
  text, rosters, without changes attributed to sections (ADR 0003).
- Much of the record is read from scans by OCR; figures and names read that way are flagged as such.
- Caveats come from the server written for an agent and are reworded for a reader in `src/caveats.ts`; a test holds
  every server caveat template to reader wording.
- Hosting is planned but undecided: where, how, and the access model are open.

## Brand Commitments

The name is azlex. The voice is plain, exact and calm: things are named in the reader's terms, never by a tool
parameter, field name or internal code, and uncertainty is stated without alarm. Data and code are licensed
separately (CC0 data, MIT code).

## Evidence on Hand

The index itself: the built SQLite artifact (`dist/azlex.sqlite`, with `dist/MANIFEST.json`) and the sources it
cites. There are no testimonials, customer names, usage figures or press, and none may be invented.

## Product Principles

1. **Never claim more than the record shows.** Every answer says what it is based on and what is missing, at the
   place the reader looks.
2. **The reader's words, not the index's.** No tool names, slugs, field names or codes in visible text.
3. **The law is the most legible thing on the page.** Everything else supports reading it.
4. **Every answer cites its source**, as a link or a citation the reader can copy.
5. **The same answer on a phone as at a desk.** Nothing is lost or hidden at a narrow width.

## Accessibility & Inclusion

WCAG 2.2 AA. In practice: text contrast of at least 4.5:1, and 3:1 for field edges, icons and focus rings; every
action and every hover-only detail reachable by keyboard and screen reader; a visible focus ring; targets of at
least 24px; reflow at 320px with no sideways page scroll; reduced motion honoured; each page titled after its
heading.
