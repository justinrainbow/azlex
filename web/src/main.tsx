import { QueryClient, QueryClientProvider, useIsFetching } from "@tanstack/react-query";
import { PageError } from "./components/PageError.tsx";
import { StrictMode, useEffect, useRef, useState } from "react";
import { createRoot } from "react-dom/client";
import { BrowserRouter, NavLink, Route, Routes, useLocation, useNavigate } from "react-router";
import { ApiError, useBuild, useInvalidateOnRebuild } from "./api.ts";
import { NotFound } from "./routes/NotFound.tsx";
import { syncTitle } from "./title.ts";
import { ActRoute } from "./routes/Act.tsx";
import { Compilations } from "./routes/Compilations.tsx";
import { Dashboard } from "./routes/Dashboard.tsx";
import { Repeals } from "./routes/Repeals.tsx";
import { VoterProtected } from "./routes/VoterProtected.tsx";
import { OpinionPage, Opinions } from "./routes/Opinions.tsx";
import { Front } from "./routes/Front.tsx";
import { lookupPath } from "./lookup.ts";
import { BallotMeasures, Message, Proposition, Veto } from "./routes/Documents.tsx";
import { Bill } from "./routes/Bill.tsx";
import { Appropriations } from "./routes/Appropriations.tsx";
import { AgencyMoney } from "./routes/AgencyMoney.tsx";
import { GovernorBudget } from "./routes/GovernorBudget.tsx";
import { DistrictPage, Districts } from "./routes/Districts.tsx";
import { Elections } from "./routes/Elections.tsx";
import { People } from "./routes/People.tsx";
import { Person } from "./routes/Person.tsx";
import { PipelinePage } from "./routes/Pipeline.tsx";
import { Search } from "./routes/Search.tsx";
import { Section } from "./routes/Section.tsx";
import { Title } from "./routes/Title.tsx";
import { SectionDiff } from "./routes/SectionDiff.tsx";
import { Session } from "./routes/Session.tsx";
import { Sessions } from "./routes/Sessions.tsx";
import { Sources } from "./routes/Sources.tsx";
import { ago } from "./format.ts";
// served from node_modules, never a font CDN: the app makes no outbound requests (ADR 0012)
import "@fontsource-variable/public-sans";
import "@fontsource/libre-caslon-text/400.css";
import "@fontsource/libre-caslon-text/400-italic.css";
import "@fontsource/libre-caslon-text/700.css";
// the almanac's faces, for the pages set in it (data-world="almanac")
import "@fontsource-variable/source-serif-4";
import "@fontsource-variable/source-serif-4/wght-italic.css";
import "@fontsource-variable/libre-franklin";
import "./styles.css";

// the opt-in "desert" theme is gone (2026-11-18): a browser that remembered it forgets it
try {
  localStorage.removeItem("theme");
} catch {
  // no storage (private window): nothing remembered
}

// light or dark: the header toggle's choice if there is one, else the system's (and following it as it changes)
const systemDark = matchMedia("(prefers-color-scheme: dark)");
const storedScheme = () => {
  try {
    return localStorage.getItem("scheme");
  } catch {
    return null;
  }
};
// the browser's own bar above the page (theme-color) takes the header's colour, so the two read as one band
const browserBar = () => {
  const sheet = getComputedStyle(document.documentElement).getPropertyValue("--sheet").trim();
  if (!sheet) return;
  // every tag, not one: a browser takes the first that matches, and the toggle can differ from the system's mode
  for (const meta of document.querySelectorAll<HTMLMetaElement>('meta[name="theme-color"]')) meta.content = sheet;
};
const applyScheme = (s: string) => {
  document.documentElement.dataset.scheme = s;
  browserBar();
};
applyScheme(storedScheme() ?? (systemDark.matches ? "dark" : "light"));
systemDark.addEventListener("change", (e) => storedScheme() || applyScheme(e.matches ? "dark" : "light"));

// the pages, in the order the nav and the drawer list them: the law first, then the index's own state
const LAW_PAGES = [
  ["/search", "Search"],
  ["/sessions", "Sessions"],
  ["/people", "People"],
  ["/districts", "Districts"],
  ["/elections", "Elections"],
  ["/ballot-measures", "Ballot measures"],
  ["/appropriations", "Appropriations"],
  ["/opinions", "Opinions"],
  ["/repeals", "Repeals"],
  ["/voter-protected", "Voter-protected"],
] as const;
/** The law's pages from this one on leave the bar for the drawer where it is too narrow for all ten (styles.css). */
const LAW_LATE = 7;
const INDEX_PAGES = [
  ["/status", "Index status"],
  ["/compilations", "Compilations"],
  ["/pipeline", "Pipeline"],
  ["/sources", "Sources"],
] as const;

/** On a phone the page links are behind a menu button, in a drawer from the left (styles.css .drawer). A modal
 * <dialog> keeps focus inside it and the page behind it inert, closes on Escape and gives focus back to the
 * button; a link, the close button or a tap outside the drawer closes it too. */
function MenuDrawer() {
  const dialog = useRef<HTMLDialogElement>(null);
  const [open, setOpen] = useState(false);
  const { pathname } = useLocation();
  // a new page closes the drawer (Back, say, while it is open)
  // oxlint-disable-next-line react/exhaustive-effect-dependencies -- pathname is the trigger, not a value read
  useEffect(() => dialog.current?.close(), [pathname]);
  return (
    <>
      <button
        type="button"
        className="menu-btn"
        aria-label="Pages"
        aria-haspopup="dialog"
        aria-expanded={open}
        aria-controls="page-drawer"
        onClick={() => dialog.current?.showModal()}
      >
        <svg viewBox="0 0 24 24" width="20" height="20" aria-hidden>
          <path d="M4 7h16M4 12h16M4 17h16" stroke="currentColor" strokeWidth="1.8" strokeLinecap="round" />
        </svg>
      </button>
      <dialog
        id="page-drawer"
        ref={dialog}
        className="drawer"
        aria-label="Pages"
        onToggle={(e) => setOpen((e.currentTarget as HTMLDialogElement).open)}
        onClose={() => setOpen(false)}
        onClick={(e) => {
          // a tap on the backdrop lands on the dialog itself; a link inside closes it as it navigates
          if (e.target === e.currentTarget || (e.target as Element).closest("a")) dialog.current?.close();
        }}
      >
        <div className="drawer-head">
          <span className="drawer-brand">azlex</span>
          <button type="button" className="drawer-close" aria-label="Close" onClick={() => dialog.current?.close()}>
            <svg viewBox="0 0 24 24" width="20" height="20" aria-hidden>
              <path d="M6 6l12 12M18 6 6 18" stroke="currentColor" strokeWidth="1.8" strokeLinecap="round" />
            </svg>
          </button>
        </div>
        <nav aria-label="Pages">
          <h2 className="drawer-group">The law</h2>
          <ul>
            {LAW_PAGES.map(([to, label]) => (
              <li key={to}>
                <NavLink to={to}>{label}</NavLink>
              </li>
            ))}
          </ul>
          <h2 className="drawer-group">This index</h2>
          <ul>
            {INDEX_PAGES.map(([to, label]) => (
              <li key={to}>
                <NavLink to={to}>{label}</NavLink>
              </li>
            ))}
          </ul>
        </nav>
      </dialog>
    </>
  );
}

/* The pill says when the index was built, never when its file last changed: a download or a copy (azlex-mcp
 * fetch-data) gives the file the time it arrived, so the file's time would call every fetched index "updated". A
 * refresh in place is shown on Index status, from the build's own metadata. */
const buildTitle = (
  b:
    | {
        built_at: string | null;
        sha256: string | null;
      }
    | undefined,
) =>
  b?.built_at ? `Built ${new Date(b.built_at).toLocaleString()}${b.sha256 ? ` (${b.sha256.slice(0, 12)})` : ""}` : "";

/** How many tool calls are in flight, on <html data-fetching>: the tests wait for "0" before they look at a page,
 * whatever its loading words say. */
function FetchingMarker() {
  const n = useIsFetching();
  useEffect(() => {
    document.documentElement.dataset.fetching = String(n);
  }, [n]);
  return null;
}

function SchemeToggle() {
  const [scheme, setScheme] = useState(document.documentElement.dataset.scheme);
  // the system switching light and dark (with no choice remembered) changes the page; the button follows it
  useEffect(() => {
    const follow = () => setScheme(document.documentElement.dataset.scheme);
    systemDark.addEventListener("change", follow);
    return () => systemDark.removeEventListener("change", follow);
  }, []);
  const next = scheme === "dark" ? "light" : "dark";
  return (
    <button
      className="scheme-toggle"
      aria-label={`Switch to ${next} mode`}
      title={`Switch to ${next} mode`}
      onClick={() => {
        applyScheme(next);
        setScheme(next);
        try {
          localStorage.setItem("scheme", next);
        } catch {
          // not remembered; the page still switches
        }
      }}
    >
      {scheme === "dark" ? (
        // sun
        <svg viewBox="0 0 24 24" width="18" height="18" aria-hidden>
          <circle cx="12" cy="12" r="4.5" fill="none" stroke="currentColor" strokeWidth="1.6" />
          <path
            d="M12 2.5v2.5M12 19v2.5M2.5 12H5M19 12h2.5M5.3 5.3l1.8 1.8M16.9 16.9l1.8 1.8M5.3 18.7l1.8-1.8M16.9 7.1l1.8-1.8"
            stroke="currentColor"
            strokeWidth="1.6"
            strokeLinecap="round"
          />
        </svg>
      ) : (
        // moon
        <svg viewBox="0 0 24 24" width="18" height="18" aria-hidden>
          <path
            d="M20 14.5A8 8 0 0 1 9.5 4a8 8 0 1 0 10.5 10.5z"
            fill="none"
            stroke="currentColor"
            strokeWidth="1.6"
            strokeLinejoin="round"
          />
        </svg>
      )}
    </button>
  );
}

// one retry for a passing failure; none for a question refused (4xx) or a call that ran too long (504), which would
// only take the same time again
const retry = (count: number, error: unknown) =>
  count < 1 && !(error instanceof ApiError && (error.status === 504 || (error.status >= 400 && error.status < 500)));
const queryClient = new QueryClient({
  defaultOptions: { queries: { retry, refetchOnWindowFocus: false } },
});

/** Whether a key press belongs to the field the reader is typing in, so a shortcut leaves it alone. */
const inField = (t: EventTarget | null) =>
  t instanceof HTMLElement && (t.isContentEditable || /^(INPUT|TEXTAREA|SELECT)$/.test(t.tagName));

function QuickFind() {
  const [q, setQ] = useState("");
  const go = useNavigate();
  const box = useRef<HTMLInputElement>(null);
  // the front page's own box is the one field there, so the header's stands aside
  const front = useLocation().pathname === "/";
  // "/" anywhere outside a field puts the keyboard in the search box, as reference sites do; the input says so
  useEffect(() => {
    const onKey = (e: KeyboardEvent) => {
      if (e.key !== "/" || e.metaKey || e.ctrlKey || e.altKey || inField(e.target)) return;
      // the front page's box where the header's stands aside
      const field = box.current ?? (document.getElementById("lookup") as HTMLInputElement | null);
      if (!field) return;
      e.preventDefault();
      field.focus();
      field.select();
    };
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, []);
  // a spacer keeps the build's line and the theme button where they sit on every other page
  if (front) return <span className="quickfind-gap" />;
  return (
    <form
      className="quickfind"
      role="search"
      // named, so a page's own search landmark (the ballot measures' filter) is told apart from it
      aria-label="Whole index"
      onSubmit={(e) => {
        e.preventDefault();
        const to = lookupPath(q);
        if (!to) return;
        go(to);
        setQ("");
      }}
    >
      <input
        ref={box}
        type="search"
        value={q}
        onChange={(e) => setQ(e.target.value)}
        placeholder="Look up a section (28-2153) or search laws and bills"
        aria-label="Find a section or search"
        aria-keyshortcuts="/"
      />
    </form>
  );
}

/** Put focus on a page's heading, so a screen reader says where a link went and Tab starts from the page.
 * The heading can arrive after the page's tool call, so wait for it a few seconds, and leave focus alone if
 * it has moved into the page meanwhile (a field that focuses itself, or the reader's own click). */
function focusPage(main: HTMLElement | null, wait = 4000) {
  if (!main) return () => {};
  const inPage = () => main.contains(document.activeElement) && document.activeElement !== main;
  const go = () => {
    const h1 = main.querySelector("h1");
    if (!h1) return false;
    if (!inPage()) {
      h1.tabIndex = -1;
      h1.focus({ preventScroll: true });
    }
    return true;
  };
  if (inPage() || go()) return () => {};
  const watch = new MutationObserver(() => go() && stop());
  const timer = setTimeout(() => {
    stop();
    if (!inPage()) main.focus({ preventScroll: true });
  }, wait);
  const stop = () => {
    watch.disconnect();
    clearTimeout(timer);
  };
  watch.observe(main, { childList: true, subtree: true });
  return stop;
}

// the first page keeps the browser's own focus; each later one moves it to its heading
let arrived = false;

/** Mounted inside <main>, which is keyed by path, so it runs once for each page reached. */
function FocusOnArrival({ main }: { main: React.RefObject<HTMLElement | null> }) {
  useEffect(() => {
    if (!arrived) {
      arrived = true;
      return;
    }
    return focusPage(main.current);
  }, [main]);
  return null;
}

/** The tab is named after the page's h1 (src/title.ts). */
function TitleFromHeading({ main }: { main: React.RefObject<HTMLElement | null> }) {
  useEffect(() => (main.current ? syncTitle(main.current) : undefined), [main]);
  return null;
}

function Shell() {
  useInvalidateOnRebuild();
  // a new page (not a new query on the same one) fades in; styles.css .page
  const { pathname } = useLocation();
  const { data: build } = useBuild();
  const main = useRef<HTMLElement>(null);
  return (
    <>
      <a
        className="skip-link"
        href="#main"
        onClick={(e) => {
          e.preventDefault();
          focusPage(main.current, 0);
        }}
      >
        Skip to the page
      </a>
      <header className="top">
        <div className="top-row">
          <MenuDrawer />
          {/* the two lines read as one name with a pause ("azlex, Arizona statutes and session laws"), not run together */}
          <NavLink to="/" className="brand">
            <b>azlex</b>
            <span className="sr-only">, </span>
            <span>Arizona statutes and session laws</span>
          </NavLink>
          <QuickFind />
          <span className="build-pill" title={buildTitle(build)}>
            {build?.built_at ? <>Index built {ago(build.built_at)}</> : "No index"}
          </span>
          <SchemeToggle />
          <FetchingMarker />
        </div>
        <nav aria-label="Pages" className="page-nav">
          {/* the law's pages only; the index's own pages are in the drawer at every width */}
          {LAW_PAGES.map(([to, label], i) => (
            <NavLink
              key={to}
              to={to}
              className={i === LAW_PAGES.length - 1 ? "law-last" : i >= LAW_LATE ? "law-late" : undefined}
            >
              {label}
            </NavLink>
          ))}
        </nav>
      </header>
      <main key={pathname} id="main" ref={main} tabIndex={-1} className="page almanac" data-world="almanac">
        <FocusOnArrival main={main} />
        <TitleFromHeading main={main} />
        <PageError>
          <Routes>
            <Route path="/" element={<Front />} />
            <Route path="/status" element={<Dashboard />} />
            <Route path="/compilations" element={<Compilations />} />
            <Route path="/sessions" element={<Sessions />} />
            <Route path="/sources" element={<Sources />} />
            <Route path="/search" element={<Search />} />
            <Route path="/ars/:section" element={<Section />} />
            <Route path="/titles/:title" element={<Title />} />
            <Route path="/ars/:section/diff" element={<SectionDiff />} />
            <Route path="/sessions/:slug" element={<Session />} />
            <Route path="/acts/:session" element={<ActRoute />} />
            <Route path="/acts/:session/:chapter" element={<ActRoute />} />
            <Route path="/vetoes/:session/:bill" element={<Veto />} />
            <Route path="/bills/:session/:bill" element={<Bill />} />
            <Route path="/messages/:session" element={<Message />} />
            <Route path="/people" element={<People />} />
            <Route path="/people/:id" element={<Person />} />
            <Route path="/districts" element={<Districts />} />
            <Route path="/districts/:kind/:n" element={<DistrictPage />} />
            <Route path="/elections" element={<Elections />} />
            <Route path="/ballot-measures" element={<BallotMeasures />} />
            <Route path="/appropriations" element={<Appropriations />} />
            <Route path="/appropriations/agency/:key" element={<AgencyMoney />} />
            <Route path="/appropriations/governor" element={<GovernorBudget />} />
            <Route path="/ballot-measures/:year/:number" element={<Proposition />} />
            <Route path="/repeals" element={<Repeals />} />
            <Route path="/voter-protected" element={<VoterProtected />} />
            <Route path="/opinions" element={<Opinions />} />
            <Route path="/opinions/:number" element={<OpinionPage />} />
            <Route path="/pipeline" element={<PipelinePage />} />
            <Route path="*" element={<NotFound />} />
          </Routes>
        </PageError>
      </main>
    </>
  );
}

createRoot(document.getElementById("root")!).render(
  <StrictMode>
    <QueryClientProvider client={queryClient}>
      <BrowserRouter>
        <Shell />
      </BrowserRouter>
    </QueryClientProvider>
  </StrictMode>,
);
