// Which compilation years hold which titles: totals per year, and a year × title heat-map of the share archived.
import { titleNameIn, titleNameRuns, titleNames } from "../titleNames.ts";
import { useEffect, useMemo, useRef, useState } from "react";
import { Failed } from "../components/Failed.tsx";
import { Link, useNavigate, useSearchParams } from "react-router";
import { useTool } from "../api.ts";
import { Entry, type ContentsItem, type Vital } from "../components/Entry.tsx";
import { num } from "../format.ts";
import { Skeleton } from "../components/Skeleton.tsx";

type TitleRow = { title: number; title_name: string | null; archived: number | null; listed: number | null };
type Comp = {
  year: number;
  session: string;
  sources: string;
  section_files: number;
  titles: number;
  archived: number | null;
  listed: number | null;
  titles_detail?: TitleRow[];
};
/** A title the session laws touch but no compilation holds (coverage's `titles_not_compiled`). */
type Absent = {
  title: number;
  sections_in_acts: number;
  first_act_year: number | null;
  last_act_year: number | null;
  sections_repealed: number;
  /** acts that repeal the title as a whole, as "Laws 1995, ch. 132" */
  title_repealed_by?: string[];
  renumbered_to: { title: number; sections: number; year_from: number; year_to: number }[];
};

// share archived → bin 1..5 (0 = nothing archived); the CSS ramp is --seq-1..5. Most cells hold a sliver of their
// title, so the low end is spread: 2% and 24% are not the same answer
const BINS: [number, string][] = [
  [0.05, "under 5%"],
  [0.25, "5–25%"],
  [0.75, "25–75%"],
  [0.95, "75–95%"],
  [Infinity, "95% or more"],
];
const bin = (share: number) => (share <= 0 ? 0 : BINS.findIndex(([hi]) => share < hi) + 1);
const pct = (share: number) => `${Math.round(share * 100)}%`;

type Cell = {
  year: number;
  title: number;
  archived: number;
  listed: number | null;
  denom: number | null;
  estimated: boolean;
};

/** Share archived per (year, title). A year without a title listing borrows the nearest year's listed count, marked estimated. */
function cells(comps: Comp[]) {
  const listedBy = new Map<number, [number, number][]>(); // title → [year, listed]
  for (const c of comps)
    for (const t of c.titles_detail ?? []) {
      if (t.listed) (listedBy.get(t.title) ?? listedBy.set(t.title, []).get(t.title)!).push([c.year, t.listed]);
    }
  const nearest = (title: number, year: number) => {
    let best: [number, number] | undefined;
    for (const yl of listedBy.get(title) ?? [])
      if (!best || Math.abs(yl[0] - year) < Math.abs(best[0] - year)) best = yl;
    return best?.[1] ?? null;
  };
  const out = new Map<string, Cell>();
  for (const c of comps)
    for (const t of c.titles_detail ?? []) {
      const denom = t.listed || nearest(t.title, c.year);
      out.set(`${c.year}:${t.title}`, {
        year: c.year,
        title: t.title,
        archived: t.archived ?? 0,
        listed: t.listed,
        denom,
        estimated: !t.listed && denom != null,
      });
    }
  return out;
}

/** "Laws 1995, ch. 132" as a link to that act (by year: the act page lists any other session's chapter 132). */
function ActLabelLink({ label }: { label: string }) {
  const m = /^Laws (\d{4}), ch\. (\S+)$/.exec(label);
  return m ? <Link to={`/acts/${m[1]}/${encodeURIComponent(m[2])}`}>{label}</Link> : <>{label}</>;
}

/** Each year's share of sections archived, against the same counts the heat-map uses (a title the year does not
 * list borrows the nearest year's count), and whether any of it is estimated. */
export function yearShares(comps: Comp[]) {
  const grid = cells(comps);
  const out = new Map<number, { archived: number; denom: number; estimated: boolean }>();
  for (const cell of grid.values()) {
    if (!cell.denom) continue;
    const y = out.get(cell.year) ?? { archived: 0, denom: 0, estimated: false };
    y.archived += Math.min(cell.archived, cell.denom);
    y.denom += cell.denom;
    y.estimated ||= cell.estimated;
    out.set(cell.year, y);
  }
  return out;
}

/** Years as runs: [1999, 2000, 2001, 2003] → "1999–2001 and 2003". */
export function yearRuns(years: number[]) {
  const runs: [number, number][] = [];
  for (const y of years.toSorted((a, b) => a - b)) {
    const last = runs[runs.length - 1];
    if (last && y === last[1] + 1) last[1] = y;
    else runs.push([y, y]);
  }
  const words = runs.map(([a, b]) => (a === b ? String(a) : `${a}–${b}`));
  return words.length <= 1 ? (words[0] ?? "") : `${words.slice(0, -1).join(", ")} and ${words[words.length - 1]}`;
}

/** The heat-map's answer in a sentence: which years are whole, and how many hold only a sliver. */
export function shapeWords(shares: Map<number, { archived: number; denom: number }>) {
  const whole: number[] = [];
  const thin: number[] = [];
  for (const [year, y] of shares) {
    const s = y.archived / y.denom;
    if (s >= 0.95) whole.push(year);
    else if (s < 0.1) thin.push(year);
  }
  const parts = [];
  if (whole.length) parts.push(`Whole compilations (95% or more of the sections) are held for ${yearRuns(whole)}`);
  if (thin.length)
    parts.push(
      `${thin.length} ${thin.length === 1 ? "year holds" : "years hold"} under 10% of the sections (${yearRuns(thin)})`,
    );
  return parts.length ? `${parts.join("; ")}.` : null;
}

/** The opening's figures: how many compilations are held and over what years, how many are whole or thin by the
 * heat-map's own shares, the newest year's share of its listed sections, and the titles no compilation holds. */
export function compVitals(
  comps: Pick<Comp, "year" | "archived" | "listed">[],
  shares: Map<number, { archived: number; denom: number }>,
  absent: Pick<Absent, "title">[],
): Vital[] {
  const years = comps.map((c) => c.year).toSorted((a, b) => a - b);
  const whole: number[] = [];
  const thin: number[] = [];
  for (const [year, y] of shares) {
    if (!y.denom) continue;
    const share = y.archived / y.denom;
    if (share >= 0.95) whole.push(year);
    else if (share < 0.1) thin.push(year);
  }
  const newest = comps.find((c) => c.year === years[years.length - 1]);
  const ns = newest && shares.get(newest.year);
  const gone = absent.map((a) => a.title).toSorted((a, b) => a - b);
  return [
    { label: "Years held", value: num(comps.length), note: years.length ? yearRuns(years) : undefined },
    { label: "95% or more", value: num(whole.length), note: whole.length ? `years: ${yearRuns(whole)}` : "years" },
    { label: "Under 10%", value: num(thin.length), note: thin.length ? `years: ${yearRuns(thin)}` : "years" },
    {
      label: newest ? `Newest, ${newest.year}` : "Newest",
      value: ns?.denom ? pct(Math.min(1, ns.archived / ns.denom)) : null,
      note: newest?.listed != null ? `${num(newest.archived)} of ${num(newest.listed)} sections listed` : undefined,
    },
    {
      label: "In no compilation",
      value: num(gone.length),
      note: gone.length
        ? `${gone.length === 1 ? "title" : "titles"} ${gone.length === 1 ? gone[0] : `${gone.slice(0, -1).join(", ")} and ${gone[gone.length - 1]}`}`
        : "titles the acts touch",
    },
  ];
}

const SOURCE: Record<string, string> = { wayback: "the Wayback Machine", live: "azleg.gov" };
/** "live,wayback" → "azleg.gov and the Wayback Machine". */
export const sourceWords = (s: string) =>
  s
    .split(",")
    .map((x) => SOURCE[x.trim()] ?? x.trim())
    .join(" and ")
    .replace(/^the /, "The ");

/** A cell in words, for a screen reader: the same figures as the hover readout. */
function cellWords(
  cell: Cell | null,
  share: (c: Cell) => number,
  title: number,
  name: string,
  year: number,
  before: boolean,
) {
  const where = `Title ${title}${name ? ` (${name})` : ""}, ${year}`;
  if (before) return `${where}: not among the titles of any compilation held before this one`;
  if (!cell) return `${where}: none archived`;
  if (cell.denom && cell.archived > cell.denom)
    return `${where}: more archived than listed, ${num(cell.archived)} sections against ${num(cell.denom)} listed`;
  if (!cell.denom) return `${where}: ${num(cell.archived)} sections archived`;
  const against = cell.estimated
    ? `${num(cell.denom)} listed in the nearest year (none listed this year)`
    : `${num(cell.denom)} listed`;
  return `${where}: ${pct(share(cell))} archived, ${num(cell.archived)} sections of ${against}`;
}

function Heatmap({ comps, absent, onYear }: { comps: Comp[]; absent: Absent[]; onYear: (y: number) => void }) {
  const navigate = useNavigate();
  const [hover, setHover] = useState<{ cell: Cell | null; title: number; year: number; x: number; y: number } | null>(
    null,
  );
  const grid = useMemo(() => cells(comps), [comps]);
  const runs = useMemo(() => titleNameRuns(comps), [comps]);
  const titles = useMemo(() => {
    const names = titleNames(comps);
    const all = new Set<number>();
    for (const c of comps) for (const t of c.titles_detail ?? []) all.add(t.title);
    const gone = new Set(absent.map((a) => a.title));
    return [...all, ...gone]
      .toSorted((a, b) => a - b)
      .map((t) => ({ title: t, name: names.get(t) ?? "", absent: gone.has(t) }));
  }, [comps, absent]);
  const years = comps.map((c) => c.year);
  const share = (c: Cell) => (c.denom ? Math.min(1, c.archived / c.denom) : 1);
  // the first compilation that holds each title: the years before it are not gaps in that title
  const firstYear = useMemo(() => {
    const first = new Map<number, number>();
    for (const cell of grid.values())
      if (cell.archived > 0 && cell.year < (first.get(cell.title) ?? Infinity)) first.set(cell.title, cell.year);
    return first;
  }, [grid]);
  const openCell = (title: number, year: number) => navigate(`/titles/${title}?year=${year}`);

  // one cell takes Tab; the arrow keys move between cells (a roving tab stop), so the grid is one stop, not 1,400
  const [active, setActive] = useState<[number, number]>([0, 0]);
  const gridRef = useRef<HTMLDivElement>(null);
  const rows = titles.filter((t) => !t.absent);
  const focusCell = (r: number, c: number) => {
    const rr = Math.max(0, Math.min(rows.length - 1, r));
    const cc = Math.max(0, Math.min(years.length - 1, c));
    setActive([rr, cc]);
    gridRef.current?.querySelector<HTMLElement>(`[data-cell="${rr}:${cc}"]`)?.focus();
  };
  const onKey = (e: React.KeyboardEvent, r: number, c: number) => {
    const moves: Record<string, [number, number]> = {
      ArrowRight: [r, c + 1],
      ArrowLeft: [r, c - 1],
      ArrowDown: [r + 1, c],
      ArrowUp: [r - 1, c],
      Home: e.ctrlKey ? [0, 0] : [r, 0],
      End: e.ctrlKey ? [rows.length - 1, years.length - 1] : [r, years.length - 1],
      PageDown: [r + 10, c],
      PageUp: [r - 10, c],
    };
    if (moves[e.key]) {
      e.preventDefault();
      focusCell(...moves[e.key]);
    } else if (e.key === "Enter" || e.key === " ") {
      e.preventDefault();
      openCell(rows[r].title, years[c]);
    }
  };
  const showAt = (el: HTMLElement, cell: Cell | null, title: number, year: number) => {
    const box = el.getBoundingClientRect();
    setHover({ cell, title, year, x: box.right, y: box.bottom });
  };

  return (
    <div className="heatmap-wrap" onPointerLeave={() => setHover(null)}>
      <div
        className="heatmap"
        ref={gridRef}
        role="grid"
        aria-label="Share of each title's sections archived, by compilation year"
        aria-describedby="hm-keys"
        // the columns are set in styles.css (they differ on phones); the page gives only the number of years
        style={{ "--hm-years": years.length } as React.CSSProperties}
      >
        <div role="row" style={{ display: "contents" }}>
          <div className="hm-corner" role="columnheader">
            Title
          </div>
          {years.map((y) => (
            <div key={y} role="columnheader" style={{ display: "contents" }}>
              {/* the two digits shown are the name's first word, so a voice command can say what it sees */}
              <button
                className="hm-year"
                data-year={y}
                onClick={() => onYear(y)}
                aria-label={`${String(y).slice(2)}, the ${y} compilation by title`}
                title={`Show ${y} by title`}
              >
                {String(y).slice(2)}
              </button>
            </div>
          ))}
        </div>
        {titles.map(({ title, name, absent: gone }) => {
          const r = rows.findIndex((t) => t.title === title);
          return (
            <div className="hm-row" key={title} role="row" style={{ display: "contents" }}>
              <div className="hm-title" role="rowheader">
                <Link to={`/titles/${title}`} title={name || undefined}>
                  <span className="muted">
                    <span className="sr-only">Title </span>
                    {title}
                  </span>{" "}
                  {name}
                </Link>
              </div>
              {gone && (
                <div role="gridcell" aria-colspan={years.length} style={{ gridColumn: `span ${years.length}` }}>
                  <a className="hm-absent" href={`#title-${title}`}>
                    In no compilation held
                  </a>
                </div>
              )}
              {!gone &&
                years.map((y, c) => {
                  const cell = grid.get(`${y}:${title}`) ?? null;
                  const before = !cell && y < (firstYear.get(title) ?? Infinity);
                  const b = before ? "pre" : cell ? bin(share(cell)) : 0;
                  const on = active[0] === r && active[1] === c;
                  return (
                    <div
                      key={y}
                      role="gridcell"
                      data-cell={`${r}:${c}`}
                      tabIndex={on ? 0 : -1}
                      aria-label={cellWords(cell, share, title, name, y, before)}
                      className={`hm-cell ${b === "pre" ? "pre" : `b${b}`}${cell?.estimated ? " est" : ""}`}
                      onPointerMove={(e) => setHover({ cell, title, year: y, x: e.clientX, y: e.clientY })}
                      onFocus={(e) => {
                        setActive([r, c]);
                        showAt(e.currentTarget, cell, title, y);
                      }}
                      onBlur={() => setHover(null)}
                      onKeyDown={(e) => onKey(e, r, c)}
                      onClick={() => openCell(title, y)}
                    />
                  );
                })}
            </div>
          );
        })}
      </div>
      {hover && (
        // kept inside the window: near its right or bottom edge the note opens to the left or above
        <div
          className="tooltip"
          style={{
            left: Math.max(8, Math.min(hover.x + 14, window.innerWidth - 300)),
            top: hover.y + 14 > window.innerHeight - 120 ? hover.y - 110 : hover.y + 14,
          }}
        >
          <strong>
            {hover.cell
              ? hover.cell.denom
                ? hover.cell.archived > hover.cell.denom
                  ? "more archived than listed"
                  : pct(share(hover.cell))
                : `${num(hover.cell.archived)} sections`
              : hover.year < (firstYear.get(hover.title) ?? Infinity)
                ? "not yet among the titles held"
                : "none archived"}
          </strong>
          <div>
            Title {hover.title}
            {titleNameIn(runs, hover.title, hover.year) ? `, ${titleNameIn(runs, hover.title, hover.year)}` : ""};{" "}
            {hover.year} compilation
          </div>
          {hover.cell && (
            <div className="muted">
              {num(hover.cell.archived)} archived
              {hover.cell.listed != null && <> of {num(hover.cell.listed)} listed</>}
              {hover.cell.estimated && (
                <>; no listing this year, so the share is against {num(hover.cell.denom)} from the nearest year</>
              )}
            </div>
          )}
        </div>
      )}
      <div className="legend">
        <span>Share of the title's listed sections archived (listed: the sections azleg.gov's index names):</span>
        <span>
          <i className="sw b0" /> none
        </span>
        {BINS.map(([, label], i) => (
          <span key={label}>
            <i className={`sw b${i + 1}`} /> {label}
          </span>
        ))}
        <span>
          <i className="sw b3 est" /> dot: estimated (the year lists no sections for the title)
        </span>
        <span>
          <i className="sw pre" /> before the title is in any compilation held
        </span>
      </div>
    </div>
  );
}

function YearDetail({ comp, names, onClose }: { comp: Comp; names: Map<number, string>; onClose: () => void }) {
  // the year is picked far down the heat-map or the table; bring its table into view and focus it (keyed by year,
  // so this runs for each year picked)
  const head = useRef<HTMLHeadingElement>(null);
  useEffect(() => {
    const smooth = !matchMedia("(prefers-reduced-motion: reduce)").matches;
    head.current?.closest("section")?.scrollIntoView({ behavior: smooth ? "smooth" : "auto", block: "start" });
    head.current?.focus({ preventScroll: true });
  }, []);
  return (
    <section className="card year-detail">
      <div className="card-head">
        <h2 ref={head} tabIndex={-1}>
          {comp.year} compilation ({comp.session})
        </h2>
        <button className="link" onClick={onClose}>
          Close
        </button>
      </div>
      <table>
        <caption className="sr-only">The {comp.year} compilation by title</caption>
        <thead>
          <tr>
            <th className="r">Title</th>
            <th>Name</th>
            <th className="r">Archived</th>
            <th className="r">Listed</th>
            <th>Share</th>
          </tr>
        </thead>
        <tbody>
          {(comp.titles_detail ?? []).map((t) => (
            <tr key={t.title}>
              <td className="r">{t.title}</td>
              <td>
                <Link to={`/titles/${t.title}?year=${comp.year}`}>
                  {t.title_name ?? names.get(t.title) ?? `Title ${t.title}`}
                </Link>
              </td>
              <td className="r">{num(t.archived)}</td>
              <td className="r">{num(t.listed)}</td>
              <td>
                {t.listed ? <Bar share={(t.archived ?? 0) / t.listed} /> : <span className="muted">no listing</span>}
              </td>
            </tr>
          ))}
        </tbody>
      </table>
    </section>
  );
}

function Bar({ share }: { share: number }) {
  const s = Math.min(1, share);
  return (
    <span className="bar">
      <span className="track">
        <span className="fill" style={{ width: `${s * 100}%` }} />
      </span>
      <span className="bar-label">{pct(s)}</span>
    </span>
  );
}

export function Compilations() {
  const cov = useTool("coverage", { detail: true });
  // the open year is in the address, so Back and a shared link keep it
  const [params, setParams] = useSearchParams();
  const year = Number(params.get("year")) || null;
  const setYear = (y: number | null) => {
    const next = new URLSearchParams(params);
    if (y == null) next.delete("year");
    else next.set("year", String(y));
    setParams(next);
  };
  if (cov.isPending) return <Skeleton label="Reading the compilations…" shape="table" rows={12} heading />;
  if (cov.error) return <Failed what="the compilations" error={cov.error} retry={() => cov.refetch()} />;
  const comps: Comp[] = cov.data.result.compilations;
  const selected = comps.find((c) => c.year === year);
  const names = titleNames(comps);
  const absent: Absent[] = cov.data.result.titles_not_compiled ?? [];
  const shares = yearShares(comps);
  const shape = shapeWords(shares);
  const close = () => {
    const y = year;
    setYear(null);
    // back to the year's column heading in the heat-map
    requestAnimationFrame(() => document.querySelector<HTMLElement>(`.hm-year[data-year="${y}"]`)?.focus());
  };
  const contents: ContentsItem[] = [
    { href: "#by-title", label: "By title" },
    ...(absent.length ? [{ href: "#not-compiled", label: "Titles in no compilation", count: absent.length }] : []),
    { href: "#by-year", label: "By year", count: comps.length },
  ];
  const span = comps.length ? `${comps[0].year}–${comps[comps.length - 1].year}` : undefined;
  return (
    <div>
      <Entry
        title="Compilations"
        titleKey={span}
        subject="Each year's Arizona Revised Statutes, as archived from azleg.gov and the Wayback Machine. A year's text is evidence for that year only, not for the years between."
        finding={shape}
        vitals={compVitals(comps, shares, absent)}
        caveats={cov.data.caveats}
        contents={contents}
      />
      {selected && <YearDetail key={selected.year} comp={selected} names={names} onClose={close} />}
      <section className="card" id="by-title">
        <h2>By title</h2>
        <p className="muted small" id="hm-keys">
          <span className="on-pointer">
            Hover a cell for its numbers and click it for that title as compiled that year; click a year for that year's
            table. By keyboard, Tab into the grid, move with the arrow keys and press Enter to open a cell.
          </span>
          <span className="on-touch">
            Tap a cell for that title as compiled that year, or a year (or its row under By year, below) for that year's
            table. The years scroll sideways.
          </span>
        </p>
        <Heatmap comps={comps} absent={absent} onYear={setYear} />
      </section>
      {absent.length > 0 && (
        <section className="card" id="not-compiled">
          <h2>Titles in the session laws but in no compilation</h2>
          <p className="muted small">
            Acts change these titles' sections, but no compilation held (1997 on) includes them, and azleg.gov no longer
            lists them. What the indexed acts show:
          </p>
          <ul className="results">
            {absent.map((a) => (
              <li key={a.title} id={`title-${a.title}`}>
                <strong>Title {a.title}.</strong> {num(a.sections_in_acts)} of its sections appear in acts from{" "}
                {a.first_act_year} to {a.last_act_year}; {num(a.sections_repealed)} were repealed.
                {a.title_repealed_by?.length ? (
                  <>
                    {" "}
                    The title as a whole was repealed by{" "}
                    {a.title_repealed_by.map((label, i) => (
                      <span key={label}>
                        {i > 0 && ", "}
                        <ActLabelLink label={label} />
                      </span>
                    ))}
                    .
                  </>
                ) : a.renumbered_to.length > 0 ? (
                  <>
                    {" "}
                    Renumbered into{" "}
                    {a.renumbered_to.map((r, i) => (
                      <span key={r.title}>
                        {i > 0 && (i === a.renumbered_to.length - 1 ? " and " : ", ")}title {r.title} ({num(r.sections)}{" "}
                        sections, {r.year_from === r.year_to ? r.year_from : `${r.year_from}–${r.year_to}`})
                      </span>
                    ))}
                    .
                  </>
                ) : a.sections_repealed >= a.sections_in_acts ? (
                  <> Every section the acts touch was repealed.</>
                ) : (
                  <>
                    {" "}
                    No act indexed renumbers or repeals the title as a whole, so how it left the compilation isn't known
                    here.
                  </>
                )}
              </li>
            ))}
          </ul>
        </section>
      )}
      <section className="card" id="by-year">
        <h2>By year</h2>
        <p className="muted small">
          A year's share is against the sections azleg.gov's index lists for each title that year, or, for a title the
          year lists none of, the nearest year's count (marked estimated): a year that lists only some titles is not
          read as a whole compilation.
        </p>
        <table className="stack-table">
          <caption className="sr-only">Compilations by year</caption>
          <thead>
            <tr>
              <th>Year</th>
              <th>Session</th>
              <th>Source</th>
              <th className="r">Titles</th>
              <th className="r">Archived</th>
              <th className="r">Listed</th>
              <th>Share</th>
            </tr>
          </thead>
          <tbody>
            {comps.map((c) => {
              const y = shares.get(c.year);
              return (
                <tr key={c.year} className={c.year === year ? "selected" : ""}>
                  <th scope="row" className="stack-head">
                    <button className="link" onClick={() => setYear(c.year)}>
                      {c.year}
                    </button>
                  </th>
                  <td data-label="Session">{c.session}</td>
                  <td data-label="Source">{sourceWords(c.sources)}</td>
                  <td className="r" data-label="Titles">
                    {num(c.titles)}
                  </td>
                  <td className="r" data-label="Archived">
                    {num(c.archived)}
                  </td>
                  <td className="r" data-label="Listed">
                    {c.listed ? num(c.listed) : <span className="muted">no listing</span>}
                  </td>
                  <td className="stack-wide" data-label="Share">
                    {y?.denom ? (
                      <>
                        <Bar share={y.archived / y.denom} />
                        {y.estimated && <span className="muted small"> partly estimated</span>}
                      </>
                    ) : (
                      <span className="muted">not known</span>
                    )}
                  </td>
                </tr>
              );
            })}
          </tbody>
        </table>
      </section>
    </div>
  );
}
