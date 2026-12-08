// Pipeline status from `azlex-status --json` (azlex_tools/status.py), run read-only against the data checkout.
// One run at a time; a request gets the last result straight away (with its age) and starts a refresh when it is stale.
import { execFile } from "node:child_process";

export type PipelineAnswer =
  | {
      available: true;
      status: unknown;
      fetched_at: string;
      age_seconds: number;
      refreshing: boolean;
      /** the last refresh's failure, while an older answer is still served (null once one succeeds) */
      failure: string | null;
      failed_at: string | null;
    }
  | { available: false; reason: string };

export class Pipeline {
  private last: { status: unknown; at: number } | null = null;
  private failure: string | null = null;
  private failedAt: number | null = null;
  private running: Promise<void> | null = null;

  constructor(
    private repoRoot: string,
    private dataRoot: string,
    private maxAgeMs = 60_000,
  ) {}

  private run(): Promise<void> {
    // fixed arguments: nothing from the request reaches the command line
    this.running ??= new Promise<void>((resolve) => {
      execFile(
        "uv",
        ["run", "--quiet", "--directory", this.repoRoot, "azlex-status", "--json", "--root", this.dataRoot],
        { timeout: 120_000, maxBuffer: 16 * 1024 * 1024 },
        (err, stdout, stderr) => {
          if (err) {
            this.failure = (stderr || err.message).trim().split("\n").slice(-3).join(" ");
            this.failedAt = Date.now();
          } else {
            try {
              this.last = { status: JSON.parse(stdout), at: Date.now() };
              this.failure = null;
              this.failedAt = null;
            } catch {
              this.failure = "azlex-status printed something that is not JSON";
              this.failedAt = Date.now();
            }
          }
          resolve();
        },
      );
    }).finally(() => {
      this.running = null;
    });
    return this.running;
  }

  async get(): Promise<PipelineAnswer> {
    const stale = !this.last || Date.now() - this.last.at > this.maxAgeMs;
    if (!this.last) await this.run();
    else if (stale) void this.run();
    if (!this.last) return { available: false, reason: this.failure ?? "no status yet" };
    return {
      available: true,
      status: this.last.status,
      fetched_at: new Date(this.last.at).toISOString(),
      age_seconds: Math.round((Date.now() - this.last.at) / 1000),
      refreshing: this.running !== null,
      failure: this.failure,
      failed_at: this.failedAt ? new Date(this.failedAt).toISOString() : null,
    };
  }
}
