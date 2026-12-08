// Which hosts the API answers. Hono listens on 127.0.0.1 only, but a page on any site can make
// the browser send requests there through a domain re-pointed at 127.0.0.1 (DNS rebinding); its Host header still
// names that domain. So a request is answered only when its Host is this machine by name, an IP address (a rebinding
// needs a domain name; Vite's own dev server allows addresses the same way, so the LAN address keeps working), or a
// host named in ALLOWED_HOSTS (a tunnel; web/.env.local). A request that changes anything must also come from such
// an origin, though every route today is a GET.
import { isIP } from "node:net";
import type { MiddlewareHandler } from "hono";
import { loadEnv } from "vite";

/** ALLOWED_HOSTS as the dev server reads it: the environment first, else the env files Vite loads for the mode
 * (.env, .env.local, .env.[mode], .env.[mode].local, the later winning), parsed by Vite's own loadEnv, so the API and
 * the page agree on the tunnel's host; comma-separated. */
export function allowedHostsFrom(dir: string, mode = "development", env: NodeJS.ProcessEnv = process.env): string[] {
  const raw = env.ALLOWED_HOSTS ?? loadEnv(mode, dir, "ALLOWED_HOSTS").ALLOWED_HOSTS ?? "";
  return raw
    .split(",")
    .map((h) => h.trim().toLowerCase())
    .filter(Boolean);
}

/** The allowed hosts read again every few seconds, so an edit to .env.local reaches the API without a restart, as
 * it reaches the dev server's page. */
export function liveAllowedHosts(dir: string, mode: string, everyMs = 5000): () => string[] {
  let read = { at: 0, hosts: [] as string[] };
  return () => {
    if (Date.now() - read.at > everyMs) read = { at: Date.now(), hosts: allowedHostsFrom(dir, mode) };
    return read.hosts;
  };
}

/** The host name of a Host header or an Origin, without its port or IPv6 brackets; null when unreadable. */
export function hostName(value: string | null | undefined): string | null {
  if (!value) return null;
  try {
    const url = new URL(/^[a-z][a-z0-9+.-]*:\/\//i.test(value) ? value : `http://${value}`);
    return url.hostname.replace(/^\[(.*)\]$/, "$1").toLowerCase() || null;
  } catch {
    return null;
  }
}

/** Whether a host name is one the API answers: this machine, an IP address, or one of `extra` (".example.dev" also
 * allows its subdomains, as Vite reads the list). */
export function hostAllowed(name: string | null, extra: string[]): boolean {
  if (!name) return false;
  if (name === "localhost" || name.endsWith(".localhost") || isIP(name)) return true;
  return extra.some((h) => (h.startsWith(".") ? name === h.slice(1) || name.endsWith(h) : name === h));
}

/** Refuses, with a 403 before any route: a request whose Host is not allowed; one another site's page sent (the
 * browser's Sec-Fetch-Site says so, for /api/ only: "same-site" is not enough, since another port of localhost is the
 * same site);
 * and one other than GET or HEAD whose Origin is not allowed. */
export function hostGuard(hosts: string[] | (() => string[])): MiddlewareHandler {
  return async (c, next) => {
    const extra = typeof hosts === "function" ? hosts() : hosts;
    // the API only: a link from another site to the app's page (npm start serves it here) is a navigation, and opens
    const site = c.req.header("sec-fetch-site");
    if (c.req.path.startsWith("/api/") && site && site !== "same-origin" && site !== "none")
      return c.json({ error: "cross-site request refused" }, 403);
    // the node server builds the request's URL from its Host header; a request made in-process has only the URL
    if (!hostAllowed(hostName(c.req.header("host") ?? new URL(c.req.url).host), extra))
      return c.json({ error: "host not allowed" }, 403);
    const safe = c.req.method === "GET" || c.req.method === "HEAD";
    if (!safe && !hostAllowed(hostName(c.req.header("origin")), extra))
      return c.json({ error: "origin not allowed" }, 403);
    await next();
  };
}
