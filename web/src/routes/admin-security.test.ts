import { expect, it, vi } from "vitest";

vi.mock("../config/env", () => ({ env: { appOrigin: "https://app.test" } }));
vi.mock("../db/pool", () => ({ query: vi.fn(), withTransaction: (fn: (q: typeof query) => Promise<unknown>) => fn(query) }));
vi.mock("../middleware/uploads", () => ({ validateUploads: (_req: unknown, _res: unknown, next: () => void) => next() }));
vi.mock("../services/dataset", () => ({ extractText: vi.fn(), appendCatalogRow: vi.fn() }));
vi.mock("../middleware/auth", () => ({
  requireAdminAccess: (_req: unknown, _res: unknown, next: () => void) => next(),
  ADM_VER: 2,
  passcodeMatches: vi.fn(),
}));
vi.mock("../middleware/security", () => ({ authLimiter: (_req: unknown, _res: unknown, next: () => void) => next() }));

import { safeRefererPath } from "./admin.routes";
import { adminRouter } from "./admin.routes";
import { query } from "../db/pool";
import { addClient, isOnline, revokeUser } from "../services/realtime";

it("deleting an account closes its existing realtime streams", async () => {
  vi.mocked(query).mockResolvedValueOnce([{ id: 908 }]).mockResolvedValueOnce([]);
  const end = vi.fn();
  addClient(908, { destroyed: false, writableEnded: false, end } as never, Date.now() + 10000);
  const handler = adminRouter.stack.find(layer => layer.route?.path === "/user/:id/delete")!.route!.stack.at(-1)!.handle;
  await handler({ params: { id: "908" } } as never, { redirect: vi.fn() } as never, vi.fn());
  expect(end).toHaveBeenCalledOnce();
  expect(isOnline(908)).toBe(false);
  revokeUser(908);
});

it.each([
  ["https://app.test/admin/pending?page=2", "/admin/pending?page=2"],
  ["https://evil.test/admin", "/admin/pending"],
  ["javascript:alert(1)", "/admin/pending"],
  ["/relative/path", "/admin/pending"],
  [undefined, "/admin/pending"],
])("keeps post-action redirects same-origin: %s", (referer, expected) => {
  expect(safeRefererPath(referer, "/admin/pending")).toBe(expected);
});

it("records a role change with its actor and leaves an already applied change alone", async () => {
  vi.mocked(query).mockReset().mockResolvedValueOnce([{ id: 8 }]).mockResolvedValueOnce([]).mockResolvedValueOnce([]);
  const handler = adminRouter.stack.find(layer => layer.route?.path === "/user/:id/role")!.route!.stack.at(-1)!.handle;
  const req = { user: { id: 7 }, params: { id: "8" }, body: { role: "admin" } };
  const res = { redirect: vi.fn() };
  await handler(req as never, res as never, vi.fn());
  await handler(req as never, res as never, vi.fn());
  const writes = vi.mocked(query).mock.calls;
  expect(writes[0][0]).toContain("role IS DISTINCT FROM $2");
  expect(writes[0][1]).toEqual([8, "admin"]);
  expect(writes.filter(([sql]) => sql.includes("INSERT INTO admin_audit_events")).map(([, args]) => args))
    .toEqual([[7, "local_passcode", "user.grant_admin", 8]]);
});
