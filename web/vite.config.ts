import react from "@vitejs/plugin-react";
import { loadEnv } from "vite";
import { defineConfig } from "vitest/config";

export default defineConfig(({ mode }) => {
  // .env.local (not committed) can name extra hosts the dev server answers, comma-separated, such as a tunnel:
  // ALLOWED_HOSTS=example.ngrok-free.dev. Read without the VITE_ prefix, so it never reaches the page's code.
  const env = loadEnv(mode, process.cwd(), "");
  const allowedHosts = (env.ALLOWED_HOSTS ?? "")
    .split(",")
    .map((h) => h.trim())
    .filter(Boolean);
  return {
    plugins: [react()],
    server: {
      host: "127.0.0.1",
      port: 5173,
      ...(allowedHosts.length ? { allowedHosts } : {}),
      proxy: { "/api": `http://127.0.0.1:${process.env.PORT ?? 5180}` },
      // the page the tunnel serves carries the API's security headers too (server/index.ts SECURITY_HEADERS)
      headers: {
        "X-Content-Type-Options": "nosniff",
        "Referrer-Policy": "same-origin",
        "Content-Security-Policy": "frame-ancestors 'none'",
      },
    },
    // two projects: "unit" runs anywhere; "index" builds the synthetic index (uv and the Python repository) and
    // calls the real azlex-mcp. `npm test` runs both; `npx vitest run --project unit` the first alone
    test: {
      projects: [
        {
          extends: true,
          test: {
            name: "unit",
            environment: "node",
            include: ["tests/**/*.test.ts"],
            exclude: ["tests/api.test.ts", "tests/manifest.test.ts"],
          },
        },
        {
          extends: true,
          test: {
            name: "index",
            environment: "node",
            include: ["tests/api.test.ts", "tests/manifest.test.ts"],
            globalSetup: ["tests/setup.ts"],
          },
        },
      ],
    },
  };
});
