# azlex web

A local browser view of the index. It reaches the index only through
`azlex-mcp`, and every result shows its caveats and coverage. The look is in
[DESIGN.md](DESIGN.md), the decision in
[ADR 0012](../docs/adr/0012-browser-app-in-web-as-an-mcp-client.md);
[PLAN.md](PLAN.md) is the first plan, kept for its reasons.

What it shows: a statute's text as of any compilation, its history and the
acts that changed it, with diffs between years; a title's contents; session
laws and their sections; a bill's versions, floor and committee roll calls,
sponsors, adopted and proposed amendments, staff fact sheets and JLBC's fiscal
notes; a session's roster, committees, vetoes, floor votes, ballot measures,
strike-everything amendments and fiscal notes; people's careers; districts
and election results; ballot measures and their votes; the State's
appropriations by year and agency; and a search over statutes, session laws,
the governor's messages and bills' titles. The status pages (Index status,
Compilations, Pipeline, Sources) say what the index holds and where it came
from.

Needs Node 24, `uv`, and a built or fetched index. The tests need no index but
do need `uv` and this repository's Python environment (`uv sync` at the
repository root): `npm test` and the browser tests build a small synthetic index
with the Python code and call the real `azlex-mcp` over it.

```sh
cd web
npm install
npm run dev     # API on 127.0.0.1:5180, app on http://127.0.0.1:5173
npm run build && npm start   # one process serving the built app on :5180
npm test        # builds the synthetic index, calls the real azlex-mcp
npm run lint    # oxlint (.oxlintrc.json)
npm run format  # oxfmt (.oxfmtrc.json); CI runs format:check
```

The index defaults to `../dist/azlex.sqlite`. Set `AZLEX_DB` to use another
one, for example in a worktree, which has no `dist/`:

```sh
AZLEX_DB=/path/to/the/checkout/dist/azlex.sqlite npm run dev
```

To reach the dev server through a tunnel (ngrok, say), name its host in `.env.local`, which is not committed (no
`.env` file is); several are comma-separated:

```sh
ALLOWED_HOSTS=example.ngrok-free.dev
```

The Pipeline page runs `azlex-status --json` (read-only) against the checkout
that holds the crawl logs, `data/`, `ars/` and `dist/`. That is `AZLEX_ROOT`,
which defaults to the checkout whose `dist/` holds the index. With a fetched
index there is no pipeline, and the page says so.

What is reachable, and from where:

- The API listens on 127.0.0.1:5180 only. `npm run dev` binds the app's dev
  server to 127.0.0.1:5173 too. To open it to the local network (`npm run dev --
  --host` would reach `concurrently`, not Vite), start the two yourself:
  `npx concurrently -k -n api,web "tsx watch server/index.ts" "vite --host 0.0.0.0"`.
  It is then open to the network, and its `/api` proxy with it; a tunnel
  publishes it to anyone who has the address.
- Through either, every allow-listed tool can be called, and `/api/pipeline`
  and `/api/build` show the pipeline's status and the build. The tools are
  read-only and the data is public record; the exposure is of the server's
  time and of those status pages.
- A call to `/api/` that another site's page sent (the browser's
  `Sec-Fetch-Site` not `same-origin` or `none`) is refused; a link from
  another site to a page still opens it. At most 64 calls wait for the index
  at once; past that a call is turned away (503) rather than queued.
- The API answers only a request addressed to this machine (`localhost`), an
  IP address (the LAN address; a DNS rebinding needs a domain name) or a host
  in `ALLOWED_HOSTS`, and refuses any other with 403 before any route
  (`server/hosts.ts`). A request that changes anything must also come from such
  an origin. A tunnel is open to whoever has its address: put its own sign-in
  (ngrok's basic auth, say) in front of it.
- Paths the pages show are relative to the checkout or to `~`, never the full
  home folder. The server makes no outbound requests.

When `dist/MANIFEST.json` changes after a rebuild, the server restarts
`azlex-mcp` (a call that finds the build changed restarts it first), and the
page refetches everything.
