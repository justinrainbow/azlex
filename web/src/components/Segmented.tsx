// A row of radio buttons drawn as one switch (.segmented): the session page's chamber, a vote list's filters.
import { num } from "../format.ts";

export function Segmented<T extends string>({
  legend,
  name,
  value,
  options,
  onChange,
}: {
  legend: string;
  name: string;
  value: T;
  options: readonly (readonly [T, string, number?])[];
  onChange: (v: T) => void;
}) {
  return (
    <fieldset className="segmented">
      <legend className="sr-only">{legend}</legend>
      {options.map(([v, label, n]) => (
        <label key={v}>
          <input type="radio" name={name} value={v} checked={value === v} onChange={() => onChange(v)} />
          <span>
            {label}
            {n !== undefined && <span className="seg-count"> {num(n)}</span>}
          </span>
        </label>
      ))}
    </fieldset>
  );
}

/** "Roll calls 201–400 of 1,299" with Previous and Next, for a list the server pages. */
export function Pager({
  offset,
  shown,
  total,
  noun,
  onOffset,
}: {
  offset: number;
  shown: number;
  total: number;
  noun: string;
  onOffset: (o: number) => void;
}) {
  if (total <= shown && offset === 0) return null;
  return (
    <div className="filters">
      <span className="muted small" role="status">
        {noun} {num(offset + 1)}–{num(offset + shown)} of {num(total)}
      </span>
      {offset > 0 && <button onClick={() => onOffset(Math.max(0, offset - PAGE))}>Previous</button>}
      {offset + shown < total && <button onClick={() => onOffset(offset + shown)}>Next</button>}
    </div>
  );
}

export const PAGE = 200;
