// What a page will look like while its tool call is out: grey bars in the shape of the answer. The sentence that
// used to show ("Reading the act…") stays for screen readers.
type Shape = "lines" | "text" | "table" | "tiles";

const WIDTHS = [92, 78, 88, 64, 96, 71, 84, 58];

export function Skeleton({
  label,
  shape = "lines",
  heading = false,
  rows,
}: {
  /** What is being fetched, said to a screen reader. */
  label: string;
  shape?: Shape;
  /** The page's own h1 is not drawn yet, so draw a bar for it. */
  heading?: boolean;
  rows?: number;
}) {
  const n = rows ?? { lines: 3, text: 8, table: 6, tiles: 8 }[shape];
  return (
    <div className={`skeleton skeleton-${shape}`} role="status">
      <span className="sr-only">{label}</span>
      {heading && <div className="sk-bar sk-heading" aria-hidden />}
      <div className="sk-body" aria-hidden>
        {shape === "tiles"
          ? Array.from({ length: n }, (_, i) => (
              <div key={i} className="sk-tile">
                <div className="sk-bar sk-number" />
                <div className="sk-bar sk-label" />
              </div>
            ))
          : Array.from({ length: n }, (_, i) =>
              shape === "table" ? (
                <div key={i} className="sk-row">
                  <div className="sk-bar" style={{ width: "3rem" }} />
                  <div className="sk-bar" style={{ width: "6rem" }} />
                  <div className="sk-bar" style={{ flex: 1, maxWidth: `${WIDTHS[i % WIDTHS.length]}%` }} />
                </div>
              ) : (
                <div key={i} className="sk-bar sk-line" style={{ width: `${WIDTHS[i % WIDTHS.length]}%` }} />
              ),
            )}
      </div>
    </div>
  );
}
