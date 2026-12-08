// The app as `npm start` runs it, on the synthetic index, for the browser tests (playwright.config.ts starts it).
import { spawn } from "node:child_process";
import { rmSync } from "node:fs";
import { buildSyntheticIndex } from "../tests/synthetic.ts";

const { dir, db } = buildSyntheticIndex();
const app = spawn("npx", ["tsx", "server/index.ts"], {
  stdio: "inherit",
  env: { ...process.env, NODE_ENV: "production", AZLEX_DB: db },
});
const stop = () => {
  app.kill();
  rmSync(dir, { recursive: true, force: true });
};
process.on("SIGINT", stop);
process.on("SIGTERM", stop);
app.on("exit", (code) => {
  rmSync(dir, { recursive: true, force: true });
  process.exit(code ?? 0);
});
