// A title's table of contents as one compilation holds it: chapters, articles and each section's heading.
import { Marked } from "../components/Text.tsx";
import { useEffect, useMemo, useState } from "react";
import { Failed } from "../components/Failed.tsx";
import { Link, useLocation, useParams, useSearchParams } from "react-router";
import { type Caveat, useTool } from "../api.ts";
import { Coverage } from "../components/Envelope.tsx";
import { Entry } from "../components/Entry.tsx";
import { Skeleton } from "../components/Skeleton.tsx";
import { num } from "../format.ts";

type Sec = { section: string; heading: string | null; versions: number };
type Article = { article: string; name: string | null; sections: Sec[] };
type Chapter = { chapter: string | null; name: string | null; sections: Sec[]; articles: Article[] };

const SMALL = new Set(["a", "an", "and", "as", "at", "by", "for", "in", "of", "on", "or", "the", "to", "with"]);

/** "INCOMPETENCE TO STAND TRIAL" → "Incompetence to Stand Trial": the compilation prints names in capitals. */
export function nameCase(s: string | null) {
  if (!s || s !== s.toUpperCase()) return s;
  return s
    .toLowerCase()
    .split(" ")
    .map((w, i) => (i > 0 && SMALL.has(w) ? w : w.replace(/^[a-z]/, (c) => c.toUpperCase())))
    .join(" ");
}

const count = (n: number) => (n === 1 ? "1 section" : `${num(n)} sections`);
const allSections = (ch: Chapter) => [...ch.sections, ...ch.articles.flatMap((a) => a.sections)];

export function Title() {
  const { title = "" } = useParams();
  const [params, setParams] = useSearchParams();
  const year = params.get("year") ?? "";
  const [q, setQ] = useState("");
  const [allOpen, setAllOpen] = useState(false);
  const res = useTool("get_title", year ? { title, year } : { title });
  const r = res.data?.result;
  const chapters: Chapter[] = useMemo(() => r?.chapters ?? [], [r]);

  // a filter keeps the sections whose number or heading has every word, and opens the chapters holding them
  const shown = useMemo(() => {
    const words = q.trim().toLowerCase().split(/\s+/).filter(Boolean);
    if (!words.length) return chapters;
    const hit = (s: Sec) => words.every((w) => `${s.section} ${s.heading ?? ""}`.toLowerCase().includes(w));
    return chapters
      .map((ch) => ({
        ...ch,
        sections: ch.sections.filter(hit),
        articles: ch.articles.map((a) => ({ ...a, sections: a.sections.filter(hit) })).filter((a) => a.sections.length),
      }))
      .filter((ch) => allSections(ch).length);
  }, [chapters, q]);
  const open = allOpen || q.trim() !== "";
  const filterWords = q.trim().split(/\s+/).filter(Boolean);
  // a section page's crumb links to its chapter (#chapter-41): open it and bring it into view once it is drawn
  const { hash } = useLocation();
  useEffect(() => {
    if (!hash || !chapters.length) return;
    const el = document.getElementById(decodeURIComponent(hash.slice(1)));
    if (el instanceof HTMLDetailsElement) {
      el.open = true;
      el.scrollIntoView({ block: "start" });
    }
  }, [hash, chapters]);

  return (
    <div className="section-page title-page">
      <Entry
        run={
          <p className="crumbs">
            <Link to="/compilations">Compilations</Link> › A.R.S.
          </p>
        }
        title={<>Title {r?.title ?? title}</>}
        // the compilation shown, not the year asked: a year no compilation holds the title in is answered by
        // another, and the note below says which
        titleKey={r?.compilation_year}
        subject={r?.title_name}
        finding={
          r
            ? `${count(r.sections)} in ${chapters.length === 1 ? "one chapter" : `${num(chapters.length)} chapters`}, as compiled in ${r.compilation_year}; the title is held in ${r.years.length === 1 ? "one compilation" : `${num(r.years.length)} compilations, ${r.years[0]} to ${r.years.at(-1)}`}.`
            : null
        }
        vitals={
          r
            ? [
                { label: "Sections", value: num(r.sections) },
                { label: "Chapters", value: num(chapters.length) },
                { label: "Articles", value: num(chapters.reduce((n, ch) => n + ch.articles.length, 0)) || null },
                { label: "Compilations held", value: num(r.years.length) },
                { label: "First held", value: r.years[0] },
              ]
            : undefined
        }
        caveats={res.data?.caveats as Caveat[] | undefined}
      />
      {res.isPending && <Skeleton label={`Reading title ${title}…`} rows={8} />}
      {res.error && <Failed what={`title ${title}`} error={res.error} retry={() => res.refetch()} />}
      {res.data && (
        <>
          {r && (
            <>
              <div className="asof card">
                <label>
                  As compiled in{" "}
                  <select
                    value={String(r.compilation_year)}
                    onChange={(e) => setParams({ year: e.target.value })}
                    aria-label="Compilation year"
                  >
                    {r.years.toReversed().map((y: number) => (
                      <option key={y} value={y}>
                        {y}
                      </option>
                    ))}
                  </select>
                </label>
                {/* the counts are in the entry's finding above */}
              </div>
              <div className="filters">
                <input
                  type="search"
                  value={q}
                  onChange={(e) => setQ(e.target.value)}
                  placeholder="Filter sections by number or heading"
                  aria-label="Filter sections"
                />
                {!q && (
                  <button type="button" onClick={() => setAllOpen(!allOpen)}>
                    {allOpen ? "Close all chapters" : "Open all chapters"}
                  </button>
                )}
                <span className="muted small" role="status">
                  {q && <>{count(shown.reduce((n, ch) => n + allSections(ch).length, 0))} match</>}
                </span>
              </div>
              {/* the chapters are disclosures, not headings: this names the list the article headings sit in */}
              <h2 className="sr-only">Chapters and articles</h2>
              <section className="card toc">
                {!shown.length && <p className="muted">No section number or heading has those words.</p>}
                {shown.map((ch) => (
                  <details
                    key={`${ch.chapter}-${open}`}
                    id={ch.chapter ? `chapter-${ch.chapter}` : undefined}
                    open={open || undefined}
                  >
                    <summary>
                      <span className="toc-label">
                        {ch.chapter ? `Chapter ${ch.chapter}` : "Not placed in a chapter"}
                      </span>
                      {ch.name && <span className="toc-name">{nameCase(ch.name)}</span>}
                      <span className="toc-count">{count(allSections(ch).length)}</span>
                    </summary>
                    <Sections list={ch.sections} year={r.compilation_year} words={filterWords} />
                    {ch.articles.map((a) => (
                      <div key={a.article} className="toc-article">
                        <h3>
                          Article {a.article}
                          {a.name && <span className="toc-name"> {nameCase(a.name)}</span>}
                        </h3>
                        <Sections list={a.sections} year={r.compilation_year} words={filterWords} />
                      </div>
                    ))}
                  </details>
                ))}
              </section>
            </>
          )}
          <Coverage coverage={res.data.coverage} />
        </>
      )}
    </div>
  );
}

function Sections({ list, year, words }: { list: Sec[]; year: number; words: string[] }) {
  if (!list.length) return null;
  return (
    <ul className="toc-sections">
      {list.map((s) => (
        <li key={s.section}>
          <Link to={`/ars/${encodeURIComponent(s.section)}?as_of=${year}`}>§ {s.section}</Link>
          {/* the filter's words are marked where they fell, so the reader sees why a section stayed */}
          <span>
            {s.heading ? <Marked text={s.heading} words={words} /> : <span className="muted">no heading</span>}
          </span>
        </li>
      ))}
    </ul>
  );
}
