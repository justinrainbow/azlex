// The pipeline as azlex-status reads it: crawls, the OCR cache, builds and probes. Read-only: nothing here
// starts or stops anything; the commands to do so are the operator's (docs/pipeline.md).
import { useQuery } from "@tanstack/react-query";
import { useEffect, useMemo, useState } from "react";
import { ago, bytes, num, when, whenDay } from "../format.ts";
import { Skeleton } from "../components/Skeleton.tsx";
import { Entry, type ContentsItem, type Vital } from "../components/Entry.tsx";

type Answer =
  | {
      available: true;
      status: any;
      fetched_at: string;
      age_seconds: number;
      refreshing: boolean;
      failure?: string | null;
      failed_at?: string | null;
    }
  | { available: false; reason: string };

const CRAWL_NAMES: Record<string, string> = {
  ars_live: "Full crawl of azleg.gov",
  ars_refresh: "Targeted refresh of azleg.gov",
  ars_wayback: "Wayback Machine crawl",
};

// status colours (good / warning / serious / critical) always travel with an icon and a word
const STATE: Record<string, [string, string, string]> = {
  running: ["good", "●", "running"],
  finished: ["good", "✓", "finished"],
  stalled: ["critical", "■", "stalled"],
  interrupted: ["warning", "▲", "interrupted"],
  stopped: ["warning", "▲", "stopped"],
};

function Badge({ state }: { state: string }) {
  const [tone, icon, label] = STATE[state] ?? ["warning", "▲", state];
  return (
    <span className={`badge ${tone}`}>
      <span aria-hidden>{icon}</span> {label}
    </span>
  );
}

/** The clock, ticking every 15 s, so "3 min ago" stays true between refreshes. */
function useNow() {
  const [now, setNow] = useState(() => Date.now());
  useEffect(() => {
    const t = setInterval(() => setNow(Date.now()), 15_000);
    return () => clearInterval(t);
  }, []);
  return now;
}

/** A time as a date and how long ago: "Nov 7, 2026, 8:36 PM (4 min ago)". */
function At({ iso, now }: { iso: string | null | undefined; now: number }) {
  if (!iso) return <span className="muted">not known</span>;
  return (
    <>
      {when(iso)} <span className="muted">({ago(iso, now)})</span>
    </>
  );
}

/** ps's elapsed time ("01-12:40:21") in words: "1 day 12 h". */
export function elapsedWords(e: string) {
  const m = /^(?:(\d+)-)?(?:(\d+):)?(\d+):(\d+)$/.exec(e.trim());
  if (!m) return e;
  const [d, h, min] = [Number(m[1] ?? 0), Number(m[2] ?? 0), Number(m[3])];
  if (d) return `${d} ${d === 1 ? "day" : "days"}${h ? ` ${h} h` : ""}`;
  if (h) return `${h} h${min ? ` ${min} min` : ""}`;
  return `${min} min`;
}

/** An alert's ISO times in the page's words ("since 2026-11-07T18:02:00" → "since Nov 7, 2026, 6:02 PM"). */
const alertWords = (t: string) =>
  t
    .replace(/\d{4}-\d{2}-\d{2}T\d{2}:\d{2}(?::\d{2})?(?:[+-]\d{2}:\d{2}|Z)?/g, (iso) => when(iso))
    .replace(/\(closed: (\w+)\)/g, "(it closed on $1)");

/** The page's answer when nothing needs attention: what moved, and when. */
export function quietWords(s: any, now: number) {
  const parts: string[] = [];
  for (const [name, c] of Object.entries<any>(s.crawls ?? {}))
    if (c.running && c.log?.progress_at)
      parts.push(`the ${(CRAWL_NAMES[name] ?? name).toLowerCase()} moved ${ago(c.log.progress_at, now)}`);
  if (s.builds?.index_built_at) parts.push(`the index was built ${ago(s.builds.index_built_at, now)}`);
  if (s.ocr) {
    const left = s.ocr.volumes - s.ocr.volumes_complete;
    parts.push(left ? `OCR has ${left} ${left === 1 ? "volume" : "volumes"} to read` : "OCR is complete");
    if (s.ocr.not_split?.length)
      parts.push(
        `${s.ocr.not_split.length} read ${s.ocr.not_split.length === 1 ? "volume is" : "volumes are"} not split`,
      );
  }
  return `All quiet${parts.length ? `: ${parts.join("; ")}` : ""}.`;
}

/** The opening's finding: the quiet line, or how many things need attention (the list follows it). */
export function pipelineFinding(s: any, now: number) {
  const n = s.alerts?.length ?? 0;
  const errors = (s.alerts ?? []).filter((a: any) => a.level === "error").length;
  if (!n) return quietWords(s, now);
  return `${n === 1 ? "One thing needs" : `${n} things need`} attention${errors ? `, ${errors === n ? (n === 1 ? "a problem" : "all problems") : `${errors} of them ${errors === 1 ? "a problem" : "problems"}`}` : ""}.`;
}

/** The opening's figures: crawls running, OCR volumes read, the index's build, the newest probe's gaps and
 * duplicates, and the other spiders and watchers running. */
export function pipelineVitals(s: any, now: number): Vital[] {
  const crawls = Object.entries<any>(s.crawls ?? {});
  const running = crawls.filter(([, c]) => c.running).map(([name]) => CRAWL_NAMES[name] ?? name);
  const probe = s.builds?.probes?.length ? s.builds.probes[s.builds.probes.length - 1] : null;
  const others = (s.processes?.spiders?.length ?? 0) + (s.processes?.watchers?.length ?? 0);
  return [
    {
      label: "Crawls running",
      value: crawls.length ? `${running.length} of ${crawls.length}` : null,
      note: running.length ? running.join("; ") : "none",
    },
    {
      label: "OCR volumes read",
      value: s.ocr ? `${num(s.ocr.volumes_complete)} of ${num(s.ocr.volumes)}` : null,
      note: s.ocr ? `${num(s.ocr.pages_cached)} of ${num(s.ocr.pages)} pages` : undefined,
    },
    {
      label: "Index built",
      value: s.builds?.index_built_at ? ago(s.builds.index_built_at, now) : null,
      note: s.builds?.index_built_at ? whenDay(s.builds.index_built_at) : undefined,
    },
    {
      label: "Newest probe",
      value: probe?.total ? `${num(probe.total.gaps)} gaps` : null,
      note: probe?.total ? `${num(probe.total.dups)} duplicates; ${whenDay(probe.at)}` : undefined,
    },
    { label: "Also running", value: num(others), note: "spiders and watchers" },
  ];
}

function Meter({ value, total, label }: { value: number; total: number; label: string }) {
  const share = total ? Math.min(1, value / total) : 0;
  return (
    <div className="meter">
      <div className="meter-head">
        <span>{label}</span>
        <strong>
          {num(value)} <span className="muted">of {num(total)}</span>
        </strong>
      </div>
      <div
        className="track"
        role="meter"
        aria-valuenow={value}
        aria-valuemin={0}
        aria-valuemax={total}
        aria-valuetext={`${num(value)} of ${num(total)}`}
        aria-label={label}
      >
        <span className="fill" style={{ width: `${share * 100}%` }} />
      </div>
    </div>
  );
}

export function PipelinePage() {
  const q = useQuery({
    queryKey: ["pipeline"],
    queryFn: async () => {
      const r = await fetch("/api/pipeline");
      if (!r.ok) throw new Error(`the app's server answered ${r.status}`);
      return (await r.json()) as Answer;
    },
    refetchInterval: 30_000,
  });
  const now = useNow();
  if (q.isPending) return <Skeleton label="Reading the pipeline's status…" rows={6} heading />;
  // a refresh that fails keeps the last answer on the page; only a first read that fails has nothing to show
  if (!q.data)
    return (
      <div>
        <h1>Pipeline</h1>
        <section className="card error" role="alert">
          <p>The app's server did not answer, so the pipeline's status cannot be read. Is the dev server running?</p>
          <details>
            <summary className="small">What went wrong</summary>
            <p className="small muted">{String(q.error)}</p>
          </details>
        </section>
      </div>
    );
  const a = q.data;
  if (!a.available) {
    return (
      <div>
        <h1>Pipeline</h1>
        <section className="card">
          <p>Pipeline status is not available here: {a.reason}</p>
          <p className="muted small">
            It needs the checkout that runs the crawls (its logs, <code>data/</code>, <code>ars/</code> and{" "}
            <code>dist/</code>), set with <code>AZLEX_ROOT</code>. A fetched index has no pipeline to show.
          </p>
        </section>
      </div>
    );
  }
  const s = a.status;
  const read = Date.parse(a.fetched_at);
  const contents: ContentsItem[] = [
    ...(s.alerts.length ? [{ href: "#alerts", label: "Needs attention", count: s.alerts.length }] : []),
    { href: "#crawls", label: "Crawls and OCR" },
    ...(s.processes.spiders.length || s.processes.watchers.length
      ? [{ href: "#also-running", label: "Also running" }]
      : []),
    ...(s.builds ? [{ href: "#builds", label: "Builds and probes" }] : []),
    ...(s.feeds?.some((f: any) => f.bytes > 0) ? [{ href: "#feeds", label: "Feeds" }] : []),
  ];
  return (
    <div className="pipeline">
      <Entry
        title="Pipeline"
        subject={
          <>
            Read {ago(a.fetched_at, now)} ({when(a.fetched_at)}) from <code>{s.root}</code>
            {a.refreshing && <>, refreshing now</>}. Read-only: nothing here starts or stops a crawl.
          </>
        }
        // the answer, announced when it changes: all quiet, or how many things need attention
        finding={
          <span role="status" aria-live="polite">
            {pipelineFinding(s, now)}
          </span>
        }
        vitals={pipelineVitals(s, now)}
        contents={contents}
      />
      {(q.error || a.failure || now - read > 5 * 60_000) && (
        <p className="small warn-text" role="alert">
          {q.error
            ? `The last refresh did not reach the app's server (${String(q.error)}); `
            : a.failure
              ? `The last status read failed${a.failed_at ? ` ${ago(a.failed_at, now)}` : ""} (${a.failure}); `
              : ""}
          what follows is as of {ago(a.fetched_at, now)}.
        </p>
      )}
      {s.alerts.length > 0 && (
        <ul className="alerts" id="alerts">
          {s.alerts.map((al: any, i: number) => (
            <li key={i} className={al.level === "error" ? "critical" : "warning"}>
              <span className="badge-icon" aria-hidden>
                {al.level === "error" ? "■" : "▲"}
              </span>
              <strong>{al.level === "error" ? "Problem" : "Note"}:</strong>{" "}
              {CRAWL_NAMES[al.crawl] ?? al.crawl ?? "build"}: {alertWords(al.text)}
            </li>
          ))}
        </ul>
      )}

      <div className="grid-2" id="crawls">
        {Object.entries(s.crawls).map(([name, c]: [string, any]) => (
          <Crawl key={name} name={name} c={c} generated={s.generated_at} now={now} />
        ))}
        {s.ocr && <Ocr o={s.ocr} now={now} />}
      </div>

      {(s.processes.spiders.length > 0 || s.processes.watchers.length > 0) && (
        <section className="card" id="also-running">
          <h2>Also running</h2>
          <table className="stack-table">
            <caption className="sr-only">Other crawls and watchers running</caption>
            <thead>
              <tr>
                <th>Spider</th>
                <th>Arguments</th>
                <th>Writes to</th>
                <th className="r">Running for</th>
              </tr>
            </thead>
            <tbody>
              {s.processes.spiders.map((p: any) => (
                <tr key={p.pid}>
                  <td className="stack-head">
                    {p.kind === "runspider" ? p.name.replace(/^scripts\/spiders\//, "") : p.name}
                  </td>
                  <td className="small" data-label="Arguments">
                    {Object.keys(p.args).length ? (
                      Object.entries(p.args)
                        .map(([k, v]) => `${k}=${v}`)
                        .join(" ")
                    ) : (
                      <span className="muted">none</span>
                    )}
                  </td>
                  <td className="small" data-label="Writes to">
                    {p.output ? <code>{p.output}</code> : <span className="muted">not said</span>}
                    {p.settings?.LOG_FILE && (
                      <div className="muted">
                        log <code>{p.settings.LOG_FILE}</code>
                      </div>
                    )}
                  </td>
                  <td className="r small" data-label="Running for">
                    {elapsedWords(p.elapsed)}
                  </td>
                </tr>
              ))}
              {s.processes.watchers.map((w: any) => (
                <tr key={w.pid}>
                  <td className="stack-head">watcher</td>
                  <td className="small" colSpan={2} data-label="Command">
                    <code>{w.argv.join(" ")}</code>
                  </td>
                  <td className="r small" data-label="Running for">
                    {elapsedWords(w.elapsed)}
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </section>
      )}

      {s.builds && <Builds b={s.builds} now={now} />}

      <Feeds feeds={s.feeds} now={now} />
    </div>
  );
}

/** The crawls' output files, newest first, folded: a disk listing a normal night does not need, one click away. */
function Feeds({ feeds, now }: { feeds: any[]; now: number }) {
  const rows = feeds.filter((f) => f.bytes > 0).toSorted((a, b) => Date.parse(b.modified) - Date.parse(a.modified));
  if (!rows.length) return null;
  return (
    <section className="card" id="feeds">
      <h2>Feeds</h2>
      <details>
        <summary className="small">
          {rows.length} feeds; the newest, {rows[0].name}, written {ago(rows[0].modified, now)}
        </summary>
        <table className="stack-table">
          <caption className="sr-only">The crawls' feeds, newest first</caption>
          <thead>
            <tr>
              <th>Feed</th>
              <th className="r">Size</th>
              <th>Last written</th>
            </tr>
          </thead>
          <tbody>
            {rows.map((f: any) => (
              <tr key={f.name}>
                <td className="stack-head">{f.name}</td>
                <td className="r" data-label="Size">
                  {bytes(f.bytes)}
                </td>
                <td data-label="Last written">
                  <At iso={f.modified} now={now} />
                </td>
              </tr>
            ))}
          </tbody>
        </table>
      </details>
      <p className="muted small">
        Feeds lag their crawl: the exporter buffers items, so the log's page count is the truth.
      </p>
    </section>
  );
}

function Crawl({ name, c, generated, now }: { name: string; c: any; generated: string; now: number }) {
  const log = c.log;
  const feed = c.feed;
  const finish =
    feed && feed.remaining > 0 && c.running
      ? new Date(Date.parse(generated) + feed.days_remaining * 86_400_000).toISOString().slice(0, 10)
      : null;
  return (
    <section className="card crawl">
      <div className="card-head">
        <h2>{CRAWL_NAMES[name] ?? name}</h2>
        {log ? <Badge state={log.state} /> : <span className="muted small">no log</span>}
      </div>
      {log && (
        <dl className="kv small">
          <dt>Pages this run</dt>
          <dd>
            {num(log.pages)}
            {/* at 120 s between requests a minute's rate reads 0 or 1; the time of the last page says more */}
            {log.pages_per_min != null && log.pages_per_min >= 2 && (
              <span className="muted"> ({log.pages_per_min} a minute)</span>
            )}
          </dd>
          <dt>Last progress</dt>
          <dd>
            <At iso={log.progress_at} now={now} />
          </dd>
          {log.closed && (
            <>
              <dt>Closed</dt>
              <dd>
                {log.closed}, <At iso={log.modified} now={now} />
              </dd>
            </>
          )}
          {(log.retries > 0 || log.unhandled_status > 0) && (
            <>
              <dt>Retries</dt>
              <dd>
                {num(log.retries)} retried, {num(log.unhandled_status)} refused
              </dd>
            </>
          )}
          {log.disk_queue_errors > 0 && (
            <>
              <dt>Disk queue</dt>
              <dd className={c.running ? "warn-text" : ""}>
                {num(log.disk_queue_errors)} errors writing the request queue to disk (Errno 22)
              </dd>
            </>
          )}
          {log.tracebacks > 0 && (
            <>
              <dt>Tracebacks</dt>
              <dd className={c.running ? "warn-text" : ""}>{num(log.tracebacks)} in the log</dd>
            </>
          )}
        </dl>
      )}
      {log && !c.running && (log.tracebacks > 0 || log.disk_queue_errors > 0) && (
        <p className="small">This run ended with errors in its log; read it before relying on what it fetched.</p>
      )}
      {c.processes.map((p: any) => (
        <p key={p.pid} className="muted small">
          Process {p.pid}, running for {elapsedWords(p.elapsed)}
          {p.args.only && <>, only {p.args.only}</>}
        </p>
      ))}
      {feed?.sections_listed > 0 && (
        <>
          <Meter label="Sections fetched (live feed)" value={feed.sections_fetched} total={feed.sections_listed} />
          <Meter label="Titles complete" value={feed.titles_complete} total={feed.titles_listed} />
          <p className="muted small">
            {num(feed.remaining)} sections left, about {feed.days_remaining} days at 720 a day (robots.txt asks for 120
            s between requests)
            {finish && <>; at that pace, done about {whenDay(finish)}</>}.
            {feed.newest && (
              <>
                {" "}
                Newest: § {feed.newest.section}, <At iso={feed.newest.fetched_at} now={now} />.
              </>
            )}
          </p>
          {feed.refresh && (
            <Meter label="Refresh list fetched" value={feed.refresh.fetched} total={feed.refresh.listed} />
          )}
        </>
      )}
      {feed?.section_items != null && (
        <p className="small">
          {num(feed.section_items)} section items, {feed.titles} titles in the feed.
        </p>
      )}
      {log?.last_line && (
        <>
          <p className="muted small">
            Last line of <code>{log.path}</code>:
          </p>
          <pre className="logline">{log.last_line}</pre>
        </>
      )}
    </section>
  );
}

function Ocr({ o, now }: { o: any; now: number }) {
  return (
    <section className="card">
      <div className="card-head">
        <h2>OCR cache</h2>
        <Badge state={o.volumes_complete === o.volumes ? "finished" : "running"} />
      </div>
      <Meter label="Volumes read" value={o.volumes_complete} total={o.volumes} />
      <Meter label="Pages read" value={o.pages_cached} total={o.pages} />
      <p className="small">
        {o.not_split.length ? (
          <>
            {o.not_split.length} read volume{o.not_split.length > 1 ? "s" : ""} not yet split into acts:{" "}
            {o.not_split.map((id: string, i: number) => (
              <span key={id}>
                {i > 0 && ", "}
                <a href={`https://azmemory.azlibrary.gov/nodes/view/${id}`} target="_blank" rel="noreferrer">
                  Arizona Memory volume {id}
                </a>
              </span>
            ))}
          </>
        ) : (
          "Every read volume is split."
        )}
      </p>
      <p className="muted small">
        Newest page <At iso={o.newest_page_at} now={now} /> (from {o.newest_from}).
      </p>
    </section>
  );
}

function Builds({ b, now }: { b: any; now: number }) {
  const built = b.index_built_at ? Date.parse(b.index_built_at) : null;
  const logOlder = built != null && b.latest_log && Date.parse(b.latest_log.modified) < built - 60_000;
  const newestProbe = b.probes.length ? b.probes[b.probes.length - 1].at : null;
  const probeOlder = built != null && newestProbe && Date.parse(newestProbe) < built - 60_000;
  return (
    <section className="card" id="builds">
      <h2>Builds and probes</h2>
      <dl className="kv small">
        <dt>Index built</dt>
        <dd>
          <At iso={b.index_built_at} now={now} />
        </dd>
        {b.latest_log && (
          <>
            <dt>Latest build log</dt>
            <dd>
              <code>{b.latest_log.name}</code>, <At iso={b.latest_log.modified} now={now} />{" "}
              {b.latest_log.failed && (
                <span className="badge critical">
                  <span aria-hidden>■</span> failed
                </span>
              )}
            </dd>
          </>
        )}
      </dl>
      {(logOlder || probeOlder) && (
        <p className="small">
          <span className="flag">older than the index</span>{" "}
          {logOlder && "The latest build log here is older than the index, so it is not the build that made it"}
          {logOlder && probeOlder && "; and "}
          {probeOlder && `the newest probe (${ago(newestProbe, now)}) is older than the index`}.
        </p>
      )}
      {b.latest_log?.tail?.length > 0 && <pre className="logline">{b.latest_log.tail.join("\n")}</pre>}
      {b.probes.length > 1 && <ProbeChart probes={b.probes.filter((p: any) => p.total)} />}
      {b.probes.length > 0 && (
        <details>
          <summary className="small">Every probe run, newest first ({b.probes.length})</summary>
          <table>
            <caption className="sr-only">Splitter probe runs, newest first</caption>
            <thead>
              <tr>
                <th>Probe</th>
                <th className="r">Chapters found</th>
                <th className="r">Gaps</th>
                <th className="r">Duplicates</th>
                <th className="r">Sections</th>
              </tr>
            </thead>
            <tbody>
              {b.probes.toReversed().map((p: any) => (
                <tr key={p.name}>
                  <td>{when(p.at)}</td>
                  <td className="r">{num(p.total?.found)}</td>
                  <td className="r">{num(p.total?.gaps)}</td>
                  <td className="r">{num(p.total?.dups)}</td>
                  <td className="r">{num(p.total?.sections)}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </details>
      )}
    </section>
  );
}

/** A round step near n: 1, 2 or 5 times a power of ten. */
export function niceStep(n: number) {
  const p = 10 ** Math.floor(Math.log10(Math.max(1, n)));
  const f = n / p;
  return (f <= 1 ? 1 : f <= 2 ? 2 : f <= 5 ? 5 : 10) * p;
}

const SERIES = [
  ["gaps", "Gaps", "--series-1"],
  ["dups", "Duplicates", "--series-2"],
] as const;

/** Gaps and duplicate chapters over the full probes: one axis (both are chapter counts), direct labels, hover readout. */
function ProbeChart({ probes }: { probes: any[] }) {
  const [hover, setHover] = useState<number | null>(null);
  const W = 640,
    H = 180,
    L = 36,
    R = 92,
    T = 12,
    B = 24;
  const pts = useMemo(() => probes.map((p) => ({ t: Date.parse(p.at), ...p.total })), [probes]);
  const t0 = pts[0].t,
    t1 = pts[pts.length - 1].t || t0 + 1;
  const top = Math.max(1, ...pts.flatMap((p) => [p.gaps ?? 0, p.dups ?? 0]));
  // round ticks: the axis reads 0 / 100 / 200 / 300, not 0 / 121 / 241
  const step = niceStep(top / 3);
  const ymax = Math.ceil(top / step) * step;
  const x = (t: number) => L + ((t - t0) / Math.max(1, t1 - t0)) * (W - L - R);
  const y = (v: number) => T + (1 - v / ymax) * (H - T - B);
  const ticks = Array.from({ length: Math.round(ymax / step) + 1 }, (_, i) => i * step);
  const last = pts[pts.length - 1];
  return (
    <figure className="probe-chart viz-root">
      <figcaption className="small">
        Splitter probe: chapters missing (gaps) and found twice (duplicates), across all volumes
      </figcaption>
      <div className="legend">
        {SERIES.map(([k, label, v]) => (
          <span key={k}>
            <i className="key" style={{ background: `var(${v})` }} /> {label}
          </span>
        ))}
      </div>
      <svg
        viewBox={`0 0 ${W} ${H}`}
        role="img"
        aria-label={`Gaps and duplicates over ${pts.length} probe runs, ${when(probes[0].at)} to ${when(probes[probes.length - 1].at)}: gaps went from ${pts[0].gaps ?? 0} to ${last.gaps ?? 0}, duplicates from ${pts[0].dups ?? 0} to ${last.dups ?? 0}. Every run is in the probe table below.`}
        onPointerLeave={() => setHover(null)}
        onPointerMove={(e) => {
          const r = (e.currentTarget as SVGSVGElement).getBoundingClientRect();
          const px = ((e.clientX - r.left) / r.width) * W;
          let best = 0;
          pts.forEach((p, i) => {
            if (Math.abs(x(p.t) - px) < Math.abs(x(pts[best].t) - px)) best = i;
          });
          setHover(best);
        }}
      >
        {ticks.map((v) => (
          <g key={v}>
            <line x1={L} x2={W - R} y1={y(v)} y2={y(v)} className="grid" />
            <text x={L - 6} y={y(v) + 4} textAnchor="end" className="axis">
              {v}
            </text>
          </g>
        ))}
        <text x={L} y={H - 6} className="axis">
          {new Date(t0).toLocaleDateString("en-US", { month: "short", day: "numeric", year: "numeric" })}
        </text>
        <text x={W - R} y={H - 6} textAnchor="end" className="axis">
          {new Date(t1).toLocaleDateString("en-US", { month: "short", day: "numeric", year: "numeric" })}
        </text>
        {hover != null && <line x1={x(pts[hover].t)} x2={x(pts[hover].t)} y1={T} y2={H - B} className="crosshair" />}
        {SERIES.map(([k, label, v]) => (
          <g key={k} style={{ color: `var(${v})` }}>
            <polyline
              fill="none"
              stroke="currentColor"
              strokeWidth={2}
              strokeLinejoin="round"
              points={pts.map((p) => `${x(p.t)},${y(p[k] ?? 0)}`).join(" ")}
            />
            {pts.map((p, i) => (
              <circle
                key={i}
                cx={x(p.t)}
                cy={y(p[k] ?? 0)}
                r={hover === i ? 5 : 4}
                fill="currentColor"
                stroke="var(--surface)"
                strokeWidth={2}
              />
            ))}
            <text x={W - R + 10} y={y(last[k] ?? 0) + 4} className="direct">
              {label} {last[k]}
            </text>
          </g>
        ))}
      </svg>
      {hover != null && (
        <div className="readout small">
          <strong>{when(probes[hover].at)}</strong>: <strong>{pts[hover].gaps}</strong> gaps,{" "}
          <strong>{pts[hover].dups}</strong> duplicates
          {pts[hover].found != null && <>, {num(pts[hover].found)} chapters found</>}.
        </div>
      )}
    </figure>
  );
}
