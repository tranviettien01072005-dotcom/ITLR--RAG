import { metricsAuthorized, metricsMiddleware, renderMetrics } from "./services/metrics";
import path from "node:path";
import { createHash } from "node:crypto";
import { readdirSync, readFileSync, statSync } from "node:fs";
import { DocumentInputError } from "./services/dataset-extract";
import "express-async-errors";
import express, { NextFunction, Request, Response } from "express";
import cookieParser from "cookie-parser";
import { env } from "./config/env";
import { recommender } from "./services/recommender";
import { BASE_COLUMNS, PROVENANCE_COLUMNS } from "./services/catalog-csv";
import { query } from "./db/pool";
import { loadUser } from "./middleware/auth";
import { securityHeaders, csrfProtection, globalLimiter } from "./middleware/security";
import { authRouter } from "./routes/auth.routes";
import { pagesRouter } from "./routes/pages.routes";
import { apiRouter } from "./routes/api.routes";
import { adminRouter } from "./routes/admin.routes";
import { socialRouter } from "./routes/social.routes";
import { learningRouter } from "./routes/learning.routes";
import { journeyRouter } from "./routes/journey.routes";

export const app = express();
app.disable("x-powered-by");
// Stable within a release so restarts do not force every client to re-download assets.
const publicDir = path.join(__dirname, "public");
function assetDigest(): string {
  const digest = createHash("sha256");
  for (const filename of readdirSync(publicDir, { recursive: true }).map(String).sort()) {
    const file = path.join(publicDir, filename);
    if (!statSync(file).isFile()) continue;
    const contentHash = createHash("sha256").update(readFileSync(file)).digest();
    digest.update(filename).update("\0").update(contentHash);
  }
  return digest.digest("hex");
}
app.locals.ASSET_VER = process.env.ASSET_VERSION || assetDigest();
app.set("trust proxy", env.trustedProxies.length ? env.trustedProxies : false);

app.use(securityHeaders);

app.set("view engine", "ejs");
app.set("views", path.join(__dirname, "views"));
app.use(express.static(publicDir, { maxAge: env.isProd ? "7d" : "1h" }));

app.use(express.urlencoded({ extended: true, limit: "1mb" }));
app.use(express.json({ limit: "1mb" }));
app.use(cookieParser());

// Prometheus metrics: token-protected (Bearer) or loopback-only. No prompts/PII labels.
app.get("/metrics", async (req, res) => {
  if (!metricsAuthorized(req)) {
    res.status(403).type("text/plain").send("metrics forbidden");
    return;
  }
  const { body, contentType } = await renderMetrics();
  res.set("Content-Type", contentType).send(body);
});
app.use(metricsMiddleware);

app.use(globalLimiter);

app.get("/health", (_req, res) => res.json({ status: "ok" }));
// Match the loaded item_list projection. JSON arrays preserve quoting and newlines.
const catalogFields = (BASE_COLUMNS + "," + PROVENANCE_COLUMNS).split(",")
  .map(column => `coalesce(c.${column}::text,'')`).join(",");
let catalogDigest: { version: string; manifest: string; digest: string; until: number } | undefined;
app.get("/ready", async (_req, res) => {
  try {
    const checkedAt = performance.now();
    const cached = catalogDigest && checkedAt < catalogDigest.until ? catalogDigest : undefined;
    const [catalog] = await query<{ available: boolean; catalog_sha256: string | null;
      version: string | null; manifest_sha256: string | null; digest_cached: boolean }>(`WITH state AS (
        SELECT NOT EXISTS (SELECT 1 FROM catalog_publications WHERE pending)
          AND to_regclass('enrollments') IS NOT NULL AND to_regclass('plan_tasks') IS NOT NULL
          AND to_regclass('users') IS NOT NULL AS available,
          r.version, r.manifest_sha256,
          coalesce(r.version = $1 AND r.manifest_sha256 = $2, false) AS digest_cached
        FROM (VALUES (true)) AS probe(singleton) LEFT JOIN catalog_sync_release r USING (singleton)
      ) SELECT state.*,
        CASE WHEN NOT available OR version IS NULL OR manifest_sha256 IS NULL THEN NULL
        WHEN digest_cached THEN $3::text
        ELSE (SELECT encode(sha256(convert_to(string_agg(array_to_json(ARRAY[${catalogFields}])::text,
          chr(10) ORDER BY c.item_id),'UTF8')),'hex') FROM courses_available c
          WHERE c.origin LIKE 'crawl:%') END AS catalog_sha256 FROM state`,
    [cached?.version ?? null, cached?.manifest ?? null, cached?.digest ?? null]);
    if (!catalog?.available || !catalog.catalog_sha256 || !catalog.version || !catalog.manifest_sha256) {
      catalogDigest = undefined;
      return res.status(503).json({ status: "unavailable" });
    }
    if (!catalog.digest_cached) {
      catalogDigest = { version: catalog.version, manifest: catalog.manifest_sha256,
        digest: catalog.catalog_sha256, until: checkedAt + 5000 };
    }
    const engine = await recommender.ready();
    const artifacts = engine.artifacts;
    if (engine.status !== "ok" || engine.engine !== "ready" || !(engine.items > 0) ||
        artifacts?.catalog_sha256 !== catalog.catalog_sha256 ||
        artifacts.version !== catalog.version || artifacts.manifest_sha256 !== catalog.manifest_sha256) {
      return res.status(503).json({ status: "unavailable" });
    }
    res.json({ status: "ready" });
  }
  catch {
    catalogDigest = undefined;
    res.status(503).json({ status: "unavailable" });
  }
});

app.use(loadUser);

app.use(csrfProtection);

const PUBLIC_PATHS = new Set(["/login", "/register", "/logout", "/forgot"]);
app.use((req: Request, res: Response, next: NextFunction) => {
  if (req.user || PUBLIC_PATHS.has(req.path) || req.path.startsWith("/reset") || req.path.startsWith("/admin"))
    return next();
  if (req.path.startsWith("/api/")) {
    res.status(401).json({ error: "Cần đăng nhập." });
    return;
  }
  res.redirect("/login?next=" + encodeURIComponent(req.originalUrl));
});

app.use("/", authRouter);
app.use("/", learningRouter);
app.use("/", journeyRouter);
app.use("/", socialRouter);
app.use("/", pagesRouter);
app.use("/admin", adminRouter);
app.use("/api", apiRouter);

app.use((req: Request, res: Response) => {
  res.status(404).render("error", { title: "404", message: "Không tìm thấy trang: " + req.path });
});

app.use((err: unknown, _req: Request, res: Response, _next: NextFunction) => {
  if (err instanceof DocumentInputError && !res.headersSent) {
    res.status(400).json({ error: err.message });
    return;
  }
  console.error("[error]", err instanceof Error ? err.message : String(err));
  if (res.headersSent) return;
  res.status(500).render("error", { title: "Lỗi", message: "Đã có lỗi xảy ra phía máy chủ." });
});
