import { app } from "./app";
import { env } from "./config/env";
import { pool } from "./db/pool";
import { flushPublications, pruneSubmissionRequests } from "./services/catalog-publication";

const server = app.listen(env.port, () => {
  console.log(`[web] listening on port ${env.port}`);
});

// Drain durable source changes after restart as well as during normal service.
let stopping = false;
let publicationTimer: NodeJS.Timeout;
let pruneAt = 0;
async function drainPublications() {
  try { await flushPublications(); }
  catch (err) { console.error("[catalog] Pending publications will retry", err instanceof Error ? err.message : "unknown error"); }
  if (!stopping && Date.now() >= pruneAt) {
    pruneAt = Date.now() + 60_000;
    try { await pruneSubmissionRequests(); }
    catch (err) { console.error("[catalog] Submission retention will retry", err instanceof Error ? err.message : "unknown error"); }
  }
  if (!stopping) publicationTimer = setTimeout(drainPublications, 5000).unref();
}
void drainPublications();
function shutdown(signal: string): void {
  if (stopping) return;
  stopping = true;
  clearTimeout(publicationTimer);
  console.info(`[web] shutdown ${signal}`);
  const deadline = setTimeout(() => {
    console.error("[web] shutdown deadline exceeded");
    process.exit(1);
  }, 25000);
  deadline.unref();
  server.close(() => {
    void pool.end().then(() => {
      clearTimeout(deadline);
    }).catch(() => {
      console.error("[web] database pool shutdown failed");
      process.exitCode = 1;
    });
  });
  // Close SSE and keep-alive connections when the drain deadline expires.
  setTimeout(() => server.closeAllConnections(), 20000).unref();
}
process.once("SIGTERM", () => shutdown("SIGTERM"));
process.once("SIGINT", () => shutdown("SIGINT"));
