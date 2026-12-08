// The Attorney General's opinions (get_opinions): azag.gov's from 1994 with their text, and the Arizona Memory
// Project's scans from 1866, read by machine. An official's legal opinion is public domain (the government edicts
// doctrine), so the text of both is given. Advice, not law.
import { useState } from "react";
import { Link, useParams, useSearchParams } from "react-router";
import { useTool, type Caveat } from "../api.ts";
import { Entry } from "../components/Entry.tsx";
import { Caveats, Coverage } from "../components/Envelope.tsx";
import { Failed } from "../components/Failed.tsx";
import { Skeleton } from "../components/Skeleton.tsx";
import { WebLink } from "../components/WebLink.tsx";
import { datesInWords, num, voteDate } from "../format.ts";

export type Opinion = {
  number: string | null;
  number_printed: string | null;
  request_number: string | null;
  date: string | null;
  year: number | null;
  attorney_general: string | null;
  title: string | null;
  status: string | null;
  source: string | null;
  text_from: string | null;
  confidence: number | null;
  pages: number | null;
  url: string | null;
  wayback_url: string | null;
  azmemory_url: string | null;
  node_id: string | null;
  citation: string | null;
  cites?: string[];
  code1939_cites?: string[];
  cite_found_in?: string | null;
  /** cites whose number then held an earlier section (a later act added, renumbered or replaced the one held now) */
  cites_of_earlier_sections?: string[];
  /** on a section's list: in words, how the opinion's cite of it is of an earlier section with this number */
  cites_earlier_section?: string;
  /** other Arizona Memory items holding the same letter */
  also_at?: string[];
  text?: string | null;
};

// "I24-013", "24-013", "62-1-L", "R24-020": a number typed into the words box is looked up as one
const NUMBER = /^[IR]?\d{2}-\d{1,3}(?:-[A-Z])?$/i;

const STATUS: Record<string, string> = { withdrawn: "Withdrawn", pending: "Requested, not yet issued" };

/** The opinion's name as printed: its number, or the catalog's label where it has none. */
export const opinionName = (o: Pick<Opinion, "number" | "number_printed" | "node_id" | "request_number">) =>
  o.number_printed ??
  o.number ??
  (o.request_number ? `Request ${o.request_number}` : o.node_id ? `Item ${o.node_id}` : "Opinion");

/** The title where it says what the opinion is about; Arizona Memory's are mostly the catalog's label ("Arizona
 * Attorney General Opinion 63-40"), which only repeats the number. */
export const opinionSubject = (o: Pick<Opinion, "title" | "number" | "number_printed">) =>
  o.title &&
  !/^Arizona Attorney General Opinion\b/i.test(o.title) &&
  o.title !== o.number_printed &&
  o.title !== o.number
    ? o.title
    : null;

/** Where the opinion is read: azag.gov's page, or the scan at Arizona Memory, or the archived copy. */
export function opinionLink(
  o: Pick<Opinion, "url" | "azmemory_url" | "wayback_url">,
): { href: string; label: string } | null {
  const href = o.url ?? o.azmemory_url ?? o.wayback_url;
  if (!href) return null;
  if (/azmemory\.azlibrary\.gov/.test(href)) return { href, label: "The scan at Arizona Memory" };
  if (/web\.archive\.org/.test(href)) return { href, label: "The archived copy" };
  return { href, label: "At azag.gov" };
}

/** A note in words as a sentence: its first letter capitalized, a full stop at its end. */
export const sentence = (t: string) => `${t.charAt(0).toUpperCase()}${t.slice(1)}${/[.?!]$/.test(t) ? "" : "."}`;

/** An Arizona Memory link by its item number ("item 68582"), else "another copy". */
export const alsoAtLabel = (u: string) => {
  const m = /\/nodes\/view\/(\d+)/.exec(u);
  return m ? `item ${m[1]}` : "another copy";
};

/** The Arizona Memory items written by the Highway Department's special counsel, not the Attorney General, from the
 * caveat that names them (builds from 2026-12-06). */
export const counselItems = (caveats: Caveat[] | undefined) =>
  new Set((caveats ?? []).flatMap((c) => (Array.isArray(c.highway_counsel) ? c.highway_counsel.map(String) : [])));

/** Who wrote the letter: the Attorney General, or the special counsel whose letter is filed among the opinions. */
export const authorWords = (o: Pick<Opinion, "attorney_general" | "node_id">, counsel: Set<string>) =>
  o.node_id && counsel.has(String(o.node_id))
    ? `By H. A. Elliott, special counsel to the Highway Department${o.attorney_general ? `, in Attorney General ${o.attorney_general}'s time` : ""}`
    : o.attorney_general
      ? `By Attorney General ${o.attorney_general}`
      : "Attorney General not read";

/** An opinion's own page: by number, the printed label where it has none, or a pending request's number. */
export function opinionHref(o: Pick<Opinion, "number" | "number_printed" | "request_number">) {
  const key = o.number ?? o.number_printed ?? o.request_number;
  return key ? `/opinions/${encodeURIComponent(key)}` : null;
}

/** The status where the printed number does not already say it ("22-004 (withdrawn and superseded)"). */
export const statusWords = (o: Pick<Opinion, "status" | "number_printed">) =>
  o.status && STATUS[o.status] && !(o.number_printed ?? "").toLowerCase().includes(o.status) ? STATUS[o.status] : null;

/** The tool's arguments for what the reader asked: a number typed alone is a number, anything else words. */
export function opinionArgs(p: { q?: string; section?: string; from?: string; to?: string }, thisYear: number) {
  const q = p.q?.trim() ?? "";
  const args: Record<string, string | number | undefined> = {
    number: NUMBER.test(q) ? q : undefined,
    query: q && !NUMBER.test(q) ? q : undefined,
    section: p.section?.trim() || undefined,
    year_from: p.from && /^\d{4}$/.test(p.from) ? Number(p.from) : undefined,
    year_to: p.to && /^\d{4}$/.test(p.to) ? Number(p.to) : undefined,
  };
  const asked = Object.values(args).some((v) => v !== undefined);
  // nothing asked: the last few years' opinions, newest at the end
  if (!asked) args.year_from = thisYear - 3;
  return { args: { ...args, limit: 200 } as Record<string, string | number | undefined>, asked };
}

// the year the page was loaded in, for the opening list of the newest opinions
const THIS_YEAR = new Date().getFullYear();

function Cites({ o }: { o: Opinion }) {
  const ars = o.cites ?? [];
  const old = o.code1939_cites ?? [];
  const earlier = new Set(o.cites_of_earlier_sections ?? []);
  if (!ars.length && !old.length) return <span className="muted">none found</span>;
  return (
    <>
      {ars.map((s, i) => (
        <span key={s}>
          {i > 0 && ", "}
          <Link to={`/ars/${encodeURIComponent(s)}`}>{s}</Link>
          {earlier.has(s) && (
            <>
              {" "}
              <span className="unsure">(then an earlier section)</span>
            </>
          )}
        </span>
      ))}
      {old.length > 0 && (
        <span className="muted">
          {ars.length > 0 && "; "}1939 Code {old.join(", ")}
        </span>
      )}
    </>
  );
}

export function OpinionsTable({
  rows,
  caption,
  counsel = new Set(),
}: {
  rows: Opinion[];
  caption: string;
  /** the items written by the Highway Department's special counsel (counselItems) */
  counsel?: Set<string>;
}) {
  return (
    <div className="table-wrap">
      <table className="stack-table">
        <caption className="sr-only">{caption}</caption>
        <thead>
          <tr>
            <th>Opinion</th>
            <th>Date</th>
            <th>Attorney General</th>
            <th>Subject</th>
            <th>Sections cited</th>
          </tr>
        </thead>
        <tbody>
          {rows.map((o, i) => {
            const href = opinionHref(o);
            return (
              <tr key={`${o.number ?? o.node_id ?? ""}-${o.date}-${i}`}>
                <td className="nowrap stack-head">
                  {href ? (
                    <Link to={href}>{opinionName(o)}</Link>
                  ) : opinionLink(o) ? (
                    <WebLink href={opinionLink(o)!.href}>{opinionName(o)}</WebLink>
                  ) : (
                    opinionName(o)
                  )}
                  {statusWords(o) && <span className="small muted since-note">{statusWords(o)}</span>}
                </td>
                <td className="nowrap" data-label="Date">
                  {voteDate(o.date) ?? o.year ?? <span className="muted">no date read</span>}
                </td>
                <td data-label="Attorney General">
                  {o.attorney_general ?? "—"}
                  {o.node_id && counsel.has(String(o.node_id)) && (
                    <span className="small muted since-note">letter by the Highway Department's counsel</span>
                  )}
                </td>
                <td className="stack-wide" data-label="Subject">
                  {opinionSubject(o) ?? <span className="muted">no subject printed</span>}
                </td>
                <td className="small" data-label="Sections cited">
                  <Cites o={o} />
                  {o.cites_earlier_section && (
                    <span className="small muted since-note">{datesInWords(sentence(o.cites_earlier_section))}</span>
                  )}
                </td>
              </tr>
            );
          })}
        </tbody>
      </table>
    </div>
  );
}

export function Opinions() {
  const [params, setParams] = useSearchParams();
  const asked = {
    q: params.get("q") ?? "",
    section: params.get("section") ?? "",
    from: params.get("from") ?? "",
    to: params.get("to") ?? "",
  };
  const [draft, setDraft] = useState(asked);
  const { args, asked: any } = opinionArgs(asked, THIS_YEAR);
  const res = useTool("get_opinions", args);
  const rows: Opinion[] = res.data?.result ?? [];
  const cov = res.data?.coverage as { opinions?: number; years?: [number, number]; matched?: number } | undefined;
  return (
    <div>
      <Entry
        title="Attorney General opinions"
        subject="The Attorney General's answers to the officials who ask: advice, not law. azag.gov's opinions from 1994, and the Arizona Memory Project's scans back to territorial days, each with its text."
        finding={
          cov?.opinions
            ? `${num(cov.opinions)} opinions${cov.years ? `, ${cov.years[0]}–${cov.years[1]}` : ""}; each lists the sections of the statutes its text names.`
            : null
        }
        caveats={res.data?.caveats as Caveat[] | undefined}
      />
      <form
        className="filters"
        role="search"
        aria-label="Opinions"
        onSubmit={(e) => {
          e.preventDefault();
          const next = Object.fromEntries(Object.entries(draft).filter(([, v]) => v.trim()));
          setParams(next);
        }}
      >
        <input
          type="search"
          value={draft.q}
          onChange={(e) => setDraft({ ...draft, q: e.target.value })}
          placeholder="Words, or a number (I24-013)"
          aria-label="Words or an opinion's number"
        />
        <input
          value={draft.section}
          onChange={(e) => setDraft({ ...draft, section: e.target.value })}
          placeholder="A section cited (41-1001)"
          aria-label="A section the opinion cites"
          size={18}
        />
        <input
          value={draft.from}
          onChange={(e) => setDraft({ ...draft, from: e.target.value })}
          placeholder="From year"
          aria-label="From year"
          inputMode="numeric"
          size={8}
        />
        <input
          value={draft.to}
          onChange={(e) => setDraft({ ...draft, to: e.target.value })}
          placeholder="To year"
          aria-label="To year"
          inputMode="numeric"
          size={8}
        />
        <button type="submit">Find</button>
      </form>
      {res.isPending ? (
        <Skeleton label="Reading the opinions…" shape="table" rows={10} />
      ) : res.error ? (
        <Failed what="the opinions" error={res.error} retry={() => res.refetch()} />
      ) : !cov?.opinions ? (
        // an index built without the opinions: its note says so, and there is no list to search
        <p className="muted">This index was built without the Attorney General's opinions.</p>
      ) : (
        <>
          <h2>
            {any ? "Opinions found" : `Opinions since ${args.year_from}`}{" "}
            <span className="muted small">{num(cov?.matched ?? rows.length)}</span>
          </h2>
          {rows.length ? (
            <section className="card">
              <OpinionsTable
                rows={rows}
                caption={any ? "The opinions found" : "The newest opinions"}
                counsel={counselItems(res.data?.caveats as Caveat[] | undefined)}
              />
            </section>
          ) : (
            <p className="muted">
              No opinion matches.{" "}
              {/* "16-544" reads as an opinion's number too; a reader who typed a section most likely meant one */}
              {args.number && /^\d{1,2}-\d{3,}/.test(String(args.number)) ? (
                <Link to={`/opinions?section=${encodeURIComponent(String(args.number))}`}>
                  Opinions naming § {String(args.number)}
                </Link>
              ) : (
                "Try fewer words, a section alone, or a span of years."
              )}
            </p>
          )}
          <Coverage coverage={res.data?.coverage} />
        </>
      )}
    </div>
  );
}

/** How the text was read: "read by machine from the scan", "read against the scan by a human reviewer". */
export function readWords(from: string | null | undefined) {
  if (!from) return null;
  if (from.startsWith("ocr")) return "Read by machine from the scan";
  if (from === "pdf text layer") return "The PDF's own text";
  if (from === "page") return "azag.gov's page";
  if (from === "a human reviewer") return "Read against the scan by a human reviewer";
  return from;
}

/** "page 3", "pages 2 and 5", "pages 1, 4 and 6" */
export const pageList = (pages: number[]) =>
  pages.length === 1 ? `page ${pages[0]}` : `pages ${pages.slice(0, -1).join(", ")} and ${pages[pages.length - 1]}`;

/** This opinion's pages out of a caveat's {number: [pages]} map, by any of the keys the tool uses. */
export function opinionPages(o: Opinion, caveats: Caveat[], key: "low_pages" | "reviewed_pages") {
  const ids = [o.number, o.node_id, o.title].filter(Boolean).map(String);
  for (const c of caveats) {
    const m = c[key] as Record<string, number[]> | undefined;
    const hit = m && ids.map((id) => m[id]).find((v) => Array.isArray(v) && v.length);
    if (hit) return hit.toSorted((a, b) => a - b);
  }
  return [];
}

/** Above the text: the pages to check against the scan, and those a reviewer read (the caveat above says how it was read). */
function ReadingNote({ o, caveats }: { o: Opinion; caveats: Caveat[] }) {
  const low = opinionPages(o, caveats, "low_pages");
  const reviewed = opinionPages(o, caveats, "reviewed_pages");
  if (!low.length && !reviewed.length) return null;
  return (
    <p className="small muted">
      {low.length > 0 && `The machine read ${pageList(low)} with little confidence: expect errors there. `}
      {reviewed.length > 0 && `A human reviewer read ${pageList(reviewed)} against the scan.`}
    </p>
  );
}

/** One opinion: its facts, the sections it cites, and its text where azag.gov's is held. */
export function OpinionPage() {
  const { number = "" } = useParams();
  const res = useTool("get_opinions", { number, include_text: true, max_chars: 400_000, limit: 10 });
  const rows: Opinion[] = res.data?.result ?? [];
  const o = rows[0];
  const crumbs = (
    <p className="crumbs">
      <Link to="/opinions">Attorney General opinions</Link> › {o ? opinionName(o) : number}
    </p>
  );
  if (res.isPending) return <Skeleton label={`Reading opinion ${number}…`} shape="text" heading />;
  if (res.error) return <Failed what={`opinion ${number}`} error={res.error} retry={() => res.refetch()} />;
  if (!o)
    return (
      <Entry
        run={crumbs}
        title="No such opinion"
        caveats={res.data?.caveats as Caveat[]}
        finding={`Nothing is held under ${number}.`}
      />
    );
  const link = opinionLink(o);
  // the pages read under 70 and the pages a reviewer read are given in place, above the text
  const caveats = (res.data?.caveats as Caveat[] | undefined) ?? [];
  return (
    <div>
      <Entry
        run={crumbs}
        title={`Opinion ${opinionName(o)}`}
        subject={opinionSubject(o)}
        finding={
          <>
            {o.status === "withdrawn" ? "Withdrawn. " : o.status === "pending" ? "Requested, not yet issued. " : ""}
            {authorWords(o, counselItems(res.data?.caveats as Caveat[] | undefined))}
            {o.date ? `, ${voteDate(o.date)}` : o.year ? `, ${o.year}` : ""}.
          </>
        }
        vitals={[
          { label: "Request", value: o.request_number },
          { label: "Pages", value: o.pages ? num(o.pages) : null },
          { label: "From", value: o.source },
          { label: "Text", value: readWords(o.text_from) },
        ]}
        caveats={caveats.filter((c) => !c.low_pages && !c.reviewed_pages)}
      />
      {rows.length > 1 && (
        <p className="muted small">
          {num(rows.length)} opinions carry this number; the first is shown.{" "}
          {rows.slice(1).map((r, i) => (
            <span key={i}>
              {opinionName(r)} ({voteDate(r.date) ?? r.year}){i < rows.length - 2 ? ", " : "."}
            </span>
          ))}
        </p>
      )}
      <section className="card" aria-labelledby="op-cites">
        <h2 id="op-cites">Sections its text names</h2>
        <p>
          <Cites o={o} />
        </p>
        <p className="small muted">
          Found in the text by their numbers: a section named is one the opinion mentions, not one it decides.
        </p>
      </section>
      <section className="card" aria-labelledby="op-text">
        <h2 id="op-text">The opinion</h2>
        {o.text && <ReadingNote o={o} caveats={caveats} />}
        {o.text ? (
          <div className="opinion-text">
            {o.text.split(/\n{2,}/).map((p, i) => (
              <p key={i}>{p}</p>
            ))}
          </div>
        ) : (
          <p className="muted">No text is held for it.</p>
        )}
        {link && (
          <p>
            <WebLink href={link.href}>{link.label}</WebLink>
          </p>
        )}
        {(o.also_at ?? []).length > 0 && (
          <p className="small">
            The same letter is scanned again at Arizona Memory:{" "}
            {o.also_at!.map((u, i) => (
              <span key={u}>
                {i > 0 && ", "}
                <WebLink href={u}>{alsoAtLabel(u)}</WebLink>
              </span>
            ))}
            .
          </p>
        )}
        {o.citation && <p className="small muted">Cite as: {o.citation}</p>}
      </section>
      <Coverage coverage={res.data?.coverage} />
    </div>
  );
}

/** On a section's page: the opinions whose text names it, with their notes; nothing where none does. */
export function SectionOpinions({ section }: { section: string }) {
  const res = useTool("get_opinions", { section, limit: 100 });
  const rows: Opinion[] = res.data?.result ?? [];
  if (res.isPending || res.error || !rows.length) return null;
  const matched = (res.data?.coverage as { matched?: number } | undefined)?.matched ?? rows.length;
  return (
    <section className="card" aria-labelledby="section-opinions">
      <h2 id="section-opinions">
        Attorney General opinions naming it <span className="muted small">{num(matched)}</span>
      </h2>
      <Caveats caveats={res.data?.caveats as Caveat[]} />
      <OpinionsTable
        rows={rows}
        caption={`Attorney General opinions whose text names ${section}`}
        counsel={counselItems(res.data?.caveats as Caveat[] | undefined)}
      />
      {matched > rows.length && (
        <p className="small">
          <Link to={`/opinions?section=${encodeURIComponent(section)}`}>All {num(matched)} opinions naming it</Link>
        </p>
      )}
    </section>
  );
}
