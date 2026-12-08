// What changed in a section's compiled text between two compilation years.
import { Link, useParams, useSearchParams } from "react-router";
import { Failed } from "../components/Failed.tsx";
import { useTool } from "../api.ts";
import { Coverage } from "../components/Envelope.tsx";
import { Entry, type Vital } from "../components/Entry.tsx";
import { comparesTwo } from "../components/Envelope.tsx";
import { Skeleton } from "../components/Skeleton.tsx";

export function SectionDiff() {
  const { section = "" } = useParams();
  const [params, setParams] = useSearchParams();
  const history = useTool("get_section_history", { section });
  const years: number[] = [
    ...new Set<number>((history.data?.result?.snapshots ?? []).map((s: any) => s.compilation_year)),
  ];
  const a = params.get("a") ?? String(years[0] ?? "");
  const b = params.get("b") ?? String(years[years.length - 1] ?? "");
  const set = (k: "a" | "b", v: string) => {
    const n = new URLSearchParams(params);
    n.set(k, v);
    setParams(n);
  };

  const res = useTool("diff_section", { section, year_a: a, year_b: b }, { enabled: !!(a && b) });
  const r = res.data?.result;
  const cut = (res.data?.caveats ?? []).some((c) => c.code === "truncated");
  const twoSections = (res.data?.caveats ?? []).some(comparesTwo);
  const snaps: any[] = history.data?.result?.snapshots ?? [];
  // the heading as the later year's compilation prints it, else the newest held
  const heading =
    snaps.find((x) => String(x.compilation_year) === b)?.heading ?? snaps[snaps.length - 1]?.heading ?? null;
  return (
    <div>
      <Entry
        run={
          <p className="crumbs muted small">
            <Link to={`/ars/${encodeURIComponent(section)}`}>§ {section}</Link> › Compare versions
          </p>
        }
        title={`§ ${section}: what changed`}
        titleKey={a && b ? `${a}–${b}` : undefined}
        subject={heading}
        // the counts change with the From and To controls, so a screen reader hears the new comparison
        finding={
          r ? (
            <span role="status">
              {r.identical ? `The ${a} and ${b} texts are identical.` : diffWords(r.diff, a, b, cut, twoSections)}
            </span>
          ) : null
        }
        vitals={r ? diffVitals(r, years) : undefined}
        caveats={res.data?.caveats}
      />
      <div className="asof card">
        <label>
          From{" "}
          <select value={a} onChange={(e) => set("a", e.target.value)}>
            {years.map((y) => (
              <option key={y}>{y}</option>
            ))}
          </select>
        </label>
        <label>
          to{" "}
          <select value={b} onChange={(e) => set("b", e.target.value)}>
            {years.map((y) => (
              <option key={y}>{y}</option>
            ))}
          </select>
        </label>
        <span className="muted small">
          Only years with a compilation that holds the section can be compared. Changes between them may span several
          acts; see the section's history.
        </span>
      </div>
      {a && b && res.isPending && <Skeleton label="Comparing…" shape="text" />}
      {res.error && <Failed what="the comparison" error={res.error} retry={() => res.refetch()} />}
      {r && !r.identical && (
        <section className="card">
          <UnifiedDiff text={r.diff} />
        </section>
      )}
      {res.data && <Coverage coverage={res.data.coverage} />}
    </div>
  );
}

/** The opening's figures: paragraphs removed and added, the unchanged ones shown around them, and the compilations
 * that hold the section (the years that can be compared). */
export function diffVitals(r: { identical?: boolean; diff?: string | null }, years: number[]): Vital[] {
  const c = r.identical || !r.diff ? { removed: 0, added: 0, kept: 0 } : diffCounts(r.diff);
  const sorted = years.toSorted((x, y) => x - y);
  return [
    { label: "Removed", value: String(c.removed), note: c.removed === 1 ? "paragraph" : "paragraphs" },
    { label: "Added", value: String(c.added), note: c.added === 1 ? "paragraph" : "paragraphs" },
    { label: "Unchanged shown", value: String(c.kept), note: "around the changes" },
    {
      label: "Compilations",
      value: String(years.length),
      note: sorted.length ? `hold it, ${sorted[0]}–${sorted[sorted.length - 1]}` : undefined,
    },
  ];
}

/** What a unified diff changed, by paragraph: removed, added, and the unchanged ones shown around them. */
export function diffCounts(text: string) {
  let removed = 0;
  let added = 0;
  let kept = 0;
  for (const l of text.split("\n")) {
    if (l.startsWith("---") || l.startsWith("+++") || l.startsWith("@@")) continue;
    if (l.startsWith("-")) removed++;
    else if (l.startsWith("+")) added++;
    else if (l.trim()) kept++;
  }
  return { removed, added, kept };
}

/** "Between the 2015 and 2024 texts, 24 paragraphs were removed and 31 added; 10 unchanged ones are shown around
 * them." A paragraph reworded counts once on each side. */
const para = (n: number) => `${n} ${n === 1 ? "paragraph" : "paragraphs"}`;

export function diffWords(text: string, a: string, b: string, cut = false, twoSections = false) {
  const { removed, added, kept } = diffCounts(text);
  const changed =
    removed && added
      ? `${para(removed)} ${removed === 1 ? "was" : "were"} removed and ${added} added`
      : removed
        ? `${para(removed)} ${removed === 1 ? "was" : "were"} removed`
        : `${para(added)} ${added === 1 ? "was" : "were"} added`;
  const context = kept ? `; ${kept} unchanged ${kept === 1 ? "one is" : "ones are"} shown around them` : "";
  // a comparison cut at the tool's length counts only what was shown
  const shown = cut ? " These are the counts of the part shown; the comparison is cut, and more changed after it." : "";
  // a renumbering between the years: the number may hold another section by the later one, so the counts are of
  // two texts under one number, not one section's change
  const lead = twoSections
    ? `The texts under this number in ${a} and ${b} may be two different sections: between them, ${changed}`
    : `Between the ${a} and ${b} texts, ${changed}`;
  return `${lead}${context}. A paragraph reworded counts once on each side.${shown}`;
}

function UnifiedDiff({ text }: { text: string }) {
  const lines = text.split("\n").filter((l) => !l.startsWith("---") && !l.startsWith("+++"));
  return (
    <div className="diff" role="table" aria-label="Changes">
      {lines.map((l, i) => {
        const kind = l.startsWith("@@") ? "hunk" : l.startsWith("+") ? "add" : l.startsWith("-") ? "del" : "ctx";
        // the section's heading line is markdown ("# 13-4517. Incompetent defendants"): the mark is not the law's
        const body = kind === "hunk" ? "⋯" : l.slice(1).replace(/^#{1,6} /, "");
        return (
          <div key={i} className={`dl ${kind}`} role="row">
            <span className="sign" aria-hidden>
              {kind === "add" ? "+" : kind === "del" ? "−" : ""}
            </span>
            {(kind === "add" || kind === "del") && (
              <span className="sr-only">{kind === "add" ? "Added: " : "Removed: "}</span>
            )}
            <span role="cell">{kind === "add" ? <ins>{body}</ins> : kind === "del" ? <del>{body}</del> : body}</span>
          </div>
        );
      })}
    </div>
  );
}
