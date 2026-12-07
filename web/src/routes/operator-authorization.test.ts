import 'express-async-errors';
import express from "express";
import cookieParser from "cookie-parser";
import jwt from "jsonwebtoken";
import type { Server } from "node:http";
import type { AddressInfo } from "node:net";
import { afterAll, beforeAll, beforeEach, expect, it, vi } from "vitest";

const fixtures = vi.hoisted(() => ({ query: vi.fn(), secret: "fixture-only-secret".repeat(3) }));
vi.mock("../config/env", () => ({ env: { isProd: true, jwtSecret: fixtures.secret, appOrigin: "https://app.test" } }));
vi.mock("../db/pool", () => ({
  query: fixtures.query,
  withTransaction: (fn: (q: typeof fixtures.query) => Promise<unknown>) => fn(fixtures.query),
}));

import { adminRouter } from "./admin.routes";
import { apiRouter } from "./api.routes";
import { ADM_VER } from "../middleware/auth";

let server: Server;
let origin: string;
beforeAll(async () => {
  const app = express();
  app.use(express.json(), cookieParser(), (req, _res, next) => {
    req.user = { id: 7, email: "fixture@example.org", name: "Fixture", role: "admin", token_version: 3 };
    next();
  });
  app.use("/api", apiRouter);
  app.use("/admin", adminRouter);
  await new Promise<void>(resolve => { server = app.listen(0, "127.0.0.1", resolve); });
  origin = `http://127.0.0.1:${(server.address() as AddressInfo).port}`;
});
beforeEach(() => fixtures.query.mockReset());
afterAll(async () => {
  server.closeAllConnections();
  await new Promise<void>((resolve, reject) => server.close(err => err ? reject(err) : resolve()));
});

function elevatedCookie(uid: number, tv: number) {
  return `adm=${jwt.sign({ adm: true, v: ADM_VER, uid, tv }, fixtures.secret)}`;
}

it.each([undefined, elevatedCookie(8, 3), elevatedCookie(7, 2)])(
  "requires matching elevation for non-owner moderation with cookie %j", async cookie => {
    fixtures.query.mockResolvedValueOnce([{ user_id: 8 }]);
    const response = await fetch(origin + "/api/posts/42", {
      method: "DELETE", headers: cookie ? { Cookie: cookie } : {},
    });
    expect(response.status).toBe(403);
    await response.arrayBuffer();
    expect(fixtures.query).toHaveBeenCalledTimes(1);
  },
);

it.each([
  { path: "/api/posts/42", method: "DELETE", calls: 2 },
  { path: "/admin/user/8/role", method: "POST", calls: 1 },
])("returns 403 before mutation when a production operator has been revoked at $path", async ({path, method, calls}) => {
  if (method === "DELETE") fixtures.query.mockResolvedValueOnce([{ user_id: 8 }]);
  fixtures.query.mockResolvedValueOnce([]);
  const response = await fetch(origin + path, {
    method, headers: { Cookie: elevatedCookie(7, 3), "Content-Type": "application/json" },
    body: method === "POST" ? JSON.stringify({ role: "admin" }) : undefined,
  });
  expect(response.status).toBe(403);
  expect(await response.json()).toEqual({ error: "Phiên quản trị đã thay đổi." });
  expect(fixtures.query).toHaveBeenCalledTimes(calls);
  expect(fixtures.query).toHaveBeenLastCalledWith(expect.stringContaining("FOR SHARE"), [7, 3]);
});

it("locks the production operator before deleting another owner's post and auditing", async () => {
  fixtures.query.mockResolvedValueOnce([{ user_id: 8 }]).mockResolvedValueOnce([{ id: 7 }])
    .mockResolvedValueOnce([{ id: 42 }]).mockResolvedValueOnce([]);
  const response = await fetch(origin + "/api/posts/42", {
    method: "DELETE", headers: { Cookie: elevatedCookie(7, 3) },
  });
  expect(response.status).toBe(200);
  expect(await response.json()).toEqual({ ok: true });
  expect(fixtures.query).toHaveBeenNthCalledWith(2, expect.stringContaining("FOR SHARE"), [7, 3]);
  expect(fixtures.query).toHaveBeenNthCalledWith(3, expect.stringContaining("DELETE FROM posts"), [42]);
  expect(fixtures.query).toHaveBeenNthCalledWith(4, expect.stringContaining("INSERT INTO admin_audit_events"),
    [7, "account", "post.delete", 42]);
});
