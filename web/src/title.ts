// The browser tab says which page this is: the page's own h1, kept in step as the page loads and changes.
// One rule for every route, so a new page is named the day it is added.

/** "§ 13-4517 Incompetent defendants; disposition; evaluator costs | azlex", from the h1's text; a page with a chosen
 * tab (a session's Floor votes, a search's Bills) names it too: "56th Legislature, 2nd Regular Session (2024): Floor
 * votes | azlex", so two tabs of one page can be told apart in the browser's history and tab bar. */
export function pageTitle(h1: string | null | undefined, tab?: string | null): string {
  const t = (h1 ?? "").replace(/\s+/g, " ").trim();
  const tabWords = (tab ?? "").replace(/\s+/g, " ").trim();
  if (!t) return "azlex";
  // a search's "All" says nothing a reader would look for in a tab bar
  return `${t}${tabWords && tabWords !== "All" ? `: ${tabWords}` : ""} | azlex`;
}

/** Watch `main` and name the tab after its h1; returns the cleanup. */
export function syncTitle(main: HTMLElement): () => void {
  const set = () => {
    const h1 = main.querySelector("h1") as HTMLElement | null;
    const tab = main.querySelector('[role="tab"][aria-selected="true"]') as HTMLElement | null;
    const next = pageTitle(h1?.innerText ?? h1?.textContent, tab?.innerText ?? tab?.textContent);
    if (document.title !== next) document.title = next;
  };
  set();
  const watch = new MutationObserver(set);
  watch.observe(main, { childList: true, subtree: true, characterData: true });
  return () => watch.disconnect();
}
