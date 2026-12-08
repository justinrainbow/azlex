// A request that failed, said in words with what to do next (DESIGN.md: words, not codes): what could not be read,
// why in a reader's terms, a button to try again, and the server's own message folded away for whoever debugs it.
import { ApiError } from "../api.ts";

/** Why a request failed, for a reader. */
export function failureWords(error: unknown) {
  const status = error instanceof ApiError ? error.status : null;
  if (status === 0 || (error instanceof TypeError && /fetch|network/i.test(error.message)))
    return "The app's server did not answer; check that it is running.";
  // the server turning a call away because many are waiting is not the index failing
  if (status === 503 && error instanceof Error && /too many calls are waiting/.test(error.message))
    return "The server is answering many requests just now; try again in a moment.";
  // no index file at all: nothing to wait for; the server's message (folded below) says how to get one
  if (status === 503 && error instanceof Error && /index not found/.test(error.message))
    return "No index is in place for the app to read: one has to be downloaded or built first (the server's message below says how).";
  if (status === 503)
    return "The index could not be read just now: it may be in the middle of a rebuild, or the file is damaged.";
  if (status === 400) return "The index could not answer this question as asked.";
  if (status != null && status >= 500) return "The app's server could not reach the index just now.";
  return "Something went wrong reading the index.";
}

export function Failed({
  what,
  error,
  retry,
  why,
  detailLabel = "What the server said",
}: {
  what: string;
  error: unknown;
  retry?: () => unknown;
  /** why in words where it is not a request that failed (a page that could not be drawn) */
  why?: string;
  /** the fold's label: what the server said, or, for a page that could not be drawn, what went wrong */
  detailLabel?: string;
}) {
  const detail = error instanceof Error ? error.message : error != null ? String(error) : "";
  return (
    <section className="card error" role="alert">
      <p>
        <strong>Could not read {what}.</strong> {why ?? failureWords(error)}
        {retry && (
          <>
            {" "}
            <button type="button" className="link" onClick={() => retry()}>
              Try again
            </button>
          </>
        )}
      </p>
      {detail && (
        <details>
          <summary className="small">{detailLabel}</summary>
          <p className="small muted">{detail}</p>
        </details>
      )}
    </section>
  );
}

/** A failed request inside a line of text (a table cell, a definition): what could not be read and a way to try
 * again, so a failure never reads as an answer ("No winner marked") or as nothing held. */
export function FailedInline({ what, retry }: { what: string; retry?: () => unknown }) {
  return (
    <span className="warn-text">
      Could not read {what}.
      {retry && (
        <>
          {" "}
          <button type="button" className="link" onClick={() => retry()}>
            Try again
          </button>
        </>
      )}
    </span>
  );
}
