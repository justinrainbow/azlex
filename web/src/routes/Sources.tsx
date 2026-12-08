// Where the data comes from and how to cite it, from the build's MANIFEST.json.
import { WebLink } from "../components/WebLink.tsx";
import { useBuild } from "../api.ts";
import { Failed } from "../components/Failed.tsx";
import { licenseWords, num } from "../format.ts";
import { Skeleton } from "../components/Skeleton.tsx";
import { Entry, type ContentsItem, type Vital } from "../components/Entry.tsx";

type Source = {
  name: string;
  publisher?: string;
  url?: string;
  provides?: string;
  cite_as?: string;
  note?: string;
  rights?: string;
};
type Reader = { reader: string; model: string; revision: string | null; images: number };

/** A source's anchor on the page: its name in lower case, words joined by hyphens. */
export const sourceId = (name: string) =>
  `source-${name
    .toLowerCase()
    .replace(/[^a-z0-9]+/g, "-")
    .replace(/^-|-$/g, "")}`;

/** The opening's finding: how many sources the build was made from, and how hard pages were read again. */
export function sourcesFinding(sources: Pick<Source, "name">[], readers: Pick<Reader, "images">[]) {
  if (!sources.length) return null;
  const n = sources.length;
  const first = `This build was made from ${n === 1 ? "one source" : `${num(n)} sources`}`;
  if (!readers.length) return `${first}.`;
  // the readers' image counts overlap (two read the same page), so the sentence gives the readers, not a sum
  return `${first}; scanned pages the OCR could not read cleanly were read again by ${num(readers.length)} readers, a reading used only where two of them agree.`;
}

/** The opening's figures: the sources, the second readers, the page images they read, and the ballot measures whose
 * votes come from them. */
export function sourcesVitals(sources: Source[], readers: Reader[], measures: number | null | undefined): Vital[] {
  const models = new Set(readers.map((r) => r.model));
  return [
    { label: "Sources", value: num(sources.length), note: "listed in the build's manifest" },
    {
      label: "Second readers",
      value: readers.length ? num(readers.length) : null,
      note: `${num(models.size)} ${models.size === 1 ? "model" : "models"}`,
    },
    {
      label: "Images re-read",
      value: readers.length ? num(readers.reduce((t, r) => t + r.images, 0)) : null,
      note: "counted once for each reader",
    },
    {
      label: "Ballot measures",
      value: measures != null ? num(measures) : null,
      note: "whose votes come from second readings",
    },
  ];
}

/** The data licence in words, linked to its text where it has one. */
export function Licence({ code }: { code: string | null | undefined }) {
  const { words, href } = licenseWords(code);
  return href ? (
    <WebLink href={href}>
      {words}
      <span className="sr-only"> (opens in a new tab)</span>
    </WebLink>
  ) : (
    <>{words}</>
  );
}

export function Sources() {
  const { data: b, error, refetch } = useBuild();
  if (error) return <Failed what="the build" error={error} retry={refetch} />;
  if (!b) return <Skeleton label="Reading the build…" rows={6} heading />;
  const m = b.manifest ?? {};
  const sources: Source[] = m.sources ?? [];
  const readers: Reader[] = m.second_readings?.pages ?? [];
  const contents: ContentsItem[] = [
    ...sources.map((x) => ({ href: `#${sourceId(x.name)}`, label: x.name })),
    ...(readers.length ? [{ href: "#second-readings", label: "Second readings", count: readers.length }] : []),
  ];
  return (
    <div>
      <Entry
        title="Sources"
        subject={
          <>
            What this build was made from, and how to cite each source. The data is released under{" "}
            <Licence code={b.license} />.
          </>
        }
        finding={sourcesFinding(sources, readers)}
        vitals={sourcesVitals(sources, readers, m.second_readings?.ballot_measures_with_votes_from_them)}
        contents={contents}
      />
      {!sources.length && <section className="card muted">The manifest lists no sources.</section>}
      {sources.map((s) => (
        <section className="card source" key={s.name} id={sourceId(s.name)}>
          <h2>{s.url ? <WebLink href={s.url}>{s.name}</WebLink> : s.name}</h2>
          {s.publisher && <p className="muted">{s.publisher}</p>}
          {s.provides && <p>{s.provides}</p>}
          {s.note && <p className="note-text">{s.note}</p>}
          {s.cite_as && (
            <>
              <h3>Cite as</h3>
              <p className="cite">
                <code>{s.cite_as}</code>
              </p>
            </>
          )}
          {s.rights && (
            <>
              <h3>Rights</h3>
              <p className="small">{s.rights}</p>
            </>
          )}
        </section>
      ))}
      {readers.length > 0 && (
        <section className="card" id="second-readings">
          <h2>Second readings of hard pages</h2>
          <p className="muted small">
            Scanned pages the OCR could not read cleanly were read again by these models; a reading is used only where
            two readers agree.
            {m.second_readings?.ballot_measures_with_votes_from_them != null &&
              ` ${num(m.second_readings.ballot_measures_with_votes_from_them)} ballot measures' votes come from them.`}
          </p>
          {/* the table scrolls on a phone, so it is a region a keyboard can reach and scroll */}
          <div className="table-wrap" role="region" aria-label="Second readings by model" tabIndex={0}>
            <table>
              <caption className="sr-only">Second readings by model</caption>
              <thead>
                <tr>
                  <th>Reader</th>
                  <th>Model</th>
                  <th>Revision</th>
                  <th className="r">Page images</th>
                </tr>
              </thead>
              <tbody>
                {readers.map((r) => (
                  <tr key={r.reader}>
                    <td>{r.reader}</td>
                    <td>{r.model}</td>
                    <td>
                      <code className="small">{r.revision ? r.revision.slice(0, 12) : "—"}</code>
                    </td>
                    <td className="r">{num(r.images)}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </section>
      )}
    </div>
  );
}
