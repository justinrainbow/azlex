// A session's bills, resolutions and memorials, one row each (get_bills): the way to every measure of a session,
// not only those that became law, were vetoed or have a roll call.
import { Link } from "react-router";
import { useTool } from "../api.ts";
import { EnvelopeView } from "./Envelope.tsx";
import { Failed } from "./Failed.tsx";
import { Skeleton } from "./Skeleton.tsx";
import { PAGE, Pager, Segmented } from "./Segmented.tsx";
import { billHref, billLabel } from "./Votes.tsx";
import { useParamGroup } from "../urlState.ts";
import { num, regularSessionYear } from "../format.ts";

export type BillRow = {
  session_slug: string;
  year: number;
  bill: string;
  chamber?: string | null;
  title?: string | null;
  prime_sponsor?: { name: string; member_id?: number | null; person_id?: string | null } | null;
  outcome?: "enacted" | "filed" | "vetoed" | null;
  act_id?: number | null;
  chapter?: string | null;
  line_item_veto?: boolean;
};

const OUTCOMES = ["", "enacted", "filed", "vetoed", "none"] as const;
type Outcome = (typeof OUTCOMES)[number];

/** Does a bill match the filter box: its number however typed ("HB 2001", "hb2001"), its title or its sponsor. */
export function billMatches(b: Pick<BillRow, "bill" | "title" | "prime_sponsor">, query: string): boolean {
  const q = query.trim().toLowerCase();
  if (!q) return true;
  const compact = q.replace(/[\s.]/g, "");
  if (compact && b.bill.toLowerCase().includes(compact)) return true;
  return `${b.title ?? ""} ${b.prime_sponsor?.name ?? ""}`.toLowerCase().includes(q);
}

/** What came of a bill, in words, with the act it became where there is one. */
function OutcomeCell({ b }: { b: BillRow }) {
  const act = b.chapter ? `/acts/${encodeURIComponent(b.session_slug)}/${encodeURIComponent(b.chapter)}` : null;
  if (b.outcome === "enacted")
    return (
      <>
        {act ? <Link to={act}>Became law, ch. {b.chapter}</Link> : "Became law"}
        {b.line_item_veto && <span className="flag">items vetoed</span>}
      </>
    );
  if (b.outcome === "filed")
    return act ? <Link to={act}>Filed with the Secretary of State</Link> : <>Filed with the Secretary of State</>;
  if (b.outcome === "vetoed") return <>Vetoed</>;
  return <span className="muted">none known</span>;
}

export function SessionBills({ slug }: { slug: string }) {
  const [f, update] = useParamGroup({ "bills-filter": "", "bills-outcome": "", "bills-from": "0" });
  const res = useTool("get_bills", { year_or_slug: slug, limit: 3000 });
  if (res.isPending) return <Skeleton label="Reading the session's bills…" shape="table" rows={8} />;
  if (res.error) return <Failed what="the session's bills" error={res.error} retry={() => res.refetch()} />;
  const r = res.data.result;
  const all: BillRow[] = r?.bills ?? [];
  const by = r?.by_outcome ?? {};
  const outcome = (OUTCOMES as readonly string[]).includes(f["bills-outcome"]) ? (f["bills-outcome"] as Outcome) : "";
  const q = f["bills-filter"];
  const rows = all.filter((b) => (!outcome || (b.outcome ?? "none") === outcome) && billMatches(b, q));
  const offset = Math.min(Math.max(0, Math.floor(Number(f["bills-from"])) || 0), Math.max(0, rows.length - 1));
  const page = rows.slice(offset, offset + PAGE);
  const pager = (
    <Pager
      offset={offset}
      shown={page.length}
      total={rows.length}
      noun="Measures"
      onOffset={(o) => update({ "bills-from": String(o) })}
    />
  );
  const year = regularSessionYear(slug);
  return (
    <EnvelopeView env={res.data}>
      <p className="muted small">
        {num(r?.total)} bills, resolutions and memorials are named in the sources held: {num(by.enacted ?? 0)} became
        law, {num(by.filed ?? 0)} resolutions or memorials were filed with the Secretary of State, {num(by.vetoed ?? 0)}{" "}
        were vetoed, and {num(by.none ?? 0)} have no outcome known.
      </p>
      <div className="filters">
        <input
          type="search"
          value={q}
          onChange={(e) => update({ "bills-filter": e.target.value, "bills-from": "0" })}
          placeholder="Filter by number, title or sponsor"
          aria-label="Filter the session's bills"
        />
        <Segmented
          legend="Outcome"
          name="bills-outcome"
          value={outcome}
          onChange={(v) => update({ "bills-outcome": v, "bills-from": "0" })}
          options={[
            ["", "All", r?.total],
            ["enacted", "Became law", by.enacted ?? 0],
            ["filed", "Filed", by.filed ?? 0],
            ["vetoed", "Vetoed", by.vetoed ?? 0],
            ["none", "None known", by.none ?? 0],
          ]}
        />
        {(q || outcome) && (
          <span className="muted small" role="status">
            {num(rows.length)} match
          </span>
        )}
      </div>
      {pager}
      <section className="card">
        {page.length ? (
          <table className="stack-table">
            <caption className="sr-only">
              The bills, resolutions and memorials of {year ?? "the session"}, each with its title, prime sponsor and
              what came of it
            </caption>
            <thead>
              <tr>
                <th>Measure</th>
                <th>Title</th>
                <th className="nowrap">Prime sponsor</th>
                <th>Outcome</th>
              </tr>
            </thead>
            <tbody>
              {page.map((b) => (
                <tr key={`${b.session_slug} ${b.bill}`}>
                  <td className="nowrap stack-head">
                    <Link to={billHref(b.session_slug, b.bill)}>{billLabel(b.bill)}</Link>
                  </td>
                  <td className="stack-wide" data-label="Title">
                    {b.title ?? <span className="muted">no title read</span>}
                  </td>
                  <td data-label="Prime sponsor">
                    {b.prime_sponsor?.person_id ? (
                      <Link to={`/people/${encodeURIComponent(b.prime_sponsor.person_id)}`}>
                        {b.prime_sponsor.name}
                      </Link>
                    ) : (
                      (b.prime_sponsor?.name ?? <span className="muted">not listed</span>)
                    )}
                  </td>
                  <td className="nowrap" data-label="Outcome">
                    <OutcomeCell b={b} />
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        ) : (
          <p className="muted">No measure of this session matches.</p>
        )}
      </section>
      {page.length > PAGE / 4 && pager}
    </EnvelopeView>
  );
}
