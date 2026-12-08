# web/

@DESIGN.md

Before committing: `npm run format`, then `npm run lint`.

Run the whole gate before each commit on a web branch (not only on its tip before main is fast-forwarded to it),
since CI first runs the browser tests once the code is on main, and a red commit inside a green tip still lands: `npm run format`, `npx oxlint` (no output but npm's warnings), `npx tsc
--noEmit`, `npx vitest run`, `npm run build`, `npx playwright test` (it serves the build, so build first).
