import { beforeEach, expect, it, vi } from "vitest";

const db = vi.hoisted(() => ({ query: vi.fn(), transaction: vi.fn() }));
vi.mock("../db/pool", () => ({ query: db.query, withTransaction: db.transaction }));
vi.mock("../middleware/auth", () => ({
  requireAuth: (_req: unknown, _res: unknown, next: () => void) => next(),
  requireAdminAccess: (_req: unknown, _res: unknown, next: () => void) => next(),
  ADM_VER: 2, passcodeMatches: () => true,
}));
vi.mock("../services/dataset", () => ({ extractText: vi.fn(), appendCatalogRow: vi.fn() }));
import { apiRouter } from "./api.routes";
import { adminRouter } from "./admin.routes";
import type { QueryFn } from "../db/pool";

function handler(router: typeof apiRouter, path: string) {
  return router.stack.find(layer => layer.route?.path === path)!.route!.stack.at(-1)!.handle;
}
function response() {
  return { json: vi.fn(), status: vi.fn().mockReturnThis(), redirect: vi.fn() };
}
beforeEach(() => {
  db.query.mockReset().mockResolvedValue([]); db.transaction.mockReset();
  db.transaction.mockImplementation((fn: (q: QueryFn) => Promise<unknown>) => fn(db.query));
});

it("main save uses lesson-derived progress even when the client forges completion", async () => {
  db.query.mockImplementation(async (sql: string, args: unknown[]) => {
    if (sql.startsWith("SELECT 1 FROM courses")) return [{}];
    if (sql.includes("pg_advisory_xact_lock")) return [];
    if (sql.includes("FROM lessons")) return [{ status: "in_progress", progress: 33 }];
    return [{ status: args[2], progress: args[3] }];
  });
  const res = response();
  await handler(apiRouter, "/save")({ user: { id: 7 }, body: { course_id: 10, status: "completed", progress: 100 } } as never, res as never, vi.fn());
  expect(res.json).toHaveBeenCalledWith({ ok: true, enrollment: { status: "in_progress", progress: 33 } });
  expect(db.transaction).toHaveBeenCalledOnce();
  const calls = db.query.mock.calls.map(call => String(call[0]));
  expect(calls.findIndex(sql => sql.includes("pg_advisory_xact_lock"))).toBeLessThan(calls.findIndex(sql => sql.includes("INSERT INTO enrollments")));
});

it("rejects a contradictory explicit status and percentage before writing", async () => {
  const res = response();
  await handler(apiRouter, "/save")({ user: { id: 7 }, body: { course_id: 10, status: "completed", progress: 0 } } as never, res as never, vi.fn());
  expect(res.status).toHaveBeenCalledWith(400);
  expect(db.query).not.toHaveBeenCalled();
});

it.each(["admin", "api"])("adding an approved lesson via %s recomputes all enrollments inside the same course transaction", async kind => {
  db.query.mockImplementation(async (sql: string) => {
    if (sql.startsWith("SELECT 1 FROM courses")) return [{}];
    if (sql.startsWith("INSERT INTO lessons")) return [{ id: 51 }];
    return [];
  });
  const res = response();
  await handler(kind === "admin" ? adminRouter : apiRouter, "/courses/:id/lessons")(
    { user: { id: 7, role: "admin" }, params: { id: "10" }, body: { url: "dQw4w9WgXcQ", title: "Second lesson" } } as never, res as never, vi.fn());
  expect(db.transaction).toHaveBeenCalledOnce();
  const calls = db.query.mock.calls.map(call => String(call[0]));
  expect(calls.some(sql => sql.includes("DISTINCT user_id FROM lesson_progress"))).toBe(true);
  expect(db.query).toHaveBeenCalledWith(expect.stringContaining("INSERT INTO admin_audit_events"), [7, kind === "admin" ? "local_passcode" : "account", "lesson.create_approved", 51]);
  expect(calls.findIndex(sql => sql.includes("pg_advisory_xact_lock"))).toBeLessThan(calls.findIndex(sql => sql.startsWith("INSERT INTO lessons")));
});
