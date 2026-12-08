// The act sections a Governor struck by item veto, as the index lists them (get_act's item_vetoed): shown on the
// act's page and on the letter's, the same way on both.
import { SectionLink } from "./Text.tsx";

export type VetoedItem = { act_section?: string | null; action?: string | null; section?: string | null };

const WOULD: Record<string, string> = {
  amend: "amended",
  add: "added",
  repeal: "repealed",
  renumber: "renumbered",
  expire: "expired",
  add_article: "added an article",
  add_chapter: "added a chapter",
};

/** One act section the Governor struck, in words: "Sec. 6, which would have amended". The statute is linked after. */
export function vetoedItemWords(v: { act_section?: string | null; action?: string | null }): string {
  const done = v.action ? WOULD[v.action] : null;
  return `Sec. ${v.act_section ?? "?"}${done ? `, which would have ${done}` : ""}`;
}

/** The struck sections, each with the statute it named, and a line that the list holds only those checked. */
export function VetoedItemsList({ items }: { items: VetoedItem[] }) {
  return (
    <>
      <ul>
        {items.map((v, i) => (
          <li key={i}>
            {vetoedItemWords(v)}
            {v.section && (
              <>
                {" "}
                <SectionLink section={v.section}>§ {v.section}</SectionLink>
              </>
            )}
          </li>
        ))}
      </ul>
      <p className="muted small">Only the sections checked so far are listed.</p>
    </>
  );
}
