// Full-text search over sections (newest text), act units (1997 on), the governor's messages and bills' titles.
import { useCallback, useEffect, useRef, useState } from "react";
import { Failed } from "../components/Failed.tsx";
import { Link, useSearchParams } from "react-router";
import { useTitleNames, useTool } from "../api.ts";
import { EnvelopeView } from "../components/Envelope.tsx";
import { SectionLink, Snippet, actHref, actLabel, quiet } from "../components/Text.tsx";
import { billHref, billLabel } from "../components/Votes.tsx";
import { sessionName, voteDate } from "../format.ts";
import { Skeleton } from "../components/Skeleton.tsx";
import { TabPanel, Tabs, useTabsId } from "../components/Tabs.tsx";

const KINDS = [
  ["all", "All"],
  ["sections", "Statutes"],
  ["acts", "Session laws"],
  ["messages", "Governor's messages"],
  ["bills", "Bills"],
] as const;

const LIMIT = 50;
/** A list's count, or "the 50 best matches" where the search stopped at its limit and more may match. */
export const countWords = (n: number) => (n >= LIMIT ? `the ${LIMIT} best matches` : String(n));

/** Bills come newest first, not best first: "the 50 newest of 312" where the list stopped short of the total the
 * search counted (coverage's bills_matched), "the 50 newest matches" where no total is known, else the count. */
export function billCountWords(n: number, limit: number, total?: number | null) {
  if (total != null && total > n) return `the ${n.toLocaleString("en-US")} newest of ${total.toLocaleString("en-US")}`;
  return n >= limit && total == null ? `the ${limit} newest matches` : n.toLocaleString("en-US");
}

/** A short title as posted, less a cut-off joiner at its end ("vacation rentals;" was "vacation rentals; …") and less
 * the Senate index's cross-references after a dash, which `relatedBills` gives. */
export const billTitle = (t: string | null | undefined) => splitTitle(t).title;

/** The Senate index's cross-references a sponsor-list title ends with ("income tax brackets; inflation index -
 * Identical to SB 1088; See HB 2083"), or null. */
export const relatedBills = (t: string | null | undefined) => splitTitle(t).related;

function splitTitle(t: string | null | undefined): { title: string; related: string | null } {
  const whole = (t ?? "").trim();
  const m = /\s+-\s+(?=(?:See|Identical to)\b)/.exec(whole);
  const title = (m ? whole.slice(0, m.index) : whole).trim().replace(/[;,]\s*$/, "");
  return { title, related: m ? whole.slice(m.index + m[0].length).trim() : null };
}

/** Where a hit's title was read, when not from the bill's own posted text: "title from the sponsor list". `found_in`
 * joins its sources with commas ("version,sponsor list"); a title a version gives needs no note. */
export function foundWords(foundIn: string | null | undefined) {
  const from = String(foundIn ?? "")
    .split(",")
    .map((x) => x.trim())
    .filter(Boolean);
  if (!from.length || from.includes("version")) return "";
  const names = from.map((f) =>
    f === "fact sheet" ? "the staff's fact sheet" : f === "sponsor list" ? "the sponsor list" : f,
  );
  return ` (title from ${names.length > 1 ? `${names.slice(0, -1).join(", ")} and ${names.at(-1)}` : names[0]})`;
}

/** What became of a bill the search found: the act it became, the veto of the whole bill (a line-item veto leaves
 * the act standing), or that no act of its session is held for it. */
export function becameWords(b: {
  chapter?: string | null;
  year: number;
  signed_date?: string | null;
  vetoed?: boolean | null;
  veto_date?: string | null;
}) {
  if (b.vetoed && !b.chapter) return `vetoed${b.veto_date ? ` ${voteDate(b.veto_date)}` : ""}`;
  if (!b.chapter) return "no act of that session is held for it";
  return `became Laws ${b.year}, ch. ${b.chapter}${b.signed_date ? `, signed ${voteDate(b.signed_date)}` : ""}`;
}

/** Each list a search found, in the page's order, with its count in words: a list at its limit is "at least 50",
 * the bills' list says the total the search counted where it stopped short of it. */
export function resultParts(
  counts: { sections: number; acts: number; messages: number; bills: number },
  limit: number,
  billsTotal?: number | null,
) {
  const part = (key: string, n: number, one: string, many: string, total?: number | null) => {
    if (!n) return null;
    if (total != null && total > n) return { key, words: `${total.toLocaleString("en-US")} ${many}` };
    const atLeast = n >= limit && total == null ? "at least " : "";
    return { key, words: `${atLeast}${n.toLocaleString("en-US")} ${n === 1 ? one : many}` };
  };
  return [
    part("sections", counts.sections, "statute", "statutes"),
    part("acts", counts.acts, "session law", "session laws"),
    part("bills", counts.bills, "bill", "bills", billsTotal),
    part("messages", counts.messages, "governor's message", "governor's messages"),
  ].filter((x): x is { key: string; words: string } => !!x);
}

/** What a search found, in one sentence: "Found at least 50 statutes, 12 session laws and 25 bills for “water”." */
export function resultsWords(
  counts: { sections: number; acts: number; messages: number; bills: number },
  q: string,
  limit: number,
  billsTotal?: number | null,
) {
  const parts = resultParts(counts, limit, billsTotal).map((p) => p.words);
  if (!parts.length) return `Nothing found for “${q}”.`;
  const list = parts.length > 1 ? `${parts.slice(0, -1).join(", ")} and ${parts.at(-1)}` : parts[0];
  return `Found ${list} for “${q}”.`;
}

/** The sentence on the page, each list's count a link down to it. Read out when the lists change. */
function FoundLine({ parts, q }: { parts: { key: string; words: string }[]; q: string }) {
  if (!parts.length) return null;
  return (
    <p className="search-found" role="status">
      Found{" "}
      {parts.map((p, i) => (
        <span key={p.key}>
          {i > 0 && (i === parts.length - 1 ? " and " : ", ")}
          <a href={`#found-${p.key}`}>{p.words}</a>
        </span>
      ))}{" "}
      for “{q}”.
    </p>
  );
}

const EXAMPLES = ["groundwater", '"water rights"', "charter school", "short-term rental OR vacation rental"];

/** The page before a search: what each list searches and from when, a few searches to try, and how words match.
 * The years are the search tool's own (its coverage notes); the statutes' are the compilations held. */
function SearchStart() {
  const cov = useTool("coverage", {});
  const comps: { year: number }[] = cov.data?.result?.compilations ?? [];
  const years = comps.map((c) => c.year);
  const statuteYears = years.length ? `${Math.min(...years)}–${Math.max(...years)}` : null;
  const messages = cov.data?.result?.people?.governor_messages as number | undefined;
  return (
    <div className="search-start">
      <section aria-labelledby="searched-h">
        <h2 id="searched-h">What is searched</h2>
        <dl className="search-scope">
          <dt>Statutes</dt>
          <dd>
            Each section's newest compiled text{statuteYears && <>, from the compilations of {statuteYears}</>}. From
            and To narrow it by the compilation's year.
          </dd>
          <dt>Session laws</dt>
          <dd>
            The text of each act's sections from 1997 on. Older acts are listed by chapter on each session's page.
          </dd>
          <dt>Bills</dt>
          <dd>Short titles, passed or not, from 1997 on; every word must be in the title. Newest first.</dd>
          <dt>Governor's messages</dt>
          <dd>
            {messages ? `The ${messages.toLocaleString("en-US")} messages` : "The messages"}, 1912 on, from Arizona
            Memory's message volumes and the Session Laws.
          </dd>
        </dl>
      </section>
      <aside className="search-tips" aria-labelledby="tips-h">
        <h2 id="tips-h">Try</h2>
        <ul className="search-examples">
          {EXAMPLES.map((e) => (
            <li key={e}>
              <Link to={`/search?q=${encodeURIComponent(e)}`}>{e}</Link>
            </li>
          ))}
        </ul>
        <h2>How words match</h2>
        <ul>
          <li>A word finds its other forms in statutes, session laws and messages: rights finds right.</li>
          <li>In bills' titles, the letters typed match anywhere in a word: rent finds rental.</li>
          <li>Quote a phrase with straight quotes: "motor vehicle".</li>
          <li>OR between words finds either.</li>
          <li>To open a statute, type its number (28-2153) in the box at the top of the page.</li>
          <li>Older session laws are read from scans; a misread word can hide a match.</li>
        </ul>
      </aside>
    </div>
  );
}

/** The search's note on what each list searched, in a reader's words (coverage's *_searched). */
export function searchedWords(note: unknown): string {
  const t = String(note ?? "");
  return t
    .replace(
      /^newest snapshot text of each section \(year bounds apply to that snapshot's year\)$/,
      "Searched: each section's newest compiled text; From and To narrow it by that compilation's year.",
    )
    .replace(
      /^act units of sessions from (\d{4}) on \(year bounds apply to the session year\)$/,
      "Searched: the sections of each act from $1 on; From and To narrow it by the session's year.",
    )
    .replace(
      /^the governor's messages printed in the Session Laws, (\d{4}) on$/,
      "Searched: the governor's messages printed in the Session Laws, $1 on.",
    )
    .replace(
      /^bills' short titles, passed or not: (.+); every term must appear in the title; newest first; `offset` pages$/,
      (_, sources: string) =>
        `Searched: bills' short titles, passed or not, from ${sources.replace("as Wayback holds them", "as the Wayback Machine holds them")}; every word must be in the title; newest first. From and To narrow it by the session's year.`,
    )
    .replace(/\bsnapshot\b/g, "compilation");
}

/** "Title 45, Waters; " before a result's year, from the section's number; nothing until the names have loaded. */
export function titleWords(
  section: string,
  name: (title: string, year?: number | string | null) => string | null,
  year?: number | string | null,
) {
  const t = section.match(/^(\d+)[-.]/)?.[1];
  const n = t ? name(t, year) : null;
  return n ? `Title ${t}, ${n}; ` : "";
}

export function Search() {
  const [params, setParams] = useSearchParams();
  const q = params.get("q") ?? "";
  const kind = params.get("kind") ?? "all";
  const from = params.get("from") ?? "";
  const to = params.get("to") ?? "";
  const [draft, setDraft] = useState(q);
  const tabsId = useTabsId();

  const set = (patch: Record<string, string>) => {
    const next = new URLSearchParams(params);
    for (const [k, v] of Object.entries(patch)) {
      if (v) next.set(k, v);
      else next.delete(k);
    }
    setParams(next);
  };

  return (
    <div>
      {/* the words searched sit in the heading, so the tab is named for them ("Search “vacation rentals” | azlex") */}
      <h1>
        Search
        {q && <span className="heading"> “{q}”</span>}
      </h1>
      <form
        className="filters"
        onSubmit={(e) => {
          e.preventDefault();
          set({ q: draft.trim() });
        }}
      >
        <input
          type="search"
          value={draft}
          onChange={(e) => setDraft(e.target.value)}
          placeholder="Words to find, e.g. vehicle registration"
          aria-label="Search"
          autoFocus
        />
        <label>
          From<span className="sr-only"> year</span>{" "}
          <input
            type="number"
            inputMode="numeric"
            min={1900}
            max={2100}
            placeholder="year"
            value={from}
            onChange={(e) => set({ from: e.target.value })}
          />
        </label>
        <label>
          To<span className="sr-only"> year</span>{" "}
          <input
            type="number"
            inputMode="numeric"
            min={1900}
            max={2100}
            placeholder="year"
            value={to}
            onChange={(e) => set({ to: e.target.value })}
          />
        </label>
        <button type="submit">Search</button>
      </form>
      <Tabs
        id={tabsId}
        label="What to search"
        items={KINDS}
        value={kind as (typeof KINDS)[number][0]}
        onChange={(k) => set({ kind: k === "all" ? "" : k })}
      />
      <TabPanel id={tabsId} value={kind}>
        {/* the results are keyed on the query, so a new search starts at its first page, not the last one's */}
        {q ? <Results key={`${q}|${kind}|${from}|${to}`} q={q} kind={kind} from={from} to={to} /> : <SearchStart />}
      </TabPanel>
    </div>
  );
}

/** The rows of one page of bill hits; `focusFirst` puts the keyboard on the first row when it arrives, so a reader
 * who pressed "Show the next 50" lands on what it brought. */
function BillRows({ bills, focusFirst = false }: { bills: any[]; focusFirst?: boolean }) {
  const first = useRef<HTMLAnchorElement>(null);
  useEffect(() => {
    if (focusFirst) first.current?.focus();
  }, [focusFirst]);
  return (
    <>
      {bills.map((b, i) => (
        <li key={`${b.session_slug}:${b.bill}`}>
          <div>
            <Link ref={i === 0 ? first : undefined} to={billHref(b.session_slug, b.bill)}>
              {billLabel(b.bill)}
            </Link>{" "}
            {billTitle(b.title)}
          </div>
          {relatedBills(b.title) && <div className="muted small">The Senate's index: {relatedBills(b.title)}</div>}
          <div className="muted small">
            {sessionName({ slug: b.session_slug })}
            {b.year ? ` (${b.year})` : ""};{" "}
            {b.chapter ? (
              <Link to={actHref({ session_slug: b.session_slug, year: b.year, chapter: b.chapter })}>
                {becameWords(b)}
              </Link>
            ) : b.vetoed ? (
              <Link to={`/vetoes/${encodeURIComponent(b.session_slug)}/${encodeURIComponent(b.bill)}`}>
                {becameWords(b)}
              </Link>
            ) : (
              becameWords(b)
            )}
            {foundWords(b.found_in)}
          </div>
        </li>
      ))}
    </>
  );
}

/** A further page of bill hits, asked for at its offset; a loading row while it comes, and nothing where it is empty. */
function BillPage({
  q,
  from,
  to,
  offset,
  onLoaded,
}: {
  q: string;
  from: string;
  to: string;
  offset: number;
  /** the parent's state setter, stable across renders */
  onLoaded: (page: { offset: number; rows: number }) => void;
}) {
  const res = useTool("search", {
    query: q,
    kind: "bills",
    year_from: from || undefined,
    year_to: to || undefined,
    limit: LIMIT,
    offset,
  });
  const rows: any[] | undefined = res.data?.result?.bills;
  useEffect(() => {
    if (rows) onLoaded({ offset, rows: rows.length });
  }, [rows, offset, onLoaded]);
  if (res.isPending)
    return (
      <li className="muted" role="status">
        Loading the next {LIMIT}…
      </li>
    );
  if (res.error)
    return (
      <li className="muted" role="status">
        The next page did not load: {String(res.error.message ?? res.error)}
      </li>
    );
  if (!rows?.length)
    return (
      <li className="muted" role="status">
        No more bills match.
      </li>
    );
  return <BillRows bills={rows} focusFirst />;
}

function Results({ q, kind, from, to }: { q: string; kind: string; from: string; to: string }) {
  const titleName = useTitleNames();
  const limit = LIMIT;
  const res = useTool("search", {
    query: q,
    kind,
    year_from: from || undefined,
    year_to: to || undefined,
    limit,
  });
  // the Bills tab pages: the tool gives 50 a call, so "Show the next 50" adds a page at the next offset
  const [pages, setPages] = useState(1);
  // each further page's rows by its offset, as they arrive: the heading counts what is shown, the button what is left
  const [pageRows, setPageRows] = useState<Record<number, number>>({});
  const addPage = useCallback(
    (p: { offset: number; rows: number }) => setPageRows((r) => ({ ...r, [p.offset]: p.rows })),
    [],
  );
  if (res.isPending) return <Skeleton label="Searching…" rows={6} />;
  if (res.error) return <Failed what="the search results" error={res.error} retry={() => res.refetch()} />;
  // a citation of a section held only outside the years asked answers no result, and a note says where it is held
  const r = res.data.result ?? { sections: [], acts: [], messages: [], bills: [] };
  const bills: any[] = r.bills ?? [];
  const total = (res.data.coverage?.bills_matched as number | null | undefined) ?? null;
  const shown = bills.length + Object.values(pageRows).reduce((a, b) => a + b, 0);
  const lastPage = pages > 1 ? pageRows[(pages - 1) * LIMIT] : undefined;
  const none = !r.sections?.length && !r.acts?.length && !r.messages?.length && !bills.length;
  return (
    // bills' titles are read from posted text, not scans: the OCR note is the other lists' alone
    <EnvelopeView
      env={
        kind === "bills"
          ? { ...res.data, caveats: res.data.caveats?.filter((c: any) => c.code !== "ocr_text") }
          : res.data
      }
    >
      {/* the counts at the top, each a link down to its list; a screen reader hears them when the lists change */}
      <FoundLine
        q={q}
        parts={resultParts(
          { sections: r.sections.length, acts: r.acts.length, messages: r.messages.length, bills: bills.length },
          limit,
          total,
        )}
      />
      {none && (
        <section className="card muted">
          Nothing matched. Every word must appear (or one side of an OR); a misread word in an older session law's scan
          can hide a match.
        </section>
      )}
      {r.sections.length > 0 && (
        <section className="card" id="found-sections">
          <h2>
            Statutes <span className="muted">({countWords(r.sections.length)})</span>
          </h2>
          <p className="muted small">
            {res.data.coverage.read_as
              ? /^a citation of sections\b/.test(String(res.data.coverage.read_as))
                ? "The search cites sections, so those held are shown alone; search their words to find others."
                : "The search is a citation, so the section it cites is shown alone; search its words to find others."
              : searchedWords(res.data.coverage.sections_searched)}
          </p>
          <ul className="results">
            {r.sections.map((s: any) => (
              <li key={`${s.section}:${s.compilation_year}`}>
                <div>
                  <SectionLink section={s.section}>§ {s.section}</SectionLink> {s.heading}{" "}
                  <span className="muted small">
                    ({titleWords(s.section, titleName, s.compilation_year)}
                    {s.compilation_year} text)
                  </span>
                </div>
                <Snippet text={s.snippet} />
              </li>
            ))}
          </ul>
        </section>
      )}
      {r.acts.length > 0 && (
        <section className="card" id="found-acts">
          <h2>
            Session laws <span className="muted">({countWords(r.acts.length)})</span>
          </h2>
          <p className="muted small">{searchedWords(res.data.coverage.acts_searched)}</p>
          <ul className="results">
            {r.acts.map((a: any) => (
              <li key={a.unit_id}>
                <div>
                  <Link to={actHref(a)}>{actLabel(a)}</Link>
                  {a.subject && <span className="muted"> ({a.subject.toLowerCase()})</span>}
                </div>
                <Snippet text={a.snippet} />
              </li>
            ))}
          </ul>
        </section>
      )}
      {bills.length > 0 && (
        <section className="card" id="found-bills">
          <h2>
            Bills <span className="muted">({billCountWords(shown, limit, total)})</span>
          </h2>
          <p className="muted small">{searchedWords(res.data.coverage.bills_searched)}</p>
          <ul className="results">
            <BillRows bills={bills} />
            {kind === "bills" &&
              Array.from({ length: pages - 1 }, (_, i) => (
                <BillPage key={i + 1} q={q} from={from} to={to} offset={(i + 1) * LIMIT} onLoaded={addPage} />
              ))}
          </ul>
          {kind === "bills" &&
            bills.length >= limit &&
            (lastPage == null || lastPage >= LIMIT) &&
            (total == null || shown < total) && (
              <p>
                <button type="button" onClick={() => setPages(pages + 1)}>
                  Show the next {total != null ? Math.min(LIMIT, total - shown) : LIMIT}
                  {total != null && total - shown > LIMIT
                    ? ` of the ${(total - shown).toLocaleString("en-US")} more`
                    : ""}
                </button>
              </p>
            )}
          {kind !== "bills" && bills.length >= limit && (
            <p className="muted small">Only the newest {limit} are shown here; the Bills tab pages through the rest.</p>
          )}
        </section>
      )}
      {r.messages.length > 0 && (
        <section className="card" id="found-messages">
          <h2>
            Governor's messages <span className="muted">({countWords(r.messages.length)})</span>
          </h2>
          <ul className="results">
            {r.messages.map((m: any, i: number) => (
              <li key={i}>
                <div>
                  {m.year}: {quiet(m.title)} <span className="muted">({quiet(m.governor)})</span>
                </div>
                <Snippet text={m.snippet} />
              </li>
            ))}
          </ul>
        </section>
      )}
    </EnvelopeView>
  );
}
