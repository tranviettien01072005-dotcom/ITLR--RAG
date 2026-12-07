import { beforeEach, expect, it, vi } from "vitest";

const db = vi.hoisted(() => ({ query: vi.fn(async () => []) }));
vi.mock("../config/env", () => ({
  env: { adminPasscode: "admin-test-passcode", jwtSecret: "x".repeat(40), isProd: false, appOrigin: "https://app.test" },
}));
vi.mock("../db/pool", () => ({ query: db.query }));
vi.mock("../middleware/uploads", () => ({ validateUploads: (_req: unknown, _res: unknown, next: () => void) => next() }));
vi.mock("../services/dataset", () => ({ extractText: vi.fn(), appendCatalogRow: vi.fn() }));
vi.mock("../middleware/security", () => ({ authLimiter: (_req: unknown, _res: unknown, next: () => void) => next() }));

import { adminRouter } from "./admin.routes";

function handler(path: string, method: "get" | "post") {
  const found = adminRouter.stack.find((layer) => layer.route?.path === path &&
    (layer.route as unknown as { methods: Record<string, boolean> }).methods[method]);
  return found!.route!.stack.at(-1)!.handle as (req: never, res: never, next: never) => Promise<void>;
}

function response() {
  return {
    statusCode: 0,
    cookie: vi.fn(),
    redirect: vi.fn(),
    render: vi.fn(),
    send: vi.fn(),
    setHeader: vi.fn(),
    status(code: number) { this.statusCode = code; return this; },
  };
}

beforeEach(() => db.query.mockClear());

it("rejects a wrong admin passcode and accepts the configured one", async () => {
  const login = handler("/login", "post");

  const bad = response();
  await login({ body: { passcode: "wrong" } } as never, bad as never, vi.fn() as never);
  expect(bad.statusCode).toBe(401);
  expect(bad.render).toHaveBeenCalledWith("admin-login", expect.objectContaining({ error: "Sai passcode." }));
  expect(bad.cookie).not.toHaveBeenCalled();

  const good = response();
  await login({ body: { passcode: "admin-test-passcode" } } as never, good as never, vi.fn() as never);
  expect(good.cookie).toHaveBeenCalledWith("adm", expect.any(String), expect.objectContaining({ httpOnly: true }));
  expect(good.redirect).toHaveBeenCalledWith("/admin");
});

it("does not query storage for an unknown admin file kind", async () => {
  const download = handler("/file/:kind/:id/download", "get");
  const res = response();
  await download({ params: { kind: "evil", id: "1" } } as never, res as never, vi.fn() as never);
  expect(res.statusCode).toBe(404);
  expect(db.query).not.toHaveBeenCalled();
});

it("binds production admin elevation to the current admin account and session version", async () => {
  const { env } = await import("../config/env");
  const { hasAdminAccess } = await import("../middleware/auth");
  const original = env.isProd;
  const login = handler("/login", "post");
  const body = { passcode: env.adminPasscode };
  const user = { id: 5, role: "admin", token_version: 1 };
  try {
    env.isProd = true;
    for (const account of [undefined, { ...user, role: "user" }]) {
      const res = response();
      await login({ body, user: account } as never, res as never, vi.fn() as never);
      expect(res.cookie).not.toHaveBeenCalled();
    }
    const res = response();
    await login({ body, user } as never, res as never, vi.fn() as never);
    const cookies = { adm: res.cookie.mock.calls[0][1] };
    expect(hasAdminAccess({ user, cookies } as never)).toBe(true);
    for (const account of [undefined, { ...user, id: 6 }, { ...user, role: "user" }, { ...user, token_version: 2 }]) {
      expect(hasAdminAccess({ user: account, cookies } as never)).toBe(false);
    }
  } finally {
    env.isProd = original;
  }
});

it("bounds numeric catalog pagination to the last existing page", async () => {
  const index = handler("/docs", "get");
  vi.mocked(db.query).mockResolvedValueOnce([{ total: 42 }] as never).mockResolvedValueOnce([]);
  const res = response();
  await index({ query: { page: "9".repeat(400) } } as never, res as never, vi.fn() as never);
  expect(res.render).toHaveBeenCalledWith("admin-catalog", expect.objectContaining({page: 2, pages: 2}));
});
