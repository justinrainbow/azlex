// azmemory_collect.js — run in the browser console on an Arizona Memory
// Project page. Never run from a script or scraper: the site is behind a
// Cloudflare challenge and robots.txt disallows automated downloads; this
// only reads the item list that your own browser session already shows.
//
// On a collection page (e.g. https://azmemory.azlibrary.gov/nodes/view/64):
//   walks every page of the "Related Documents" list and copies a JSON
//   manifest to the clipboard. Paste it into data/azmemory/manifest.json.
// On a search-results page (e.g. keywords=Arizona Code 1939):
//   collects the visible result titles instead; merge by hand.
//
// Manifest shape: {"collected_at": ISO, "items": [{"node_id": "20949",
//   "title": "Session laws, State of Arizona, 1912, First Legislature, Regular Session"}]}
(async () => {
  const sleep = (ms) => new Promise((r) => setTimeout(r, ms));
  const items = new Map();
  const collectVisible = () => {
    const nodeId = (location.pathname.match(/nodes\/view\/(\d+)/) || [])[1];
    const sel = nodeId ? `a[href*="showbacklinknav=${nodeId}"]` : 'a[href*="/nodes/view/"]';
    for (const a of document.querySelectorAll(sel)) {
      const id = (a.getAttribute("href").match(/nodes\/view\/(\d+)/) || [])[1];
      const title = a.textContent.trim().replace(/\s+/g, " ");
      if (id && title && !items.has(id)) items.set(id, title);
    }
  };
  const body = document.querySelector(".rec-pagination-body");
  const total = body ? Number(body.dataset.totalPages || 1) : 1;
  collectVisible();
  for (let page = 2; page <= total; page++) {
    const next = document.querySelector(".rec-pagination-next");
    if (!next || next.classList.contains("disabled")) break;
    const before = body.dataset.currentPage;
    next.click();
    for (let i = 0; i < 60 && body.dataset.currentPage === before; i++) await sleep(250);
    await sleep(500);
    collectVisible();
    console.log(`page ${page}/${total}: ${items.size} items so far`);
  }
  const manifest = {
    collected_at: new Date().toISOString(),
    source_page: location.href,
    items: [...items].map(([node_id, title]) => ({ node_id, title })),
  };
  const json = JSON.stringify(manifest, null, 2);
  try { await navigator.clipboard.writeText(json); console.log("manifest copied to clipboard"); } catch (e) { console.log(json); }
  return `${items.size} items`;
})();
