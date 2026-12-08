// Districts of the 2022-2030 map (get_district): the commission's figures, the counties, the outline.
import { num } from "../format.ts";

export type DistrictKind = "legislative" | "congressional";

export type District = {
  kind: DistrictKind;
  /** the 2020 census places inside it (include_places) */
  places?: { name: string; kind: string; geoid: string; population: number; share_of_place_pct: number }[];
  district: number;
  name: string;
  population: number;
  /** the past statewide races are under recounted_on_<first year>_lines; the rest sit here directly */
  figures: Record<string, any>;
  counties: Record<string, number>;
  geometry?: Geometry;
};

type Ring = [number, number][];
export type Geometry = { type: "Polygon"; coordinates: Ring[] } | { type: "MultiPolygon"; coordinates: Ring[][] };

/** The 2022-2030 map was first used in the 2022 election, so it is the 56th Legislature's (2023) and later. */
export const FIRST_LEGISLATURE = 56;
export const onCurrentMap = (legislature: number | null | undefined) =>
  legislature != null && legislature >= FIRST_LEGISLATURE;

/** The legislature a session slug names ("56th-legislature-…" is 56). */
export const legislatureOf = (slug: string) => Number(/^(\d+)(?:st|nd|rd|th)-legislature/.exec(slug)?.[1]) || null;

/** The maps held, newest first: the legislatures elected on each, and its name in a sentence. The 46th (2003-2004)
 * was elected in 2002 on a court's interim map, which is not held. */
export const MAPS = [
  { first: 56, last: null, name: "the 2022–2030 map", drawnBy: "the Independent Redistricting Commission" },
  { first: 51, last: 55, name: "the 2012–2020 map", drawnBy: "the Independent Redistricting Commission" },
  { first: 47, last: 50, name: "the 2004–2010 map", drawnBy: "the Independent Redistricting Commission" },
] as const;

/** The map a legislature was elected on, or null where none is held. */
export const mapOf = (legislature: number | null | undefined) =>
  legislature == null
    ? null
    : (MAPS.find((m) => legislature >= m.first && (m.last == null || legislature <= m.last)) ?? null);

/** A legislature's election year, which picks the map, and its first year sitting, which picks the roster. */
export const electionYear = (legislature: number) => 1910 + 2 * legislature;
export const sittingYear = (legislature: number) => 1911 + 2 * legislature;

/** A district's page: on the current map unless a legislature elected on an earlier one is given. */
export const districtHref = (n: number, kind: DistrictKind = "legislative", legislature?: number | null) =>
  `/districts/${kind}/${n}${legislature != null && !onCurrentMap(legislature) ? `?legislature=${legislature}` : ""}`;

export const KIND_NAME: Record<DistrictKind, string> = {
  legislative: "Legislative district",
  congressional: "Congressional district",
};

const pct = (n: number | null | undefined, digits = 1) =>
  n == null ? "—" : `${n.toLocaleString("en-US", { minimumFractionDigits: digits, maximumFractionDigits: digits })}%`;
export { pct };

/** "Maricopa", "Pima and Pinal": the counties a district reaches, the most people first. Their shares are on the
 *  district's own page, in a table of their own; in a list they read as figures to add up, and the census block
 *  groups behind them do not sum to the district's population. */
export function countyWords(counties: Record<string, number>) {
  const names = Object.entries(counties)
    .toSorted((a, b) => b[1] - a[1])
    .map(([c]) => c);
  return names.length > 1 ? `${names.slice(0, -1).join(", ")} and ${names[names.length - 1]}` : (names[0] ?? "");
}

type Figures = Record<string, number | null | undefined>;

/** The commission's past statewide races recounted on the map's lines, and the year those lines were first used. */
export function recounted(f: District["figures"]): { year: number | null; races: Figures } {
  const key = Object.keys(f).find((k) => /^recounted_on_\d+_lines$/.test(k));
  return key ? { year: Number(/\d+/.exec(key)![0]), races: f[key] ?? {} } : { year: null, races: {} };
}

/** "R+13.9", "D+2.1", "even": the commission's competitiveness figure as a margin. */
export function leanWords(f: Figures) {
  const d = f.competitiveness_dem_pct;
  const r = f.competitiveness_rep_pct;
  if (d == null || r == null) return null;
  const m = Math.abs(r - d);
  if (m < 0.05) return "even";
  return `${r > d ? "R" : "D"}+${m.toFixed(1)}`;
}

/** A district's competitiveness as one bar: the Democratic share from the left, the Republican from the right. */
export function LeanBar({ f }: { f: Figures }) {
  const d = f.competitiveness_dem_pct;
  const r = f.competitiveness_rep_pct;
  if (d == null || r == null) return null;
  return (
    <span className="lean-bar" aria-hidden="true">
      <span className="lb-d" style={{ width: `${(100 * d) / (d + r)}%` }} />
      <span className="lb-r" style={{ width: `${(100 * r) / (d + r)}%` }} />
      <span className="lb-half" />
    </span>
  );
}

/** Rings in SVG units: longitude scaled by the cosine of the middle latitude, north up. */
export function project(g: Geometry) {
  const polys = g.type === "Polygon" ? [g.coordinates] : g.coordinates;
  const pts = polys.flat(2);
  const lats = pts.map((p) => p[1]);
  const lons = pts.map((p) => p[0]);
  const k = Math.cos((((Math.min(...lats) + Math.max(...lats)) / 2) * Math.PI) / 180);
  const x0 = Math.min(...lons) * k;
  const y0 = -Math.max(...lats);
  const w = Math.max(...lons) * k - x0;
  const h = -Math.min(...lats) - y0;
  const s = 1000 / Math.max(w, h);
  const d = polys
    .flatMap((rings) =>
      rings.map(
        (ring) =>
          ring
            .map(([x, y], i) => `${i ? "L" : "M"}${((x * k - x0) * s).toFixed(1)},${((-y - y0) * s).toFixed(1)}`)
            .join("") + "Z",
      ),
    )
    .join("");
  return { d, width: w * s, height: h * s };
}

export function Outline({ g, label }: { g: Geometry; label: string }) {
  const { d, width, height } = project(g);
  const pad = 12;
  return (
    <svg
      className="district-outline"
      viewBox={`${-pad} ${-pad} ${width + 2 * pad} ${height + 2 * pad}`}
      role="img"
      aria-label={label}
    >
      <path d={d} fillRule="evenodd" />
    </svg>
  );
}

/** The commission's figures for the statewide races, in the order it gives them. */
export const RACES: [string, string][] = [
  ["pres_2016", "President, 2016"],
  ["pres_2020", "President, 2020"],
  ["senate_2018", "US Senate, 2018"],
  ["senate_2020", "US Senate, 2020"],
  ["governor_2018", "Governor, 2018"],
  ["attorney_general_2018", "Attorney general, 2018"],
  ["secretary_of_state_2018", "Secretary of state, 2018"],
  ["treasurer_2018", "Treasurer, 2018"],
  ["superintendent_2018", "Superintendent of public instruction, 2018"],
  ["mine_inspector_2018", "Mine inspector, 2018"],
];

export const GROUPS: [string, string][] = [
  ["latino", "Hispanic or Latino"],
  ["white_non_hispanic", "White, not Hispanic"],
  ["black", "Black"],
  ["asian_pacific_islander", "Asian or Pacific Islander"],
  ["native_american", "Native American"],
];

/** "12,909 under (5.42%)", "1,204 over (0.51%)": how far the district's population is from the ideal size. */
export function deviationWords(f: District["figures"]) {
  const d = f.deviation;
  if (d == null) return "—";
  if (d === 0) return "exactly the ideal size";
  const share = f.deviation_pct == null ? "" : ` (${pct(Math.abs(f.deviation_pct), 2)})`;
  return `${num(Math.abs(d))} ${d < 0 ? "under" : "over"}${share}`;
}
