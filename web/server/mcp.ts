// The app's only way into the index: an MCP client of `azlex-mcp` over stdio (ADR 0012).
// The child opens the index read-only; this process never touches SQLite.
import { Client, SdkError, SdkErrorCode } from "@modelcontextprotocol/client";
import { StdioClientTransport, getDefaultEnvironment } from "@modelcontextprotocol/client/stdio";
import { buildKey, readBuild } from "./manifest.ts";

export type Envelope = { result: unknown; coverage: unknown; caveats: unknown };

// The tools the browser may call: all of azlex-mcp's, which are read-only.
export const TOOLS = new Set([
  "get_section",
  "get_section_history",
  "get_act",
  "get_amendments",
  "search",
  "diff_section",
  "get_citations",
  "get_legislature",
  "find_person",
  "get_person",
  "get_title",
  "get_floor_votes",
  "get_sponsors",
  "get_governor_message",
  "get_committees",
  "get_committee_votes",
  "get_district",
  "get_officeholders",
  "get_vetoes",
  "get_ballot_measures",
  "get_election_results",
  "get_bill_versions",
  "get_bills",
  "get_appropriations",
  "get_executive_budget",
  "get_fiscal_notes",
  "get_candidate_filings",
  "get_bill_summaries",
  "get_bill_file",
  "get_opinions",
  "get_scheduled_repeals",
  "get_voter_protected",
  "get_pamphlet",
  "coverage",
]);

/** A question the tool refused (an unknown tool, arguments it does not take): the reader's to change. */
export class ToolError extends Error {}

/** The tool or its answer failing on the server's side (a crash in the tool, an answer that is no envelope): not the
 * question's fault, so not a 400. */
export class ToolFailed extends Error {}

/** The server is answering too many calls already, or the request that asked was abandoned before its turn. */
export class Busy extends Error {}
export class Abandoned extends Error {}

/** How long a changed build key is given to settle before the child restarts on it. */
const SETTLE_MS = 1500;

/** How many calls may wait for the one child: past this, a request is turned away (503) rather than queued. */
export const MAX_QUEUED = 64;

/** A tool's error with nothing to say but its name ("Error executing tool get_act"): the tool fell over, the
 * server's fault. Any error that says something (a bad date, a value it does not take) is the tool refusing the
 * question, the reader's to change. */
const BARE_FAILURE = /^Error executing tool \S+:?\s*$/;

/** A tool error that is the index file failing, not the question (5e29860b raises SQLite's errors): locked by a
 * rebuild, damaged, or unreadable. The page says the index could not be read, not that the question was wrong. */
export class IndexUnreadable extends ToolError {}

const UNREADABLE =
  /database is locked|database table is locked|disk image is malformed|file is not a database|disk I\/O error|unable to open database|database or disk is full|readonly database|index not found|no such file or directory/i;

/** A call the child did not answer in time: the child is restarted, since the tool keeps running in it and would hold
 * every call queued behind. */
export class ToolTimeout extends Error {}

/** How long a call may take: the first full coverage on a cold child takes seconds; nothing should take a minute. */
export const TOOL_TIMEOUT_MS = 60_000;

/** The envelope a tool returned. FastMCP sends a dict-returning tool's dict as is; a tool with another return type
 * comes wrapped as {result: …}, which is unwrapped here so its caveats are never lost. */
export function envelopeOf(value: unknown): Envelope {
  const v = value as Record<string, unknown> | null;
  const isEnvelope = (x: unknown) =>
    !!x && typeof x === "object" && "result" in (x as object) && Array.isArray((x as Envelope).caveats);
  if (isEnvelope(v)) return v as Envelope;
  if (v && typeof v === "object" && isEnvelope(v.result)) return v.result as Envelope;
  throw new ToolFailed("the tool's answer is not an envelope (result, coverage, caveats)");
}

/** A tool's error as the class its status follows: the index failing (503), the tool falling over with nothing to
 * say (502), or the tool refusing the question in words (400). */
export function toolErrorOf(text: string, name: string): Error {
  const message = text || `${name} failed`;
  if (indexUnreadable(message)) return new IndexUnreadable(message);
  return BARE_FAILURE.test(message) || !text ? new ToolFailed(message) : new ToolError(message);
}

/** Whether a tool's error text is SQLite failing to read the index. */
export const indexUnreadable = (text: string) => UNREADABLE.test(text);

export class AzlexMcp {
  private client: Client | null = null;
  private connecting: Promise<Client> | null = null;
  // calls go through one child one at a time; a respawn waits for the call in flight
  private queue: Promise<unknown> = Promise.resolve();
  /** the build the running child was started on */
  private clientKey: string | null = null;
  /** how many children have been started, for the tests */
  starts = 0;

  constructor(
    private repoRoot: string,
    private db: string,
    /** the index's build identity now; a call answered by a child started on another build restarts it first */
    private currentKey: () => Promise<string> = async () => buildKey(await readBuild(db)),
    /** how long a call may take; a test shortens it */
    public timeoutMs = TOOL_TIMEOUT_MS,
  ) {}

  private async connect(): Promise<Client> {
    const transport = new StdioClientTransport({
      command: "uv",
      args: ["run", "--quiet", "--directory", this.repoRoot, "azlex-mcp", "--db", this.db],
      env: { ...getDefaultEnvironment(), AZLEX_DB: this.db },
      stderr: "inherit",
    });
    const client = new Client({ name: "azlex-web", version: "0.0.0" });
    this.starts++;
    // oxlint-disable-next-line unicorn/prefer-add-event-listener -- the SDK transport has only this callback, no addEventListener
    transport.onclose = () => {
      if (this.client === client) {
        this.client = null;
        this.clientKey = null;
      }
    };
    await client.connect(transport);
    return client;
  }

  /** the last failed start and how long to wait before the next: a missing uv or a child that dies at
   * once is not tried again on every request, but after 1 s, then 2, 4 … up to 30 */
  private failed: { at: number; wait: number; error: unknown } | null = null;

  private async get(): Promise<Client> {
    if (this.client) return this.client;
    if (this.failed && Date.now() - this.failed.at < this.failed.wait) throw this.failed.error;
    this.connecting ??= this.connect().finally(() => {
      this.connecting = null;
    });
    try {
      this.client = await this.connecting;
    } catch (e) {
      const wait = Math.min((this.failed?.wait ?? 500) * 2, 30_000);
      this.failed = { at: Date.now(), wait, error: e };
      throw e;
    }
    this.failed = null;
    return this.client;
  }

  /** calls waiting for the child, the one running included */
  private waiting = 0;

  /** Call a tool and return its envelope unchanged. A request abandoned before its turn (the browser dropped it, or the reader left the page) is
   * skipped; past MAX_QUEUED waiting, a call is turned away rather than queued behind the rest. */
  call(name: string, args: Record<string, unknown> = {}, signal?: AbortSignal): Promise<Envelope> {
    if (!TOOLS.has(name)) return Promise.reject(new ToolError(`unknown tool: ${name}`));
    if (this.waiting >= MAX_QUEUED) return Promise.reject(new Busy("too many calls are waiting for the index"));
    this.waiting++;
    const run = async () => {
      if (signal?.aborted) throw new Abandoned("the request was abandoned before its turn");
      // a rebuild swaps the file under a running child, which keeps reading the old one: the page, which may have
      // seen the new build first, would cache the old answers under the new build's key. So every call checks the
      // build and is answered by a child started on it (the watcher's restart can come up to 30 s late).
      let key = await this.currentKey();
      if (this.client && this.clientKey !== key) {
        // a build writes the index, then its manifest: the key changes twice within moments. Waiting for it to
        // settle restarts the child once, on the finished build
        await new Promise((r) => setTimeout(r, SETTLE_MS));
        key = await this.currentKey();
        await this.drop();
      }
      const client = await this.get();
      this.clientKey ??= key;
      let res;
      try {
        res = await client.callTool({ name, arguments: args }, { timeout: this.timeoutMs });
      } catch (e) {
        // the SDK gave up waiting, but the tool runs on in the child: a fresh child takes the calls queued behind it
        if (e instanceof SdkError && e.code === SdkErrorCode.RequestTimeout) {
          await this.drop();
          throw new ToolTimeout(
            `${name} took longer than ${this.timeoutMs / 1000} s; the index's reader was restarted`,
          );
        }
        throw e;
      }
      const text = res.content.find((c) => c.type === "text")?.text ?? "";
      if (res.isError) {
        throw toolErrorOf(text, name);
      }
      // FastMCP sends the dict as structured content and as JSON text; prefer the structured copy
      return envelopeOf(res.structuredContent ?? JSON.parse(text));
    };
    const p = this.queue.then(run, run).finally(() => {
      this.waiting--;
    });
    this.queue = p.catch(() => undefined);
    return p;
  }

  private async drop(): Promise<void> {
    const old = this.client;
    this.client = null;
    this.clientKey = null;
    await old?.close();
  }

  /** Drop the child so the next call starts a fresh one on the rebuilt index. */
  async respawn(): Promise<void> {
    await this.queue;
    await this.drop();
  }

  /** The tools the child serves, with their parameters' schemas (the tests check the hand-kept lists against it). */
  async listTools() {
    const run = async () => (await this.get()).listTools();
    const p = this.queue.then(run, run);
    this.queue = p.catch(() => undefined);
    return (await p).tools;
  }

  close(): Promise<void> {
    return this.respawn();
  }
}
