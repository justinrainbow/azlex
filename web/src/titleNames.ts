// Title names as the compilations' indexes give them, shared by the pages (through /api/titles) and the server.

export type TitleRow = { title: number; title_name: string | null; archived?: number | null; listed?: number | null };
type Comp = { year?: number | null; titles_detail?: TitleRow[] | null };

/** A title's name from one compilation year on ("Child Safety" from 2013, after "Children"). */
export type TitleNameRun = { from: number; name: string };
/** Each title's name runs by number, oldest first. */
export type TitleNameRuns = Record<string, TitleNameRun[]>;

/** Each title's name in each compilation's index, as runs of years: a title is renamed now and then (Title 22
 * "Justices of the Peace and Other Courts Not of Record" became "Justice and Municipal Courts" in 2012), and an
 * index can cut a name short ("General Provision"), which another year's longer name replaces. */
export function titleNameRuns(comps: Comp[]): TitleNameRuns {
  const byTitle = new Map<number, Map<number, string>>();
  for (const c of comps) {
    if (c.year == null) continue;
    for (const t of c.titles_detail ?? [])
      if (t.title_name)
        (byTitle.get(t.title) ?? byTitle.set(t.title, new Map()).get(t.title)!).set(c.year, t.title_name);
  }
  const runs: TitleNameRuns = {};
  for (const [title, byYear] of byTitle) {
    const names = [...new Set(byYear.values())];
    // a name that only begins another name of the same title is that name cut short
    const whole = (n: string) =>
      names.reduce((best, o) => (o !== n && o.startsWith(n) && o.length > best.length ? o : best), n);
    const list: TitleNameRun[] = [];
    for (const year of [...byYear.keys()].toSorted((a, b) => a - b)) {
      const name = whole(byYear.get(year)!);
      if (list.at(-1)?.name !== name) list.push({ from: year, name });
    }
    runs[String(title)] = list;
  }
  return runs;
}

/** A title's name in a compilation year: the latest run that had begun by then (the first, before any); without a
 * year, its newest name. Null until the runs are known or where the indexes give no name. */
export function titleNameIn(runs: TitleNameRuns, title: number | string, year?: number | string | null): string | null {
  const list = runs[String(title)];
  if (!list?.length) return null;
  const y = year == null || year === "" ? null : Number(year);
  if (y == null || Number.isNaN(y)) return list[list.length - 1].name;
  let found = list[0];
  for (const r of list) if (r.from <= y) found = r;
  return found.name;
}

/** Each title's newest name by number. */
export function titleNames(comps: Comp[]) {
  const runs = titleNameRuns(comps);
  return new Map(Object.keys(runs).map((t) => [Number(t), titleNameIn(runs, t)!]));
}
