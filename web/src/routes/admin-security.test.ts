import { expect, it, vi } from "vitest";

vi.mock("../config/env", () => ({ env: { appOrigin: "https://app.test" } }));
vi.mock("../db/pool", () => ({ query: vi.fn() }));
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
  vi.mocked(query).mockResolvedValueOnce([]);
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
