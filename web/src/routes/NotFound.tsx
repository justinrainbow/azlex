// An address no page answers: say so, and offer the statute it probably meant (an old /sections/28-2153 link, a
// pasted "ARS 28-2153") along with the ways in.
import { Link, useLocation } from "react-router";
import { Entry } from "../components/Entry.tsx";

/** A statute number in a path, "28-2153" or "36-2903.01", if the path holds one. */
export function sectionIn(path: string): string | null {
  const m = /(?:^|[/\s_])(\d{1,2}[A-Z]?-\d{1,4}(?:\.\d{1,2})?)(?:$|[/?#\s])/i.exec(decodeURIComponent(path));
  return m ? m[1].toUpperCase() : null;
}

/** What a path that names a year probably wanted: "/sessions/2024" the session laws of 2024 (an act page takes a
 * year), "/ballot-measures/2010" or "/elections/2010" that year's elections and measures. */
export function yearGuesses(path: string): { to: string; label: string }[] {
  const m = /^\/(sessions|acts|bills|ballot-measures|elections)\/((?:18|19|20)\d\d)\/?$/.exec(path);
  if (!m) return [];
  const year = m[2];
  if (m[1] === "ballot-measures" || m[1] === "elections")
    return [
      { to: `/elections?year=${year}`, label: `The ${year} elections` },
      { to: "/ballot-measures", label: "Ballot measures, every election" },
    ];
  return [
    { to: `/acts/${year}`, label: `The session laws of ${year}` },
    { to: `/search?from=${year}&to=${year}`, label: `Search ${year}'s laws and bills` },
  ];
}

export function NotFound() {
  const { pathname } = useLocation();
  const section = sectionIn(pathname);
  const guesses = yearGuesses(pathname);
  return (
    <div>
      <Entry
        title="No page at this address"
        subject={
          <>
            Nothing here answers <code>{pathname}</code>.
          </>
        }
        // the page it probably meant, as the opening's answer
        finding={
          section || guesses.length ? (
            <>
              Did you mean {section && <Link to={`/ars/${section}`}>§ {section}</Link>}
              {guesses.map((g, i) => (
                <span key={g.to}>
                  {(i > 0 || section) && " or "}
                  <Link to={g.to}>{g.label}</Link>
                </span>
              ))}
              ?
            </>
          ) : null
        }
      />
      <ul className="results compact">
        <li>
          <Link to="/search">Search the statutes and session laws</Link>
        </li>
        <li>
          <Link to="/sessions">Every session, with its acts and votes</Link>
        </li>
        <li>
          <Link to="/people">Legislators and officials by name</Link>
        </li>
        <li>
          <Link to="/">The index's home page</Link>
        </li>
      </ul>
    </div>
  );
}
