# Security

Please report vulnerabilities privately through
[GitHub security advisories](https://github.com/justinrainbow/azlex/security/advisories/new)
rather than in a public issue.

## Scope

- The MCP server runs locally over stdio and opens its SQLite index
  read-only. It makes no network requests.
- `azlex-mcp fetch-data` downloads from the data repository's GitHub
  releases (or the URL given with `--from`) and installs a file only when
  its sha256 matches the release manifest.
- The crawlers (Scrapy spiders, each honouring robots.txt at a fixed delay)
  fetch only: www.azleg.gov, www.azsenate.gov and www.azhouse.gov (the
  Legislature and its chambers' journals), web.archive.org (the Wayback
  Machine), apps.azsos.gov (the Secretary of State's canvasses and
  candidate lists), civicapi.org (election counts), services.arcgis.com
  (the Independent Redistricting Commission's district figures) and
  www2.census.gov (Census TIGER district maps). A few files are downloaded
  by hand in a browser and never by code (the Arizona Memory Project's
  session-law scans, some Annual Financial Reports); see ADR 0004.

Problems with the data itself (wrong text, wrong dates, OCR errors) are not
security issues; please open an ordinary issue.
