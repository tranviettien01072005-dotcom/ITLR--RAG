import { afterAll, beforeAll, expect, it, vi } from "vitest";
import type { Server } from "node:http";
import type { AddressInfo } from "node:net";

const database = vi.hoisted(() => ({ query: vi.fn() }));
vi.mock("./db/pool", () => ({ query: database.query }));
const engine = vi.hoisted(() => ({ ready: vi.fn() }));
vi.mock("./services/recommender", () => ({ recommender: engine }));
import { app } from "./app";

let server: Server;
let origin: string;
beforeAll(async () => {
  await new Promise<void>(resolve => { server = app.listen(0, "127.0.0.1", resolve); });
  origin = `http://127.0.0.1:${(server.address() as AddressInfo).port}`;
});
afterAll(async () => {
  server.closeAllConnections();
  await new Promise<void>((resolve, reject) => server.close(error => error ? reject(error) : resolve()));
});

it("serves liveness without touching PostgreSQL or authentication", async () => {
  database.query.mockClear();
  const response = await fetch(`${origin}/health`);
  expect(response.status).toBe(200);
  expect(await response.json()).toEqual({ status: "ok" });
  expect(response.headers.get("x-content-type-options")).toBe("nosniff");
  expect(database.query).not.toHaveBeenCalled();
});

const catalogHash = "a".repeat(64);
const identity = { version: "release", manifest_sha256: "1".repeat(64) };
const catalog = { available: true, catalog_sha256: catalogHash, ...identity };

it("requires migrated schema, catalog data and a loaded engine", async () => {
  database.query.mockResolvedValueOnce([catalog]).mockResolvedValueOnce([{ available: false }])
    .mockRejectedValueOnce(new Error("missing relation")).mockResolvedValueOnce([catalog]);
  engine.ready.mockResolvedValue({ status: "ok", engine: "ready", items: 1, artifacts: { ...identity, catalog_sha256: catalogHash } });
  expect((await fetch(origin + "/ready")).status).toBe(200);
  expect((await fetch(origin + "/ready")).status).toBe(503);
  expect((await fetch(origin + "/ready")).status).toBe(503);
  engine.ready.mockRejectedValueOnce(new Error("offline"));
  const response = await fetch(origin + "/ready");
  expect(response.status).toBe(503);
  expect(await response.json()).toEqual({ status: "unavailable" });
  expect(database.query.mock.calls[0][0]).toContain("courses");
});

it("rejects a loaded engine serving a different catalog with the same item count", async () => {
  database.query.mockResolvedValueOnce([catalog]);
  engine.ready.mockResolvedValueOnce({ status: "ok", engine: "ready", items: 1,
    artifacts: { ...identity, catalog_sha256: "b".repeat(64) } });
  expect((await fetch(origin + "/ready")).status).toBe(503);
});

it("fails closed with matching rows but no coordinated release marker", async () => {
  database.query.mockResolvedValueOnce([{ available: true, catalog_sha256: catalogHash, version: null, manifest_sha256: null }]);
  engine.ready.mockClear();
  expect((await fetch(origin + "/ready")).status).toBe(503);
  expect(engine.ready).not.toHaveBeenCalled();
});

it("reuses a verified digest briefly and discards it as soon as publication is pending", async () => {
  const release = { ...identity, version: "digest-cache-release" };
  database.query.mockClear().mockResolvedValueOnce([{ ...catalog, ...release, digest_cached: false }])
    .mockResolvedValueOnce([{ ...catalog, ...release, digest_cached: true }])
    .mockResolvedValueOnce([{ available: false }])
    .mockResolvedValueOnce([{ ...catalog, ...release, digest_cached: false }]);
  engine.ready.mockResolvedValue({ status: "ok", engine: "ready", items: 1,
    artifacts: { ...release, catalog_sha256: catalogHash } });
  expect((await fetch(origin + "/ready")).status).toBe(200);
  expect((await fetch(origin + "/ready")).status).toBe(200);
  expect(database.query.mock.calls[1][1]).toEqual([release.version, release.manifest_sha256, catalogHash]);
  expect((await fetch(origin + "/ready")).status).toBe(503);
  expect((await fetch(origin + "/ready")).status).toBe(200);
  expect(database.query.mock.calls[3][1]).toEqual([null, null, null]);
});


it("derives the default URL version from the served assets", () => {
  expect(app.locals.ASSET_VER).toMatch(/^[a-f0-9]{64}$/);
});
