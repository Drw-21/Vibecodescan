// Runs the same standalone server that the production image runs.
import { cpSync } from "node:fs";

cpSync(".next/static", ".next/standalone/.next/static", { recursive: true });
cpSync("public", ".next/standalone/public", { recursive: true });
process.chdir(".next/standalone");
await import(new URL("../.next/standalone/server.js", import.meta.url).href);
